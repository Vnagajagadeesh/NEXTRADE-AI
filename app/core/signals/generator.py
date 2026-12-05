"""NEXTRADE AI - Algorithmic Signal Generation Engine.

Synthesizes technical indicator regimes (RSI, MACD, SMA) with machine learning directional probabilities
to produce actionable simulated trading signals with disciplined stop-loss and take-profit targets.
Persists generated signals and evaluates forward outcomes without look-ahead bias.
"""

import json
import uuid
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional
import pandas as pd
from sqlalchemy.orm import Session

from app.core.market_data import get_market_data_provider
from app.core.indicators.technical import TechnicalIndicators
from app.core.prediction.baseline_model import BaselineAIModel
from app.schemas.prediction import TradingSignal
from app.models.signal import SignalRecord


class SignalGenerator:
    """Quantitative signal generation and tracking system."""

    def __init__(self):
        self.ai_model = BaselineAIModel()

    def generate_signal(
        self,
        symbol: str,
        strategy: str = "COMBINED_AI",
        custom_hist: Optional[pd.DataFrame] = None,
    ) -> TradingSignal:
        """Compute rule-based and AI-assisted trading signal for a stock."""
        if custom_hist is not None and not custom_hist.empty:
            hist = custom_hist.copy()
        else:
            provider = get_market_data_provider()
            hist = provider.get_historical_data(symbol, period="3mo", interval="1d")

        if hist.empty or len(hist) < 20:
            raise ValueError(f"Insufficient market data for {symbol} to generate signals.")

        attrs = getattr(hist, "attrs", {}) or {}
        if attrs.get("is_synthetic_fallback") is True or attrs.get("data_source") == "SYNTHETIC_FALLBACK":
            raise ValueError(
                f"Synthetic fallback data active for {symbol}; refusing to generate actionable trading signals."
            )

        indicators = TechnicalIndicators.compute_all_indicators(hist, symbol=symbol)
        latest_price = indicators["latest_close"]
        rsi = indicators["rsi_14"]
        macd_hist = indicators["macd_histogram"]
        sma_20 = indicators["sma_20"]
        atr = indicators["atr_14"] or (latest_price * 0.015)

        # AI Prediction inference
        ai_dir = "NEUTRAL"
        ai_conf = 0.5
        if strategy in ["COMBINED_AI", "ML_DIRECTIONAL"]:
            try:
                prediction = self.ai_model.predict_direction(symbol, hist, horizon_days=5)
                ai_dir = prediction["predicted_direction"]
                ai_conf = prediction["confidence_score"]
            except Exception:
                ai_dir = "NEUTRAL"
                ai_conf = 0.5

        triggers = []
        score = 50.0  # neutral starting point

        # 1. Strategy Logic branching
        if strategy == "ML_DIRECTIONAL":
            # Pure ML Directional Strategy
            if ai_dir == "UP":
                score = 50.0 + (ai_conf * 45.0)
                triggers.append(f"ML Directional Model Forecasts UP (Confidence: {ai_conf:.1%})")
            elif ai_dir == "DOWN":
                score = 50.0 - (ai_conf * 45.0)
                triggers.append(f"ML Directional Model Forecasts DOWN (Confidence: {ai_conf:.1%})")
            else:
                triggers.append("ML Directional Model Neutral")
        elif strategy == "TECHNICAL_MOMENTUM":
            # Pure Technical Strategy (No ML)
            if rsi < 32:
                score += 20
                triggers.append(f"RSI Oversold ({rsi:.1f} < 32)")
            elif rsi > 68:
                score -= 20
                triggers.append(f"RSI Overbought ({rsi:.1f} > 68)")

            if latest_price > sma_20:
                score += 15
                triggers.append(f"Price above SMA-20 (₹{sma_20:.2f})")
            else:
                score -= 15
                triggers.append(f"Price below SMA-20 (₹{sma_20:.2f})")

            if macd_hist > 0:
                score += 15
                triggers.append(f"Positive MACD Momentum (+{macd_hist:.2f})")
            else:
                score -= 15
                triggers.append(f"Negative MACD Momentum ({macd_hist:.2f})")
        else:
            # COMBINED_AI: Hybrid Technical + ML
            if rsi < 32:
                score += 15
                triggers.append(f"RSI Oversold ({rsi:.1f} < 32)")
            elif rsi > 68:
                score -= 15
                triggers.append(f"RSI Overbought ({rsi:.1f} > 68)")
            elif 48 <= rsi <= 60:
                score += 5
                triggers.append(f"RSI Healthy Momentum ({rsi:.1f})")

            if latest_price > sma_20:
                score += 12
                triggers.append(f"Price above SMA-20 (₹{sma_20:.2f})")
            else:
                score -= 12
                triggers.append(f"Price below SMA-20 (₹{sma_20:.2f})")

            if macd_hist > 0:
                score += 10
                triggers.append(f"Positive MACD Momentum (+{macd_hist:.2f})")
            else:
                score -= 10
                triggers.append(f"Negative MACD Momentum ({macd_hist:.2f})")

            if ai_dir == "UP":
                score += (ai_conf - 0.5) * 30
                triggers.append(f"AI Model Forecasts UP (Confidence: {ai_conf:.1%})")
            elif ai_dir == "DOWN":
                score -= (ai_conf - 0.5) * 30
                triggers.append(f"AI Model Forecasts DOWN (Confidence: {ai_conf:.1%})")

        # Classify final signal
        score = max(0.0, min(100.0, score))
        if score >= 75:
            signal_type = "STRONG_BUY"
        elif score >= 60:
            signal_type = "BUY"
        elif score <= 25:
            signal_type = "STRONG_SELL"
        elif score <= 40:
            signal_type = "SELL"
        else:
            signal_type = "HOLD"

        # Calculate disciplined targets (Risk/Reward ~ 1:2 based on 1.5 ATR stop)
        stop_distance = max(atr * 1.5, latest_price * 0.01)
        profit_distance = stop_distance * 2.0

        if "BUY" in signal_type:
            entry = latest_price
            stop_loss = round(entry - stop_distance, 2)
            take_profit = round(entry + profit_distance, 2)
        elif "SELL" in signal_type:
            entry = latest_price
            stop_loss = round(entry + stop_distance, 2)
            take_profit = round(entry - profit_distance, 2)
        else:
            entry = latest_price
            stop_loss = round(entry - stop_distance, 2)
            take_profit = round(entry + profit_distance, 2)

        rr_ratio = round(profit_distance / stop_distance, 2)

        rationale = (
            f"{signal_type} derived from {strategy} strategy with {len(triggers)} triggers. "
            f"Technical sentiment is {indicators['trend_sentiment']}, AI confidence {ai_conf:.1%}."
        )

        return TradingSignal(
            symbol=symbol,
            signal_type=signal_type,
            signal_strength=round(score, 1),
            suggested_entry_price=round(entry, 2),
            suggested_stop_loss=stop_loss,
            suggested_take_profit=take_profit,
            risk_reward_ratio=rr_ratio,
            technical_triggers=triggers,
            ai_confidence=ai_conf,
            rationale=rationale,
        )

    @classmethod
    def record_signal(
        cls,
        db: Session,
        signal: TradingSignal,
        strategy_name: str = "COMBINED_AI",
        model_version: str = "baseline_v1",
        executed: bool = False,
        is_dry_run: bool = True,
        data_source: Optional[str] = None,
        source_timestamp: Optional[str] = None,
        market_session_status: Optional[str] = None,
        rejection_or_skip_reason: Optional[str] = None,
        execution_order_id: Optional[str] = None,
        slippage_and_fees_pct: float = 0.15,
    ) -> SignalRecord:
        """Persist generated signal into database for audit and outcome tracking."""
        sig_id = f"SIG-{uuid.uuid4().hex[:10].upper()}"
        now_dt = datetime.now(timezone.utc)
        record = SignalRecord(
            signal_id=sig_id,
            symbol=signal.symbol,
            generated_at=now_dt,
            strategy_name=strategy_name,
            model_version=model_version,
            signal_direction=signal.signal_type,
            signal_strength=signal.signal_strength,
            entry_reference_price=signal.suggested_entry_price,
            suggested_stop_loss=signal.suggested_stop_loss,
            suggested_take_profit=signal.suggested_take_profit,
            risk_reward_ratio=signal.risk_reward_ratio,
            confidence_score=signal.ai_confidence,
            technical_triggers=json.dumps(signal.technical_triggers),
            executed=executed,
            is_dry_run=is_dry_run,
            data_source=data_source or "SYNTHETIC_MOCK",
            source_timestamp=source_timestamp or now_dt.isoformat(),
            market_session_status=market_session_status or "REGULAR_OPEN",
            execution_order_id=execution_order_id,
            rejection_or_skip_reason=rejection_or_skip_reason,
            outcome_status="EXECUTED" if executed else ("SKIPPED" if "HOLD" in signal.signal_type or rejection_or_skip_reason else "PENDING"),
            slippage_and_fees_pct=slippage_and_fees_pct,
            is_ambiguous=False,
        )
        db.add(record)
        db.commit()
        db.refresh(record)
        return record

    @classmethod
    def evaluate_signal_outcomes(cls, db: Session, symbol: Optional[str] = None) -> Dict[str, Any]:
        """Evaluate pending or executed signals against subsequent market prices.
        
        Includes:
        1. Ambiguous candle detection (when High >= TP and Low <= SL in same bar).
        2. Conservative outcome classification (never assumes profit on ambiguous touch).
        3. Deduction of 0.05% slippage + Indian regulatory fees.
        4. Elapsed bars/time tracking without look-ahead bias.
        """
        provider = get_market_data_provider()
        now_utc = datetime.now(timezone.utc)

        # Look at records in PENDING or EXECUTED status
        query = db.query(SignalRecord).filter(SignalRecord.outcome_status.in_(["PENDING", "EXECUTED"]))
        if symbol:
            query = query.filter(SignalRecord.symbol == symbol)
        active_signals = query.all()

        evaluated = 0
        targets_hit = 0
        stops_hit = 0
        ambiguous_count = 0
        pending = 0

        from app.core.execution.costs import calculate_roundtrip_delivery_charges

        for rec in active_signals:
            try:
                entry = rec.entry_reference_price
                sl = rec.suggested_stop_loss
                tp = rec.suggested_take_profit
                is_buy = "BUY" in rec.signal_direction
                is_sell = "SELL" in rec.signal_direction

                if not (is_buy or is_sell):
                    rec.outcome_status = "SKIPPED"
                    rec.evaluated_at = now_utc
                    evaluated += 1
                    continue

                # 1. Attempt candle-level evaluation via historical data
                candle_evaluated = False
                try:
                    hist = provider.get_historical_data(rec.symbol, period="5d", interval="1d")
                    if not hist.empty and len(hist) > 0:
                        # Normalize columns to lowercase
                        hist_cols = {c: c.lower() for c in hist.columns}
                        df = hist.rename(columns=hist_cols)
                        
                        # Inspect candles occurring strictly AFTER signal generation
                        bars_checked = 0
                        for idx, row in df.iterrows():
                            # STRICT LOOK-AHEAD BIAS FILTER:
                            # Skip any candle that occurred on or before signal generation
                            candle_dt = idx.to_pydatetime() if hasattr(idx, "to_pydatetime") else idx
                            if hasattr(candle_dt, "date"):
                                if hasattr(candle_dt, "hour") and (candle_dt.hour != 0 or candle_dt.minute != 0):
                                    c_time = candle_dt if candle_dt.tzinfo else candle_dt.replace(tzinfo=timezone.utc)
                                    if c_time <= rec.generated_at:
                                        continue
                                else:
                                    # Daily candle: must be strictly on a date after signal creation
                                    if candle_dt.date() <= rec.generated_at.date():
                                        continue

                            high_p = float(row.get("high", 0.0))
                            low_p = float(row.get("low", 0.0))
                            open_p = float(row.get("open", 0.0))
                            if high_p <= 0 or low_p <= 0:
                                continue
                            bars_checked += 1

                            # Gap detection & penetration
                            # For BUY:
                            # - Gap down through SL at open: exit price is open_p (worse than SL)
                            # - Gap up through TP at open: exit price is open_p (better than TP)
                            if is_buy:
                                is_sl_touched = (low_p <= sl)
                                sl_exit = min(open_p, sl) if (open_p > 0 and open_p <= sl) else sl

                                is_tp_touched = (high_p >= tp)
                                tp_exit = max(open_p, tp) if (open_p > 0 and open_p >= tp) else tp
                            else:
                                # For SELL:
                                is_sl_touched = (high_p >= sl)
                                sl_exit = max(open_p, sl) if (open_p > 0 and open_p >= sl) else sl

                                is_tp_touched = (low_p <= tp)
                                tp_exit = min(open_p, tp) if (open_p > 0 and open_p <= tp) else tp

                            if is_sl_touched and is_tp_touched:
                                # AMBIGUOUS CANDLE DETECTED: both targets traversed in same candle
                                # Conservative rule: NEVER assume profit; treat as loss at SL exit
                                rec.is_ambiguous = True
                                rec.outcome_status = "AMBIGUOUS"
                                roundtrip = calculate_roundtrip_delivery_charges(
                                    entry_price=entry,
                                    exit_price=sl_exit,
                                    quantity=1,
                                    slippage_pct_per_leg=0.05,
                                )
                                rec.outcome_pnl_percent = roundtrip["gross_pnl_pct"]
                                rec.net_outcome_pnl_percent = roundtrip["net_pnl_pct"]
                                rec.bars_to_outcome = bars_checked
                                rec.evaluated_at = now_utc
                                ambiguous_count += 1
                                evaluated += 1
                                candle_evaluated = True
                                break
                            elif is_sl_touched:
                                rec.outcome_status = "STOP_LOSS_HIT"
                                roundtrip = calculate_roundtrip_delivery_charges(
                                    entry_price=entry,
                                    exit_price=sl_exit,
                                    quantity=1,
                                    slippage_pct_per_leg=0.05,
                                )
                                rec.outcome_pnl_percent = roundtrip["gross_pnl_pct"]
                                rec.net_outcome_pnl_percent = roundtrip["net_pnl_pct"]
                                rec.bars_to_outcome = bars_checked
                                rec.evaluated_at = now_utc
                                stops_hit += 1
                                evaluated += 1
                                candle_evaluated = True
                                break
                            elif is_tp_touched:
                                rec.outcome_status = "TARGET_REACHED"
                                roundtrip = calculate_roundtrip_delivery_charges(
                                    entry_price=entry,
                                    exit_price=tp_exit,
                                    quantity=1,
                                    slippage_pct_per_leg=0.05,
                                )
                                rec.outcome_pnl_percent = roundtrip["gross_pnl_pct"]
                                rec.net_outcome_pnl_percent = roundtrip["net_pnl_pct"]
                                rec.bars_to_outcome = bars_checked
                                rec.evaluated_at = now_utc
                                targets_hit += 1
                                evaluated += 1
                                candle_evaluated = True
                                break
                except Exception:
                    candle_evaluated = False

                if candle_evaluated:
                    continue

                # 2. Fallback to latest market quote (with stale-data guard)
                quote = provider.get_market_quote(rec.symbol) if hasattr(provider, "get_market_quote") else provider.get_latest_price(rec.symbol)
                if isinstance(quote, dict):
                    current_price = float(quote.get("latest_price", quote.get("price", 0.0)))
                    is_stale = quote.get("is_stale", False)
                else:
                    current_price = float(quote)
                    is_stale = False

                # Reject stale or missing prices from generating execution outcomes
                if is_stale or not current_price or current_price <= 0:
                    pending += 1
                    continue

                if is_buy:
                    if current_price >= tp:
                        rec.outcome_status = "TARGET_REACHED"
                        roundtrip = calculate_roundtrip_delivery_charges(
                            entry_price=entry,
                            exit_price=current_price,
                            quantity=1,
                            slippage_pct_per_leg=0.05,
                        )
                        rec.outcome_pnl_percent = roundtrip["gross_pnl_pct"]
                        rec.net_outcome_pnl_percent = roundtrip["net_pnl_pct"]
                        rec.bars_to_outcome = 1
                        rec.evaluated_at = now_utc
                        targets_hit += 1
                        evaluated += 1
                    elif current_price <= sl:
                        rec.outcome_status = "STOP_LOSS_HIT"
                        roundtrip = calculate_roundtrip_delivery_charges(
                            entry_price=entry,
                            exit_price=current_price,
                            quantity=1,
                            slippage_pct_per_leg=0.05,
                        )
                        rec.outcome_pnl_percent = roundtrip["gross_pnl_pct"]
                        rec.net_outcome_pnl_percent = roundtrip["net_pnl_pct"]
                        rec.bars_to_outcome = 1
                        rec.evaluated_at = now_utc
                        stops_hit += 1
                        evaluated += 1
                    else:
                        pending += 1
                elif is_sell:
                    if current_price <= tp:
                        rec.outcome_status = "TARGET_REACHED"
                        roundtrip = calculate_roundtrip_delivery_charges(
                            entry_price=entry,
                            exit_price=current_price,
                            quantity=1,
                            slippage_pct_per_leg=0.05,
                        )
                        rec.outcome_pnl_percent = roundtrip["gross_pnl_pct"]
                        rec.net_outcome_pnl_percent = roundtrip["net_pnl_pct"]
                        rec.bars_to_outcome = 1
                        rec.evaluated_at = now_utc
                        targets_hit += 1
                        evaluated += 1
                    elif current_price >= sl:
                        rec.outcome_status = "STOP_LOSS_HIT"
                        roundtrip = calculate_roundtrip_delivery_charges(
                            entry_price=entry,
                            exit_price=current_price,
                            quantity=1,
                            slippage_pct_per_leg=0.05,
                        )
                        rec.outcome_pnl_percent = roundtrip["gross_pnl_pct"]
                        rec.net_outcome_pnl_percent = roundtrip["net_pnl_pct"]
                        rec.bars_to_outcome = 1
                        rec.evaluated_at = now_utc
                        stops_hit += 1
                        evaluated += 1
                    else:
                        pending += 1
            except Exception:
                pending += 1
                continue

        db.commit()

        return {
            "evaluated_signals_count": evaluated,
            "targets_reached_count": targets_hit,
            "stop_losses_hit_count": stops_hit,
            "ambiguous_count": ambiguous_count,
            "still_pending_count": pending,
            "message": (
                f"Evaluated {evaluated} signals: {targets_hit} targets hit, "
                f"{stops_hit} stop-losses hit, {ambiguous_count} ambiguous, {pending} pending."
            ),
        }

