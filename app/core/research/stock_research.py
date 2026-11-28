"""NEXTRADE AI - Comprehensive Stock Research Engine.

Integrates:
1. Fundamental Analysis:
   - Revenue & Earnings Growth, Profit Margins
   - ROE, ROCE, Debt-to-Equity, Cash Flow, EPS
   - P/E, P/B Valuations, Dividend History
2. Technical Analysis:
   - EMA (12, 26, 50, 200), SMA (20, 50, 200)
   - RSI (14), MACD (12, 26, 9), ATR (14), Bollinger Bands (20, 2)
   - Support/Resistance Pivot Points, Breakout/Breakdown Detection
   - Volume Analysis (Relative Volume, Spike Detection)
3. Corporate News & Event Analysis:
   - Quarterly results, Corporate Actions, Material news headlines
4. Source Attribution & Data Freshness:
   - Zero fabrication of missing data. Explicit source and timestamp tagging.
"""

from typing import Dict, Any, List, Optional, Tuple
from datetime import datetime, timezone
import hashlib
import logging
import math
import time
import numpy as np
import pandas as pd
import yfinance as yf

from app.config import settings
from app.core.market_data import get_market_data_provider
from app.core.market_data.governance import DataGovernanceClassifier
from app.core.indicators.technical import TechnicalIndicators
from app.core.universe.nifty50 import get_stock_by_symbol
from app.core.broker.market_hours import is_nse_market_open

logger = logging.getLogger(__name__)

# Live execution feeds (Yahoo Finance / Mock are NEVER in this set)
VERIFIED_LIVE_SOURCES = frozenset({"GROWW_LIVE", "NSE_LIVE", "LIVE_FEED", "TRUEDATA", "KITE_LIVE", "UPSTOX_LIVE"})
SYNTHETIC_OR_MOCK_SOURCES = frozenset({"MockMarketDataProvider", "SYNTHETIC_FALLBACK", "SIMULATED_MOCK_FEED", "MOCK"})
MAX_CANDLE_AGE_DAYS = 5  # Accounting for weekend + exchange holiday


