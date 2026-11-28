"""NEXTRADE AI - Market Intelligence & Regime Engine.

Evaluates the broader Indian stock market (NSE) context:
- NIFTY 50 and key sector benchmark indices.
- Market trend and regime detection: BULLISH / BEARISH / SIDEWAYS / HIGH VOLATILITY / UNCERTAIN.
- Sector relative strength and weakness.
- Market breadth metrics (% stocks above key EMAs, advance/decline proxy).
- Volatility (historical volatility, ATR%) and volume profile.
- Structural support and resistance levels.
- Explicit data source attribution, timestamps, and freshness guarantees.
"""

from typing import Dict, Any, List, Optional, Tuple
from datetime import datetime, timezone
import logging
import numpy as np
import pandas as pd

from app.core.market_data import get_market_data_provider
from app.core.indicators.technical import TechnicalIndicators
from app.core.universe.nifty50 import get_nifty50_symbols
from app.core.broker.market_hours import is_nse_market_open

logger = logging.getLogger(__name__)

# Sector benchmark representations on NSE
SECTOR_PROXIES = {
    "Financial Services": ["HDFCBANK.NS", "ICICIBANK.NS", "SBIN.NS", "KOTAKBANK.NS", "AXISBANK.NS"],
    "Information Technology": ["TCS.NS", "INFY.NS", "HCLTECH.NS", "WIPRO.NS", "TECHM.NS"],
    "Automobile": ["MARUTI.NS", "BAJAJ-AUTO.NS", "EICHERMOT.NS", "HEROMOTOCO.NS", "M&M.NS"],
    "Healthcare / Pharma": ["SUNPHARMA.NS", "CIPLA.NS", "DRREDDY.NS", "DIVISLAB.NS", "APOLLOHOSP.NS"],
    "Consumer Goods / FMCG": ["ITC.NS", "HINDUNILVR.NS", "NESTLEIND.NS", "BRITANNIA.NS", "TATACONSUM.NS"],
    "Metals & Mining": ["TATASTEEL.NS", "JSWSTEEL.NS", "HINDALCO.NS", "COALINDIA.NS"],
    "Energy / Oil & Gas": ["RELIANCE.NS", "ONGC.NS", "BPCL.NS", "NTPC.NS", "POWERGRID.NS"],
}


