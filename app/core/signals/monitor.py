"""NEXTRADE AI - Live Market Signal Monitor Engine (Phase 11.5).

Monitors NSE equity symbols using the existing market-data architecture:
- Computes canonical EMA Trend Following, RSI+MACD Momentum, and Combined AI strategies.
- Evaluates strategy consensus (unanimous agreement, majority agreement, or split conflict).
- Enforces strict data-quality validation (rejects missing, empty, or malformed data).
- Explicitly declares data delay and freshness (never labels delayed/EOD prices as real-time).
- Maintains an in-memory audit history of evaluated setups.
- Discloses prominent risk and experimental disclaimer notices.
"""

import logging
from collections import deque
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, List, Optional
import pandas as pd
import numpy as np

from app.core.market_data import get_market_data_provider
from app.core.indicators.technical import TechnicalIndicators
from app.core.signals.generator import SignalGenerator
from app.core.universe.nifty50 import get_stock_by_symbol
from app.schemas.market_monitor import (
    StrategySignalDetail,
    SymbolSignalSnapshot,
    MarketMonitorSummary,
    MarketMonitorResponse,
)

logger = logging.getLogger(__name__)

DEFAULT_WATCHLIST = [
    "RELIANCE.NS",
    "TCS.NS",
    "INFY.NS",
    "HDFCBANK.NS",
    "WIPRO.NS",
    "TATAMOTORS.NS",
    "ICICIBANK.NS",
    "SBIN.NS",
    "BHARTIARTL.NS",
    "ITC.NS",
]