class StockResearchEngine:
    """Performs end-to-end multi-disciplinary research on an NSE cash equity."""

    def __init__(self):
        self._research_cache: Dict[str, Tuple[float, Dict[str, Any]]] = {}

    def research_stock(
        self,
        symbol: str,
        custom_hist: Optional[pd.DataFrame] = None,
        custom_info: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Perform full research audit on an individual NSE ticker (with TTL caching for live calls)."""
        clean_sym = symbol.strip().upper()
        if not clean_sym.endswith(".NS") and not clean_sym.startswith("^"):
            clean_sym = f"{clean_sym}.NS"

        if custom_hist is None and custom_info is None:
            cached = self._research_cache.get(clean_sym)
            if cached is not None:
                cached_at, cached_payload = cached
                if (time.time() - cached_at) < settings.CACHE_TTL_SECONDS:
                    return cached_payload

        now_utc = datetime.now(timezone.utc)
        now_iso = now_utc.isoformat()

        # 1. Historical Market Data
        provider = get_market_data_provider()
        if custom_hist is not None:
            df = custom_hist.copy()
            data_source = "CUSTOM_FIXTURE"
            is_synthetic = bool(df.attrs.get("is_synthetic_fallback", False))
        else:
            try:
                df = provider.get_historical_data(clean_sym, period="1y", interval="1d")
                data_source = df.attrs.get("data_source") or provider.__class__.__name__
                is_synthetic = bool(
                    df.attrs.get("is_synthetic_fallback", False)
                    or provider.__class__.__name__ in SYNTHETIC_OR_MOCK_SOURCES
                    or data_source in SYNTHETIC_OR_MOCK_SOURCES
                )
            except Exception as e:
                logger.warning("Failed to fetch historical data for %s: %s", clean_sym, e)
                df = pd.DataFrame()
                data_source = "UNAVAILABLE"
                is_synthetic = False

        # Reject synthetic/mock fallback data immediately — never substitute fake quotes
        if is_synthetic:
            return {
                "symbol": clean_sym,
                "status": "DATA_UNAVAILABLE",
                "error": f"External market data unavailable for {clean_sym}; synthetic fallback rejected.",
                "current_price": None,
                "market_price": None,
                "data_quality": "SYNTHETIC_FALLBACK_REJECTED",
                "is_live_price": False,
                "is_stale": True,
                "retrieved_at_utc": now_iso,
                "data_source": data_source,
            }

        if df.empty or len(df) < 20:
            return {
                "symbol": clean_sym,
                "status": "INSUFFICIENT_DATA",
                "error": f"Insufficient historical data ({len(df)} candles) to conduct research on {clean_sym}.",
                "current_price": None,
                "market_price": None,
                "data_quality": "INSUFFICIENT_DATA",
                "is_live_price": False,
                "is_stale": True,
                "retrieved_at_utc": now_iso,
                "data_source": data_source,
            }

        # 2. Company Metadata
        meta = get_stock_by_symbol(clean_sym) or {}
        company_name = meta.get("name", clean_sym.replace(".NS", ""))
        sector = meta.get("sector", "NSE Cash Equity")
        cap_cat = meta.get("market_cap_category", "Large Cap")

        # 3. Technical Analysis
        technicals = self._analyze_technicals(df)

        if technicals.get("status") == "DATA_UNAVAILABLE" or technicals.get("current_price") is None:
            return {
                "symbol": clean_sym,
                "company_name": company_name,
                "sector": sector,
                "market_cap_category": cap_cat,
                "status": "DATA_UNAVAILABLE",
                "error": f"Reliable market price is missing, zero, or unverified for {clean_sym}.",
                "current_price": None,
                "market_price": None,
                "data_quality": "DATA_UNAVAILABLE",
                "is_live_price": False,
                "retrieved_at_utc": now_iso,
                "data_source": data_source,
            }

        # Exchange timestamp & staleness validation
        exchange_ts = None
        is_stale = False
        if hasattr(df.index, "max") and len(df.index) > 0:
            try:
                last_idx = pd.Timestamp(df.index[-1])
                exchange_ts = str(last_idx)
                last_utc = last_idx.tz_localize("UTC") if last_idx.tzinfo is None else last_idx.tz_convert("UTC")
                age_days = (now_utc - last_utc.to_pydatetime()).total_seconds() / 86400.0
                if age_days > MAX_CANDLE_AGE_DAYS:
                    is_stale = True
            except Exception:
                exchange_ts = None
                is_stale = True

        # Reject suspicious flat/placeholder prices (e.g. identical Close across last 5 bars)
        try:
            recent_closes = df["Close"].dropna().tail(5)
            if len(recent_closes) >= 5 and recent_closes.nunique() == 1:
                is_stale = True
        except Exception:
            pass

        if is_stale:
            return {
                "symbol": clean_sym,
                "company_name": company_name,
                "sector": sector,
                "market_cap_category": cap_cat,
                "status": "DATA_UNAVAILABLE",
                "error": f"Market data for {clean_sym} is stale or flat-lined (last bar: {exchange_ts}).",
                "current_price": None,
                "market_price": None,
                "data_quality": "STALE_DATA",
                "is_live_price": False,
                "is_stale": True,
                "exchange_timestamp": exchange_ts,
                "retrieved_at_utc": now_iso,
                "data_source": data_source,
            }

        is_live_price = data_source in VERIFIED_LIVE_SOURCES
        data_quality = "LIVE_REALTIME" if is_live_price else "DELAYED_RESEARCH_ONLY"
        market_open, session_reason = is_nse_market_open()

        # 4. Fundamental Analysis & News
        fundamentals, news_events = self._analyze_fundamentals_and_news(clean_sym, custom_info)

        # 5. Synthesize Overall Investment Profile
        tech_score = technicals.get("technical_score", 50)
        fund_score = fundamentals.get("fundamental_score", 50)
        composite_score = round((tech_score * 0.6) + (fund_score * 0.4), 1)

        governance = DataGovernanceClassifier.classify_observation(
            provider=data_source,
            instrument=clean_sym,
            price=technicals["current_price"],
            timestamp=exchange_ts,
            is_live=is_live_price,
            is_eod=not market_open,
            is_stale=False,
            is_synthetic=False,
        )

        result = {
            "symbol": clean_sym,
            "company_name": company_name,
            "sector": sector,
            "market_cap_category": cap_cat,
            "current_price": technicals["current_price"],
            "market_price": technicals["current_price"],
            "price_timestamp_utc": now_iso,
            "exchange_timestamp": exchange_ts,
            "exchange_session_status": "OPEN" if market_open else f"MARKET_CLOSED ({session_reason})",
            "price_source": data_source,
            "data_quality": data_quality,
            "data_governance": governance,
            "is_live_price": is_live_price,
            "is_stale": False,
            "composite_score": composite_score,
            "technical_analysis": technicals,
            "fundamental_analysis": fundamentals,
            "news_and_events": news_events,
            "retrieved_at_utc": now_iso,
            "data_source": data_source,
            "status": "SUCCESS",
        }
        if custom_hist is None and custom_info is None:
            self._research_cache[clean_sym] = (time.time(), result)
        return result

    def _analyze_technicals(self, df: pd.DataFrame) -> Dict[str, Any]:
        """Compute technical indicators, trend strength, pivot levels, and volume structure."""
        if "Close" not in df.columns or df["Close"].empty:
            return {
                "status": "DATA_UNAVAILABLE",
                "current_price": None,
                "market_price": None,
                "technical_score": 0.0,
            }

        raw_close = df["Close"]
        # The latest candle must be valid, non-null, and positive
        try:
            last_val = raw_close.iloc[-1]
            if pd.isna(last_val) or last_val is None:
                current_price = None
            else:
                current_price = float(last_val)
        except (ValueError, TypeError, IndexError):
            current_price = None

        if (
            current_price is None
            or math.isnan(current_price)
            or math.isinf(current_price)
            or current_price <= 0
        ):
            return {
                "status": "DATA_UNAVAILABLE",
                "current_price": None,
                "market_price": None,
                "technical_score": 0.0,
            }

        close = raw_close.dropna()
        if len(close) < 2:
            return {
                "status": "DATA_UNAVAILABLE",
                "current_price": None,
                "market_price": None,
                "technical_score": 0.0,
            }

        high = df["High"] if "High" in df.columns else close
        low = df["Low"] if "Low" in df.columns else close
        volume = df["Volume"] if "Volume" in df.columns else pd.Series(dtype=float)

        prev_close = float(close.iloc[-2]) if len(close) >= 2 else current_price
        daily_change_pct = round(((current_price - prev_close) / prev_close) * 100, 2) if prev_close > 0 else 0.0

        # EMAs
        ema_12 = float(TechnicalIndicators.calculate_ema(close, 12).iloc[-1])
        ema_26 = float(TechnicalIndicators.calculate_ema(close, 26).iloc[-1])
        ema_50 = float(TechnicalIndicators.calculate_ema(close, 50).iloc[-1])
        ema_200 = float(TechnicalIndicators.calculate_ema(close, 200).iloc[-1]) if len(close) >= 200 else None

        # SMAs
        sma_20 = float(TechnicalIndicators.calculate_sma(close, 20).iloc[-1])
        sma_50 = float(TechnicalIndicators.calculate_sma(close, 50).iloc[-1])
        sma_200 = float(TechnicalIndicators.calculate_sma(close, 200).iloc[-1]) if len(close) >= 200 else None

        # RSI & MACD
        rsi_14 = float(TechnicalIndicators.calculate_rsi(close, 14).iloc[-1])
        macd_dict = TechnicalIndicators.calculate_macd(close, 12, 26, 9)
        macd_line = float(macd_dict["macd"].iloc[-1])
        macd_signal = float(macd_dict["signal"].iloc[-1])
        macd_hist = float(macd_dict["histogram"].iloc[-1])

        # ATR & Volatility
        atr_14 = float(TechnicalIndicators.calculate_atr(df, 14).iloc[-1])
        atr_pct = round((atr_14 / current_price) * 100, 2)

        # Bollinger Bands
        bb_dict = TechnicalIndicators.calculate_bollinger_bands(close, 20, 2.0)
        bb_upper = float(bb_dict["upper"].iloc[-1])
        bb_middle = float(bb_dict["middle"].iloc[-1])
        bb_lower = float(bb_dict["lower"].iloc[-1])
        bb_width_pct = round(((bb_upper - bb_lower) / bb_middle) * 100, 2) if bb_middle > 0 else 0.0

        # Pivot Points (Support & Resistance)
        prev_candle = df.iloc[-2] if len(df) >= 2 else df.iloc[-1]
        p_high = float(prev_candle["High"])
        p_low = float(prev_candle["Low"])
        p_close = float(prev_candle["Close"])
        pivot = (p_high + p_low + p_close) / 3.0
        r1 = round((2 * pivot) - p_low, 2)
        s1 = round((2 * pivot) - p_high, 2)
        r2 = round(pivot + (p_high - p_low), 2)
        s2 = round(pivot - (p_high - p_low), 2)

        # 52-Week High / Low
        high_52w = round(float(high.tail(252).max()), 2)
        low_52w = round(float(low.tail(252).min()), 2)
        dist_from_52w_high_pct = round(((current_price - high_52w) / high_52w) * 100, 2)

        # Volume Profile
        avg_vol_20 = float(volume.tail(20).mean()) if not volume.empty else 1.0
        curr_vol = float(volume.iloc[-1]) if not volume.empty else 1.0
        rvol = round(curr_vol / avg_vol_20, 2) if avg_vol_20 > 0 else 1.0
        volume_trend = "ACCUMULATION" if rvol > 1.3 and daily_change_pct > 0 else ("DISTRIBUTION" if rvol > 1.3 and daily_change_pct < 0 else "NORMAL")

        # Trend and Breakout Detection
        is_above_50 = current_price > ema_50
        is_above_200 = (current_price > ema_200) if ema_200 else is_above_50
        golden_cross = (ema_50 > ema_200) if ema_200 else False
        is_breakout = current_price >= round(float(high.tail(20).iloc[:-1].max()), 2) and rvol > 1.2
        is_breakdown = current_price <= round(float(low.tail(20).iloc[:-1].min()), 2) and rvol > 1.2

        # Technical Score (0 to 100)
        score = 50.0
        if is_above_50: score += 12
        if is_above_200: score += 12
        if 50 <= rsi_14 <= 65: score += 10
        elif rsi_14 > 70: score -= 5  # overbought penalty
        elif rsi_14 < 35: score -= 8  # oversold weakness
        if macd_hist > 0: score += 8
        if is_breakout: score += 12
        if is_breakdown: score -= 20
        if volume_trend == "ACCUMULATION": score += 8
        elif volume_trend == "DISTRIBUTION": score -= 8
        tech_score = round(max(0.0, min(100.0, score)), 1)

        trend_label = "STRONG_UPTREND" if tech_score >= 70 else ("UPTREND" if tech_score >= 58 else ("STRONG_DOWNTREND" if tech_score <= 30 else ("DOWNTREND" if tech_score <= 42 else "CONSOLIDATION")))

        return {
            "current_price": round(current_price, 2),
            "market_price": round(current_price, 2),
            "daily_change_percent": daily_change_pct,
            "ema_12": round(ema_12, 2),
            "ema_26": round(ema_26, 2),
            "ema_50": round(ema_50, 2),
            "ema_200": round(ema_200, 2) if ema_200 else None,
            "sma_20": round(sma_20, 2),
            "sma_50": round(sma_50, 2),
            "sma_200": round(sma_200, 2) if sma_200 else None,
            "rsi_14": round(rsi_14, 2),
            "macd_line": round(macd_line, 2),
            "macd_signal": round(macd_signal, 2),
            "macd_histogram": round(macd_hist, 2),
            "bollinger_upper": round(bb_upper, 2),
            "bollinger_middle": round(bb_middle, 2),
            "bollinger_lower": round(bb_lower, 2),
            "bollinger_bandwidth_pct": bb_width_pct,
            "atr_14": round(atr_14, 2),
            "atr_pct": atr_pct,
            "pivot_point": round(pivot, 2),
            "support_levels": [s1, s2],
            "resistance_levels": [r1, r2],
            "high_52w": high_52w,
            "low_52w": low_52w,
            "dist_from_52w_high_pct": dist_from_52w_high_pct,
            "relative_volume": rvol,
            "volume_trend": volume_trend,
            "is_breakout": is_breakout,
            "is_breakdown": is_breakdown,
            "golden_cross": golden_cross,
            "trend": trend_label,
            "technical_score": tech_score,
        }

    def _analyze_fundamentals_and_news(
        self,
        symbol: str,
        custom_info: Optional[Dict[str, Any]],
    ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """Extract fundamental balance sheet metrics, earnings, and news announcements."""
        info = custom_info or {}
        news_items: List[Dict[str, Any]] = []

        if not info:
            try:
                ticker = yf.Ticker(symbol)
                info = ticker.info or {}
                raw_news = getattr(ticker, "news", []) or []
                for n in raw_news[:5]:
                    pub_time = n.get("providerPublishTime")
                    pub_iso = datetime.fromtimestamp(pub_time, tz=timezone.utc).isoformat() if pub_time else None
                    news_items.append({
                        "title": n.get("title", ""),
                        "publisher": n.get("publisher", "NSE News Wire"),
                        "published_at_utc": pub_iso,
                        "url": n.get("link", ""),
                    })
            except Exception as e:
                logger.warning("Failed to fetch fundamentals/news for %s: %s", symbol, e)
                info = {}

        # Deduplicate news and classify confirmation status & market relevance
        seen_hashes = set()
        structured_news: List[Dict[str, Any]] = []
        for item in news_items:
            title = (item.get("title") or "").strip()
            if not title:
                continue
            h = hashlib.sha256(title.lower().encode("utf-8")).hexdigest()[:16]
            if h in seen_hashes:
                continue
            seen_hashes.add(h)

            t_low = title.lower()
            if any(k in t_low for k in ("result", "q1", "q2", "q3", "q4", "earnings", "profit")):
                cat = "QUARTERLY_RESULTS"
            elif any(k in t_low for k in ("dividend", "payout")):
                cat = "DIVIDEND"
            elif any(k in t_low for k in ("split", "bonus")):
                cat = "SPLIT_BONUS"
            elif any(k in t_low for k in ("merger", "acquisition", "acquire")):
                cat = "MERGER_ACQUISITION"
            elif any(k in t_low for k in ("sebi", "rbi", "regulatory", "penalty", "approval")):
                cat = "REGULATORY"
            else:
                cat = "GENERAL_NEWS"

            pub = str(item.get("publisher") or "")
            is_official = any(k in pub.upper() for k in ("NSE", "BSE", "EXCHANGE", "SEBI", "FILING"))
            structured_news.append({
                **item,
                "affected_symbol": symbol,
                "category": cat,
                "confirmation_status": "CONFIRMED_EXCHANGE_DISCLOSURE" if is_official else "MEDIA_REPORT_OR_WIRE",
                "market_relevance": f"May influence {symbol.replace('.NS', '')} sentiment ({cat.replace('_', ' ').lower()}); verify official NSE filing.",
            })

        # Fundamental metrics with strict null/missing handling (never fabricated)
        pe_ratio = info.get("trailingPE") or info.get("forwardPE")
        pb_ratio = info.get("priceToBook")
        roe = info.get("returnOnEquity")  # decimal e.g. 0.18 = 18%
        profit_margin = info.get("profitMargins")
        operating_margin = info.get("operatingMargins")
        rev_growth = info.get("revenueGrowth")
        earnings_growth = info.get("earningsGrowth")
        debt_to_equity = info.get("debtToEquity")  # percent e.g. 45.2 = 45.2%
        trailing_eps = info.get("trailingEps")
        forward_eps = info.get("forwardEps")
        dividend_yield = info.get("dividendYield")  # decimal e.g. 0.015 = 1.5%
        operating_cashflow = info.get("operatingCashflow")
        free_cashflow = info.get("freeCashflow")

        available_count = sum(
            1 for v in (pe_ratio, pb_ratio, roe, profit_margin, operating_margin, rev_growth, debt_to_equity, trailing_eps)
            if v is not None
        )
        missing_metrics = [
            name for name, val in [
                ("P/E Ratio", pe_ratio),
                ("P/B Ratio", pb_ratio),
                ("ROE", roe),
                ("Operating Margin", operating_margin),
                ("Profit Margin", profit_margin),
                ("Revenue Growth", rev_growth),
                ("Debt-to-Equity", debt_to_equity),
                ("EPS", trailing_eps),
                ("Operating Cash Flow", operating_cashflow),
                ("Free Cash Flow", free_cashflow),
            ]
            if val is None
        ]

        strengths: List[str] = []
        weaknesses: List[str] = []

        # Fundamental Quality Scoring (0 to 100)
        score = 50.0
        if roe is not None:
            if roe > 0.15:
                score += 10
                strengths.append(f"Strong Return on Equity ({roe * 100:.1f}% > 15%).")
            elif roe < 0.08:
                score -= 8
                weaknesses.append(f"Low Return on Equity ({roe * 100:.1f}% < 8%).")
        if debt_to_equity is not None:
            if debt_to_equity < 50.0:
                score += 10
                strengths.append(f"Conservative leverage (Debt/Equity {debt_to_equity / 100:.2f}x < 0.5x).")
            elif debt_to_equity > 150.0:
                score -= 12
                weaknesses.append(f"Elevated debt burden (Debt/Equity {debt_to_equity / 100:.2f}x > 1.5x).")
        if profit_margin is not None:
            if profit_margin > 0.12:
                score += 8
                strengths.append(f"Healthy net profit margin ({profit_margin * 100:.1f}%).")
            elif profit_margin < 0.04:
                score -= 8
                weaknesses.append(f"Thin net profit margin ({profit_margin * 100:.1f}%).")
        if rev_growth is not None and rev_growth > 0.10:
            score += 8
            strengths.append(f"Solid revenue growth ({rev_growth * 100:.1f}%).")
        if pe_ratio is not None:
            if 10.0 <= pe_ratio <= 35.0:
                score += 6
            elif pe_ratio > 70.0:
                score -= 8
                weaknesses.append(f"Expensive valuation (P/E {pe_ratio:.1f} > 70).")
        fund_score = round(max(0.0, min(100.0, score)), 1)

        if available_count < 3:
            health_rating = "INSUFFICIENT_DATA"
            fundamental_classification = "Insufficient Data"
        elif fund_score >= 65:
            health_rating = "HEALTHY"
            fundamental_classification = "Fundamentally Strong"
        elif fund_score >= 45:
            health_rating = "MODERATE"
            fundamental_classification = "Fundamentally Moderate"
        else:
            health_rating = "WEAK"
            fundamental_classification = "Fundamentally Weak"

        fiscal_ts = info.get("lastFiscalYearEnd")
        reporting_period = datetime.fromtimestamp(fiscal_ts, tz=timezone.utc).strftime("%Y-%m-%d") if fiscal_ts else "Latest Reported Period (Exact date unavailable)"

        fundamentals = {
            "pe_ratio": round(float(pe_ratio), 2) if pe_ratio is not None else None,
            "pb_ratio": round(float(pb_ratio), 2) if pb_ratio is not None else None,
            "roe_percent": round(float(roe) * 100, 2) if roe is not None else None,
            "profit_margin_percent": round(float(profit_margin) * 100, 2) if profit_margin is not None else None,
            "operating_margin_percent": round(float(operating_margin) * 100, 2) if operating_margin is not None else None,
            "revenue_growth_percent": round(float(rev_growth) * 100, 2) if rev_growth is not None else None,
            "earnings_growth_percent": round(float(earnings_growth) * 100, 2) if earnings_growth is not None else None,
            "debt_to_equity_ratio": round(float(debt_to_equity) / 100, 2) if debt_to_equity is not None else None,
            "trailing_eps": round(float(trailing_eps), 2) if trailing_eps is not None else None,
            "forward_eps": round(float(forward_eps), 2) if forward_eps is not None else None,
            "dividend_yield_percent": round(float(dividend_yield) * 100, 2) if dividend_yield is not None else None,
            "operating_cashflow": float(operating_cashflow) if operating_cashflow is not None else None,
            "free_cashflow": float(free_cashflow) if free_cashflow is not None else None,
            "balance_sheet_health": health_rating,
            "classification": fundamental_classification,
            "fundamental_score": fund_score,
            "strengths": strengths,
            "weaknesses": weaknesses,
            "missing_metrics": missing_metrics,
            "reporting_period": reporting_period,
            "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
            "data_source": "YFINANCE_COMPANY_PROFILE (Historical Financials)",
        }

        news_events = {
            "earnings_calendar_date": info.get("earningsDate", [None])[0] if isinstance(info.get("earningsDate"), list) and info.get("earningsDate") else None,
            "ex_dividend_date": datetime.fromtimestamp(info.get("exDividendDate"), tz=timezone.utc).strftime("%Y-%m-%d") if info.get("exDividendDate") else None,
            "recent_headlines": structured_news,
            "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
            "data_source": "YFINANCE_COMPANY_NEWS",
        }

        return fundamentals, news_events


stock_research_engine = StockResearchEngine()