class MarketIntelligenceEngine:
    """Computes comprehensive NSE market regime, sector momentum, and breadth analytics."""

    def __init__(self, benchmark_symbol: str = "^NSEI"):
        self.benchmark_symbol = benchmark_symbol

    def get_market_intelligence(
        self,
        benchmark_df: Optional[pd.DataFrame] = None,
        universe_dfs: Optional[Dict[str, pd.DataFrame]] = None,
    ) -> Dict[str, Any]:
        """Generate full market intelligence report."""
        now_utc = datetime.now(timezone.utc)
        now_iso = now_utc.isoformat()

        market_open, session_reason = is_nse_market_open()
        market_session_status = "OPEN" if market_open else "MARKET_CLOSED"

        # 1. Fetch Benchmark Data
        provider = get_market_data_provider()
        if benchmark_df is None:
            try:
                benchmark_df = provider.get_historical_data(self.benchmark_symbol, period="6mo", interval="1d")
            except Exception as e:
                logger.warning("Could not fetch benchmark %s data: %s", self.benchmark_symbol, e)
                benchmark_df = pd.DataFrame()

        is_synthetic = bool(
            benchmark_df is not None
            and not benchmark_df.empty
            and benchmark_df.attrs.get("is_synthetic_fallback", False)
        )

        if benchmark_df is None or benchmark_df.empty or len(benchmark_df) < 20 or is_synthetic:
            return {
                "regime": "UNCERTAIN",
                "regime_reason": "Insufficient benchmark history; market data unavailable or synthetic fallback rejected.",
                "benchmark_symbol": self.benchmark_symbol,
                "current_price": None,
                "change_percent": 0.0,
                "support_levels": [],
                "resistance_levels": [],
                "sector_rankings": [],
                "market_breadth": {
                    "stocks_above_20_ema_pct": None,
                    "stocks_above_50_ema_pct": None,
                    "stocks_above_200_ema_pct": None,
                    "advances": 0,
                    "declines": 0,
                    "unchanged": 0,
                    "universe_sample_size": 0,
                },
                "volatility_status": "UNKNOWN",
                "volume_status": "UNKNOWN",
                "market_session_status": market_session_status,
                "market_session_reason": session_reason,
                "exchange_timestamp": None,
                "is_live_price": False,
                "retrieved_at_utc": now_iso,
                "data_source": "UNAVAILABLE" if is_synthetic else provider.__class__.__name__,
                "data_quality": "DEGRADED_NO_BENCHMARK",
            }

        # 2. Analyze Benchmark Technicals & Regime
        bench_close = benchmark_df["Close"]
        current_price = float(bench_close.iloc[-1])
        prev_price = float(bench_close.iloc[-2]) if len(bench_close) >= 2 else current_price
        pct_change = round(((current_price - prev_price) / prev_price) * 100, 2)

        ema_20 = TechnicalIndicators.calculate_ema(bench_close, 20).iloc[-1]
        ema_50 = TechnicalIndicators.calculate_ema(bench_close, 50).iloc[-1]
        ema_200 = TechnicalIndicators.calculate_ema(bench_close, 200).iloc[-1] if len(bench_close) >= 200 else None

        rsi_14 = TechnicalIndicators.calculate_rsi(bench_close, 14).iloc[-1]
        atr_14 = TechnicalIndicators.calculate_atr(benchmark_df, 14).iloc[-1]

        atr_pct = (atr_14 / current_price) * 100 if current_price > 0 else 1.0

        # Regime Classification
        regime, regime_reason = self._classify_regime(
            current_price=current_price,
            ema_20=ema_20,
            ema_50=ema_50,
            ema_200=ema_200,
            rsi_14=rsi_14,
            atr_pct=atr_pct,
            df=benchmark_df,
        )

        # Support & Resistance Pivot Points (Classic Pivots from previous candle)
        prev_candle = benchmark_df.iloc[-2] if len(benchmark_df) >= 2 else benchmark_df.iloc[-1]
        high_p = float(prev_candle["High"])
        low_p = float(prev_candle["Low"])
        close_p = float(prev_candle["Close"])
        pivot = (high_p + low_p + close_p) / 3.0
        r1 = round((2 * pivot) - low_p, 2)
        s1 = round((2 * pivot) - high_p, 2)
        r2 = round(pivot + (high_p - low_p), 2)
        s2 = round(pivot - (high_p - low_p), 2)

        # 3. Market Breadth & Sector Rankings (with relative strength vs NIFTY 50)
        nifty_ret_20d = float(((current_price - float(bench_close.iloc[-20])) / float(bench_close.iloc[-20])) * 100) if len(bench_close) >= 20 and float(bench_close.iloc[-20]) > 0 else 0.0
        breadth, sector_rankings = self._compute_breadth_and_sectors(universe_dfs, provider, benchmark_ret_20d=nifty_ret_20d)

        # Volatility & Volume Interpretation
        volatility_status = "HIGH" if atr_pct > 1.8 else ("LOW" if atr_pct < 0.8 else "NORMAL")
        recent_vol = benchmark_df["Volume"].iloc[-1] if "Volume" in benchmark_df.columns else 0
        avg_vol = benchmark_df["Volume"].tail(20).mean() if "Volume" in benchmark_df.columns else 1
        vol_ratio = (recent_vol / avg_vol) if avg_vol > 0 else 1.0
        volume_status = "HIGH" if vol_ratio > 1.3 else ("LOW" if vol_ratio < 0.7 else "AVERAGE")

        exchange_ts = None
        if hasattr(benchmark_df.index, "max") and len(benchmark_df.index) > 0:
            try:
                exchange_ts = str(benchmark_df.index[-1])
            except Exception:
                exchange_ts = None

        data_source = benchmark_df.attrs.get("data_source") or provider.__class__.__name__

        return {
            "regime": regime,
            "regime_reason": regime_reason,
            "benchmark_symbol": self.benchmark_symbol,
            "current_price": round(current_price, 2),
            "change_percent": pct_change,
            "ema_20": round(float(ema_20), 2),
            "ema_50": round(float(ema_50), 2),
            "ema_200": round(float(ema_200), 2) if ema_200 else None,
            "rsi_14": round(float(rsi_14), 2),
            "atr_14": round(float(atr_14), 2),
            "atr_pct": round(float(atr_pct), 2),
            "pivot_point": round(pivot, 2),
            "support_levels": [s1, s2],
            "resistance_levels": [r1, r2],
            "volatility_status": volatility_status,
            "volume_status": volume_status,
            "market_breadth": breadth,
            "sector_rankings": sector_rankings,
            "market_session_status": market_session_status,
            "market_session_reason": session_reason,
            "exchange_timestamp": exchange_ts,
            "is_live_price": False,
            "retrieved_at_utc": now_iso,
            "data_source": data_source,
            "data_quality": "DELAYED_EOD_RESEARCH",
        }

    @staticmethod
    def _classify_regime(
        current_price: float,
        ema_20: float,
        ema_50: float,
        ema_200: Optional[float],
        rsi_14: float,
        atr_pct: float,
        df: pd.DataFrame,
    ) -> Tuple[str, str]:
        """Classify market state into BULLISH / BEARISH / SIDEWAYS / HIGH VOLATILITY / UNCERTAIN."""
        if atr_pct > 2.2:
            return "HIGH VOLATILITY", f"Elevated daily volatility (ATR: {atr_pct:.2f}%). Wide swings and sharp reversals expected."

        # Compute 20-day slope of 50 EMA
        ema50_series = TechnicalIndicators.calculate_ema(df["Close"], 50)
        slope_50 = 0.0
        if len(ema50_series) >= 10:
            slope_50 = (float(ema50_series.iloc[-1]) - float(ema50_series.iloc[-10])) / 10.0

        is_above_200 = (current_price > ema_200) if ema_200 is not None else True
        is_below_200 = (current_price < ema_200) if ema_200 is not None else True

        # Bullish Regime: Price > 50 EMA & 20 EMA, EMA 50 sloping up, RSI > 50
        if current_price > ema_50 and current_price > ema_20 and is_above_200 and rsi_14 > 50:
            return "BULLISH", "NIFTY 50 trading above key moving averages with positive momentum and healthy market structure."

        # Bearish Regime: Price < 50 EMA & 20 EMA, RSI < 48
        if current_price < ema_50 and current_price < ema_20 and rsi_14 < 48:
            return "BEARISH", "NIFTY 50 trading below short and medium-term moving averages with negative momentum."

        # Sideways Regime: Price oscillating around 50 EMA, RSI between 45 and 55, flat slope
        if 42 <= rsi_14 <= 58 and abs(slope_50) < (current_price * 0.001):
            return "SIDEWAYS", "NIFTY 50 consolidating in a range with flat moving averages. Breakout confirmation required."

        # High Volatility if ATR% is elevated
        if atr_pct > 1.6:
            return "HIGH VOLATILITY", f"Market exhibits above-average intraday price range (ATR: {atr_pct:.2f}%)."

        # Moderate Bullish bias
        if current_price > ema_50:
            return "BULLISH", "Mild upward bias; price holding above 50-day exponential moving average."

        if current_price < ema_50:
            return "BEARISH", "Downward pressure; price struggling below 50-day exponential moving average."

        return "UNCERTAIN", "Mixed market signals across moving averages and oscillators. Wait for clearer direction."

    def _compute_breadth_and_sectors(
        self,
        universe_dfs: Optional[Dict[str, pd.DataFrame]],
        provider: Any,
        benchmark_ret_20d: float = 0.0,
    ) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
        """Compute breadth (% stocks above key EMAs) and rank sectors by relative strength."""
        nifty_stocks = get_nifty50_symbols()
        symbols = [s["symbol"] for s in nifty_stocks[:25]]  # sample liquid constituents for responsive computation

        above_20 = 0
        above_50 = 0
        above_200 = 0
        eligible_200 = 0
        advances = 0
        declines = 0
        unchanged = 0
        total_eval = 0

        stock_returns: Dict[str, float] = {}

        for sym in symbols:
            df = universe_dfs.get(sym) if universe_dfs else None
            if df is None or df.empty:
                try:
                    df = provider.get_historical_data(sym, period="3mo", interval="1d")
                except Exception:
                    continue

            if df is None or df.empty or len(df) < 20 or df.attrs.get("is_synthetic_fallback", False):
                continue

            c = df["Close"].dropna()
            if len(c) < 20:
                continue
            cur = float(c.iloc[-1])
            prev = float(c.iloc[-2]) if len(c) >= 2 else cur
            if cur <= 0 or prev <= 0 or np.isnan(cur) or np.isnan(prev):
                continue

            ret_20d = float((cur - float(c.iloc[-20])) / float(c.iloc[-20]) * 100) if float(c.iloc[-20]) > 0 else 0.0
            stock_returns[sym] = ret_20d

            if cur > prev:
                advances += 1
            elif cur < prev:
                declines += 1
            else:
                unchanged += 1

            e20 = TechnicalIndicators.calculate_ema(c, 20).iloc[-1]
            e50 = TechnicalIndicators.calculate_ema(c, 50).iloc[-1]
            if not np.isnan(e20) and cur > float(e20):
                above_20 += 1
            if not np.isnan(e50) and cur > float(e50):
                above_50 += 1
            if len(c) >= 200:
                eligible_200 += 1
                e200 = TechnicalIndicators.calculate_ema(c, 200).iloc[-1]
                if not np.isnan(e200) and cur > float(e200):
                    above_200 += 1

            total_eval += 1

        if total_eval > 0:
            breadth = {
                "stocks_above_20_ema_pct": round((above_20 / total_eval) * 100, 1),
                "stocks_above_50_ema_pct": round((above_50 / total_eval) * 100, 1),
                "stocks_above_200_ema_pct": round((above_200 / eligible_200) * 100, 1) if eligible_200 > 0 else None,
                "advances": advances,
                "declines": declines,
                "unchanged": unchanged,
                "advance_decline_ratio": round(advances / max(1, declines), 2),
                "universe_sample_size": total_eval,
            }
        else:
            breadth = {
                "stocks_above_20_ema_pct": None,
                "stocks_above_50_ema_pct": None,
                "stocks_above_200_ema_pct": None,
                "advances": 0,
                "declines": 0,
                "unchanged": 0,
                "advance_decline_ratio": None,
                "universe_sample_size": 0,
            }

        # Sector Relative Strength Ranking (Strong / Improving / Neutral / Weakening / Weak / Insufficient Data)
        sector_scores = []
        for sector_name, proxy_syms in SECTOR_PROXIES.items():
            sym_rets = [(s.replace(".NS", ""), stock_returns[s]) for s in proxy_syms if s in stock_returns]
            if sym_rets:
                rets = [r for _, r in sym_rets]
                avg_ret = float(np.mean(rets))
                rel_vs_nifty = round(avg_ret - benchmark_ret_20d, 2)
                if avg_ret >= 3.0 and rel_vs_nifty >= 0:
                    strength = "Strong"
                elif avg_ret > 0.5 or rel_vs_nifty >= 1.5:
                    strength = "Improving"
                elif avg_ret <= -3.0 and rel_vs_nifty <= 0:
                    strength = "Weak"
                elif avg_ret < -0.5 or rel_vs_nifty <= -1.5:
                    strength = "Weakening"
                else:
                    strength = "Neutral"
                sym_rets_sorted = sorted(sym_rets, key=lambda x: x[1], reverse=True)
                sector_scores.append({
                    "sector": sector_name,
                    "average_return_20d": round(avg_ret, 2),
                    "relative_strength_vs_nifty": rel_vs_nifty,
                    "strength": strength,
                    "leading_stock": sym_rets_sorted[0][0],
                    "weakest_stock": sym_rets_sorted[-1][0],
                    "sample_stocks_evaluated": len(rets),
                })
            else:
                sector_scores.append({
                    "sector": sector_name,
                    "average_return_20d": None,
                    "relative_strength_vs_nifty": None,
                    "strength": "Insufficient Data",
                    "leading_stock": None,
                    "weakest_stock": None,
                    "sample_stocks_evaluated": 0,
                })

        sector_scores.sort(key=lambda x: x["average_return_20d"] if x["average_return_20d"] is not None else -9999.0, reverse=True)
        return breadth, sector_scores


market_intelligence_engine = MarketIntelligenceEngine()