class LiveMarketSignalMonitor:
    """Quantitative live market signal monitor and multi-strategy agreement tracker."""

    def __init__(self, history_size: int = 200):
        self._signal_generator = SignalGenerator()
        self._history: deque = deque(maxlen=history_size)
        self._last_evaluated_at: Optional[datetime] = None
        self._error_count: int = 0

    def evaluate_symbol(self, raw_symbol: str) -> SymbolSignalSnapshot:
        """Inspect market data and evaluate EMA, RSI+MACD, and AI strategies for one symbol."""
        symbol = raw_symbol.strip().upper()
        if not symbol.startswith("^") and not symbol.endswith(".NS") and not symbol.endswith(".BO"):
            symbol = f"{symbol}.NS"

        stock_info = get_stock_by_symbol(symbol.replace(".NS", ""))
        company_name = stock_info["name"] if stock_info else symbol

        provider = get_market_data_provider()
        provider_name = type(provider).__name__
        is_mock = "Mock" in provider_name
        data_source = "SYNTHETIC_MOCK" if is_mock else "YAHOO_FINANCE_DELAYED"

        # 1. Fetch historical bar series
        try:
            df = provider.get_historical_data(symbol, period="3mo", interval="1d")
        except Exception as e:
            self._error_count += 1
            return self._build_error_snapshot(
                symbol=symbol,
                company_name=company_name,
                status="FETCH_FAILED",
                data_source=data_source,
                error_message=f"Failed to fetch market data: {str(e)[:120]}",
            )

        # 2. Strict Data-Quality Validation
        if df is None or df.empty:
            self._error_count += 1
            return self._build_error_snapshot(
                symbol=symbol,
                company_name=company_name,
                status="INSUFFICIENT_DATA",
                data_source=data_source,
                error_message="Market data provider returned an empty dataset. Symbol rejected.",
            )

        if len(df) < 25:
            self._error_count += 1
            return self._build_error_snapshot(
                symbol=symbol,
                company_name=company_name,
                status="INSUFFICIENT_DATA",
                data_source=data_source,
                error_message=f"Insufficient history ({len(df)} bars, minimum 25 required) for indicator stabilization.",
            )

        # Check latest candle validity
        latest_row = df.iloc[-1]
        for col in ["Close", "High", "Low", "Open"]:
            if col not in df.columns or pd.isna(latest_row[col]) or float(latest_row[col]) <= 0.0:
                self._error_count += 1
                return self._build_error_snapshot(
                    symbol=symbol,
                    company_name=company_name,
                    status="MALFORMED_DATA",
                    data_source=data_source,
                    error_message=f"Latest market bar contains invalid/NaN values in {col}. Symbol rejected.",
                )

        # 3. Data Freshness & Timestamp Computation
        last_dt = df.index[-1]
        now_utc = datetime.now(timezone.utc)
        if isinstance(last_dt, pd.Timestamp):
            if last_dt.tzinfo is None:
                last_dt_utc = last_dt.tz_localize("UTC")
            else:
                last_dt_utc = last_dt.tz_convert("UTC")
        else:
            last_dt_utc = now_utc

        age_hours = round(max(0.0, (now_utc - last_dt_utc).total_seconds() / 3600.0), 1)
        if age_hours > 120.0:  # > 5 days (e.g. holiday or halted)
            freshness_status = "STALE"
        elif age_hours < 24.0:
            freshness_status = "RECENT"
        else:
            freshness_status = "SETTLED"

        # 4. Extract Price Metrics
        close_p = float(latest_row["Close"])
        open_p = float(latest_row["Open"])
        high_p = float(latest_row["High"])
        low_p = float(latest_row["Low"])
        volume = int(latest_row["Volume"]) if "Volume" in latest_row and not pd.isna(latest_row["Volume"]) else 0

        prev_close = float(df["Close"].iloc[-2]) if len(df) >= 2 else open_p
        change_1d = round(close_p - prev_close, 2)
        change_1d_pct = round((change_1d / prev_close) * 100, 2) if prev_close > 0 else 0.0

        # 5. Compute Canonical Indicators
        close_series = df["Close"]
        ema20_series = TechnicalIndicators.calculate_ema(close_series, 20)
        ema50_series = TechnicalIndicators.calculate_ema(close_series, 50)
        sma20_series = TechnicalIndicators.calculate_sma(close_series, 20)
        rsi_series = TechnicalIndicators.calculate_rsi(close_series, 14)
        macd_dict = TechnicalIndicators.calculate_macd(close_series)
        atr_series = TechnicalIndicators.calculate_atr(df, 14)

        cur_ema20 = float(ema20_series.iloc[-1])
        cur_ema50 = float(ema50_series.iloc[-1])
        cur_sma20 = float(sma20_series.iloc[-1])
        cur_rsi = float(rsi_series.iloc[-1]) if not pd.isna(rsi_series.iloc[-1]) else 50.0
        cur_macd_hist = float(macd_dict["histogram"].iloc[-1]) if not pd.isna(macd_dict["histogram"].iloc[-1]) else 0.0
        cur_atr = float(atr_series.iloc[-1]) if not pd.isna(atr_series.iloc[-1]) else (close_p * 0.015)

        # 6. Evaluate Strategy 1: EMA Trend Following (EMA_TREND_FOLLOWING)
        ema_sig = self._evaluate_ema_strategy(close_p, cur_ema20, cur_ema50, cur_macd_hist)

        # 7. Evaluate Strategy 2: RSI + MACD Momentum (RSI_MACD_MOMENTUM)
        rsi_sig = self._evaluate_rsi_macd_strategy(close_p, cur_rsi, cur_sma20, cur_macd_hist)

        # 8. Evaluate Strategy 3: Combined AI Strategy (COMBINED_AI)
        ai_sig = self._evaluate_ai_strategy(symbol, df)

        # 9. Strategy Agreement & Consensus
        signals = [ema_sig.signal, rsi_sig.signal, ai_sig.signal]
        buy_count = signals.count("BUY")
        sell_count = signals.count("SELL")
        hold_count = signals.count("HOLD")

        if buy_count == 3:
            consensus = "CONSENSUS_BUY"
            agreement_score = "3/3 Strategies Bullish (Unanimous)"
        elif buy_count == 2:
            consensus = "MAJORITY_BUY"
            agreement_score = "2/3 Strategies Bullish (Majority)"
        elif sell_count == 3:
            consensus = "CONSENSUS_SELL"
            agreement_score = "3/3 Strategies Bearish (Unanimous)"
        elif sell_count == 2:
            consensus = "MAJORITY_SELL"
            agreement_score = "2/3 Strategies Bearish (Majority)"
        elif buy_count >= 1 and sell_count >= 1:
            consensus = "CONFLICT_SPLIT"
            agreement_score = f"Split Conflict ({buy_count} BUY vs {sell_count} SELL)"
        elif hold_count == 3:
            consensus = "CONSENSUS_HOLD"
            agreement_score = "3/3 Strategies Neutral (HOLD)"
        else:
            consensus = "MIXED_NEUTRAL"
            agreement_score = f"Neutral Bias ({hold_count}/3 HOLD)"

        # Target levels
        stop_dist = max(cur_atr * 1.5, close_p * 0.01)
        profit_dist = stop_dist * 2.0
        if "BUY" in consensus:
            stop_loss = round(close_p - stop_dist, 2)
            take_profit = round(close_p + profit_dist, 2)
        elif "SELL" in consensus:
            stop_loss = round(close_p + stop_dist, 2)
            take_profit = round(close_p - profit_dist, 2)
        else:
            stop_loss = round(close_p - stop_dist, 2)
            take_profit = round(close_p + profit_dist, 2)

        snapshot = SymbolSignalSnapshot(
            symbol=symbol,
            company_name=company_name,
            status="VALID",
            data_source=data_source,
            is_realtime=False,
            data_timestamp=last_dt_utc.isoformat(),
            freshness_age_hours=age_hours,
            freshness_status=freshness_status,
            latest_price=round(close_p, 2),
            open_price=round(open_p, 2),
            high_price=round(high_p, 2),
            low_price=round(low_p, 2),
            previous_close=round(prev_close, 2),
            change_1d=change_1d,
            change_1d_pct=change_1d_pct,
            volume=volume,
            indicators={
                "ema20": round(cur_ema20, 2),
                "ema50": round(cur_ema50, 2),
                "sma20": round(cur_sma20, 2),
                "rsi14": round(cur_rsi, 2),
                "macd_histogram": round(cur_macd_hist, 2),
                "atr14": round(cur_atr, 2),
            },
            ema_signal=ema_sig,
            rsi_signal=rsi_sig,
            ai_signal=ai_sig,
            agreement_consensus=consensus,
            agreement_score=agreement_score,
            suggested_stop_loss=stop_loss,
            suggested_take_profit=take_profit,
            risk_reward_ratio=2.0,
            error_message=None,
        )

        # Record in rolling history
        self._record_history(snapshot)
        return snapshot

    def _evaluate_ema_strategy(
        self, close: float, ema20: float, ema50: float, macd_hist: float
    ) -> StrategySignalDetail:
        """Evaluate canonical EMA Trend Following rules."""
        triggers = []
        if close > ema20 and ema20 > ema50 and macd_hist > 0:
            triggers.append(f"Price (₹{close:.2f}) > EMA20 (₹{ema20:.2f})")
            triggers.append(f"EMA20 > EMA50 (Bullish Trend Alignment)")
            triggers.append(f"MACD Histogram Positive (+{macd_hist:.2f})")
            return StrategySignalDetail(
                strategy_name="EMA_TREND_FOLLOWING",
                signal="BUY",
                confidence=0.85,
                rationale="Strong bullish moving-average alignment with positive MACD momentum.",
                key_triggers=triggers,
            )
        elif close < ema20 and ema20 < ema50 and macd_hist < 0:
            triggers.append(f"Price (₹{close:.2f}) < EMA20 (₹{ema20:.2f})")
            triggers.append(f"EMA20 < EMA50 (Bearish Trend Alignment)")
            triggers.append(f"MACD Histogram Negative ({macd_hist:.2f})")
            return StrategySignalDetail(
                strategy_name="EMA_TREND_FOLLOWING",
                signal="SELL",
                confidence=0.80,
                rationale="Bearish moving-average breakdown with negative MACD momentum.",
                key_triggers=triggers,
            )
        else:
            triggers.append(f"EMA20 (₹{ema20:.2f}) vs EMA50 (₹{ema50:.2f}) mixed")
            triggers.append(f"MACD Hist: {macd_hist:.2f}")
            return StrategySignalDetail(
                strategy_name="EMA_TREND_FOLLOWING",
                signal="HOLD",
                confidence=0.50,
                rationale="Moving averages and momentum do not show uniform directional alignment.",
                key_triggers=triggers,
            )

    def _evaluate_rsi_macd_strategy(
        self, close: float, rsi: float, sma20: float, macd_hist: float
    ) -> StrategySignalDetail:
        """Evaluate canonical RSI + MACD Momentum rules."""
        triggers = []
        if (35.0 <= rsi <= 60.0) and macd_hist > 0 and close > sma20:
            triggers.append(f"RSI in healthy momentum zone ({rsi:.1f})")
            triggers.append(f"MACD Histogram positive (+{macd_hist:.2f})")
            triggers.append(f"Price above SMA20 (₹{sma20:.2f})")
            return StrategySignalDetail(
                strategy_name="RSI_MACD_MOMENTUM",
                signal="BUY",
                confidence=0.80,
                rationale="Healthy RSI momentum rebound supported by positive MACD histogram and SMA20 support.",
                key_triggers=triggers,
            )
        elif (rsi > 70.0 or rsi < 30.0) or (macd_hist < 0 and close < sma20):
            if rsi > 70.0:
                triggers.append(f"RSI Overbought ({rsi:.1f} > 70)")
            elif rsi < 30.0:
                triggers.append(f"RSI Severely Oversold ({rsi:.1f} < 30)")
            if macd_hist < 0:
                triggers.append(f"MACD Histogram negative ({macd_hist:.2f})")
            if close < sma20:
                triggers.append(f"Price below SMA20 (₹{sma20:.2f})")
            return StrategySignalDetail(
                strategy_name="RSI_MACD_MOMENTUM",
                signal="SELL",
                confidence=0.75,
                rationale="Overextended or deteriorating momentum; price lost SMA20 or MACD is negative.",
                key_triggers=triggers,
            )
        else:
            triggers.append(f"RSI Neutral ({rsi:.1f})")
            triggers.append(f"MACD Histogram: {macd_hist:.2f}")
            return StrategySignalDetail(
                strategy_name="RSI_MACD_MOMENTUM",
                signal="HOLD",
                confidence=0.50,
                rationale="RSI and MACD are in neutral consolidation range.",
                key_triggers=triggers,
            )

    def _evaluate_ai_strategy(self, symbol: str, df: pd.DataFrame) -> StrategySignalDetail:
        """Evaluate Combined AI statistical model."""
        try:
            sig = self._signal_generator.generate_signal(
                symbol=symbol,
                strategy="COMBINED_AI",
                custom_hist=df,
            )
            raw_type = sig.signal_type.upper()
            if "BUY" in raw_type:
                action = "BUY"
            elif "SELL" in raw_type:
                action = "SELL"
            else:
                action = "HOLD"

            return StrategySignalDetail(
                strategy_name="COMBINED_AI",
                signal=action,
                confidence=round(sig.ai_confidence, 2),
                rationale=sig.rationale[:160],
                key_triggers=sig.technical_triggers[:3],
            )
        except Exception as e:
            return StrategySignalDetail(
                strategy_name="COMBINED_AI",
                signal="HOLD",
                confidence=0.50,
                rationale=f"AI model inference skipped: {str(e)[:80]}",
                key_triggers=["Inference exception"],
            )

    def _build_error_snapshot(
        self,
        symbol: str,
        company_name: str,
        status: str,
        data_source: str,
        error_message: str,
    ) -> SymbolSignalSnapshot:
        """Construct fallback snapshot for rejected symbols."""
        empty_detail = StrategySignalDetail(
            strategy_name="N/A",
            signal="HOLD",
            confidence=0.0,
            rationale="Data unavailable",
            key_triggers=[],
        )
        return SymbolSignalSnapshot(
            symbol=symbol,
            company_name=company_name,
            status=status,
            data_source=data_source,
            is_realtime=False,
            data_timestamp=None,
            freshness_age_hours=None,
            freshness_status="STALE",
            latest_price=None,
            open_price=None,
            high_price=None,
            low_price=None,
            previous_close=None,
            change_1d=None,
            change_1d_pct=None,
            volume=None,
            indicators={},
            ema_signal=empty_detail,
            rsi_signal=empty_detail,
            ai_signal=empty_detail,
            agreement_consensus="MIXED_NEUTRAL",
            agreement_score="Data Incomplete / Rejected",
            suggested_stop_loss=None,
            suggested_take_profit=None,
            risk_reward_ratio=None,
            error_message=error_message,
        )

    def _record_history(self, snapshot: SymbolSignalSnapshot) -> None:
        """Record evaluation into thread-safe rolling history."""
        self._history.appendleft(
            {
                "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                "symbol": snapshot.symbol,
                "status": snapshot.status,
                "latest_price": snapshot.latest_price,
                "ema_signal": snapshot.ema_signal.signal,
                "rsi_signal": snapshot.rsi_signal.signal,
                "ai_signal": snapshot.ai_signal.signal,
                "agreement_consensus": snapshot.agreement_consensus,
                "data_source": snapshot.data_source,
                "freshness_status": snapshot.freshness_status,
            }
        )

    def evaluate_watchlist(
        self, symbols: Optional[List[str]] = None
    ) -> MarketMonitorResponse:
        """Evaluate all symbols in the watchlist and compile summary response."""
        target_symbols = symbols if symbols and len(symbols) > 0 else DEFAULT_WATCHLIST
        snapshots: List[SymbolSignalSnapshot] = []

        now_utc = datetime.now(timezone.utc)
        self._last_evaluated_at = now_utc

        provider = get_market_data_provider()
        provider_name = type(provider).__name__

        consensus_buys = 0
        majority_buys = 0
        consensus_sells = 0
        majority_sells = 0
        conflicts = 0
        holds = 0
        valid_count = 0
        rejected_count = 0

        for sym in target_symbols:
            snap = self.evaluate_symbol(sym)
            snapshots.append(snap)
            if snap.status == "VALID":
                valid_count += 1
                c = snap.agreement_consensus
                if c == "CONSENSUS_BUY":
                    consensus_buys += 1
                elif c == "MAJORITY_BUY":
                    majority_buys += 1
                elif c == "CONSENSUS_SELL":
                    consensus_sells += 1
                elif c == "MAJORITY_SELL":
                    majority_sells += 1
                elif c == "CONFLICT_SPLIT":
                    conflicts += 1
                else:
                    holds += 1
            else:
                rejected_count += 1

        summary = MarketMonitorSummary(
            evaluated_at_utc=now_utc.isoformat(),
            total_monitored=len(snapshots),
            valid_count=valid_count,
            rejected_count=rejected_count,
            consensus_buys=consensus_buys,
            majority_buys=majority_buys,
            consensus_sells=consensus_sells,
            majority_sells=majority_sells,
            conflicts=conflicts,
            holds=holds,
            provider_name=provider_name,
            disclaimer_banner=(
                "⚠️ NOTICE: Algorithmic setups are experimental research simulations for paper trading only. "
                "Past patterns do not guarantee future returns. No warranty of profitability is provided."
            ),
            data_freshness_warning=(
                "⚠️ DATA SOURCE DISCLOSURE: Market data is provided via Yahoo Finance (~15-min delayed during market hours). "
                "Historical and delayed prices are NEVER real-time execution pricing."
            ),
        )

        return MarketMonitorResponse(summary=summary, snapshots=snapshots)

    def get_history(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Retrieve recent evaluation history."""
        return list(self._history)[:limit]

    @staticmethod
    def get_market_session() -> Dict[str, Any]:
        """Compute current Indian market session and timestamps in IST."""
        ist = timezone(timedelta(hours=5, minutes=30))
        now_utc = datetime.now(timezone.utc)
        now_ist = now_utc.astimezone(ist)

        is_weekend = now_ist.weekday() >= 5
        t = now_ist.time()
        from datetime import time as dt_time

        if is_weekend:
            session_status = "CLOSED"
            session_label = "Market Closed (Weekend)"
        elif dt_time(9, 0) <= t < dt_time(9, 15):
            session_status = "PRE_OPEN"
            session_label = "Pre-Open Session (09:00 - 09:15 IST)"
        elif dt_time(9, 15) <= t < dt_time(15, 30):
            session_status = "OPEN"
            session_label = "Market Open (09:15 - 15:30 IST)"
        elif dt_time(15, 30) <= t < dt_time(16, 0):
            session_status = "POST_CLOSE"
            session_label = "Post-Close Session (15:30 - 16:00 IST)"
        else:
            session_status = "CLOSED"
            session_label = "Market Closed (Reopens Mon-Fri 09:15 IST)"

        return {
            "session_status": session_status,
            "session_label": session_label,
            "timestamp_ist": now_ist.strftime("%d %b %Y, %I:%M:%S %p IST"),
            "timestamp_utc": now_utc.isoformat(),
        }

    def get_market_overview(self) -> Dict[str, Any]:
        """Fetch NIFTY 50 index performance and current market session."""
        session_info = self.get_market_session()
        provider = get_market_data_provider()

        nifty_data = None
        try:
            df = provider.get_historical_data("^NSEI", period="5d", interval="1d")
            if df is not None and not df.empty and len(df) >= 2:
                latest_close = float(df["Close"].iloc[-1])
                prev_close = float(df["Close"].iloc[-2])
                chg = round(latest_close - prev_close, 2)
                chg_pct = round((chg / prev_close) * 100, 2)
                nifty_data = {
                    "available": True,
                    "index_name": "NIFTY 50",
                    "latest_price": round(latest_close, 2),
                    "previous_close": round(prev_close, 2),
                    "change": chg,
                    "change_pct": chg_pct,
                    "source": "Yahoo Finance (^NSEI)",
                }
        except Exception as e:
            logger.warning(f"Failed to fetch NIFTY 50 index: {e}")

        return {
            "session": session_info,
            "nifty50": nifty_data,
        }

    def get_status(self) -> Dict[str, Any]:
        """Retrieve monitor engine operational status."""
        provider = get_market_data_provider()
        return {
            "status": "OPERATIONAL",
            "provider": type(provider).__name__,
            "total_history_recorded": len(self._history),
            "last_evaluated_at_utc": (
                self._last_evaluated_at.isoformat() if self._last_evaluated_at else None
            ),
            "error_count": self._error_count,
            "read_only": True,
            "live_trading_enabled": False,
        }


# Global singleton instance
market_signal_monitor = LiveMarketSignalMonitor()
