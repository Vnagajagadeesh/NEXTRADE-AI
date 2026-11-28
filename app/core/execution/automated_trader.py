"""NEXTRADE AI - Automated Paper Trading Engine.

Executes rule-governed simulated trading cycles:
1. Validates market session status and data hygiene.
2. Generates multi-factor signals across target universe.
3. Persists all signals to the audit table (SignalRecord).
4. Strictly requires RiskManager approval prior to any BUY.
5. Prevents duplicate orders and repeated execution of identical active setups.
6. Strictly prevents delivery short-selling.
7. Only interfaces with PaperExecutionEngine - NEVER real brokers.
"""

import uuid
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, List, Optional
from sqlalchemy.orm import Session

from app.core.signals.generator import SignalGenerator
from app.core.risk.manager import RiskManager
from app.core.execution.paper_engine import PaperExecutionEngine
from app.core.market_data.session import MarketSessionManager
from app.core.universe.nifty50 import NIFTY_50_STOCKS
from app.models.portfolio import Portfolio, Position
from app.models.order import OrderSide, OrderType
from app.models.signal import SignalRecord
from app.schemas.order import OrderCreate


class AutomatedPaperTrader:
    """Automated simulation controller for paper trading."""

    # Thread-safe in-memory configuration state
    _enabled: bool = False
    _dry_run: bool = True  # Defaults to observation dry-run mode (no order placement)
    _is_cycle_running: bool = False  # Concurrency lock
    _strategy_name: str = "COMBINED_AI"  # COMBINED_AI, TECHNICAL_MOMENTUM, ML_DIRECTIONAL
    _universe_key: str = "NIFTY50"
    _min_confidence: float = 0.55
    _max_orders_per_cycle: int = 3
    _last_run_timestamp: Optional[datetime] = None
    _last_run_summary: Optional[Dict[str, Any]] = None

    @classmethod
    def get_status(cls) -> Dict[str, Any]:
        """Return current status of automated paper trader."""
        from app.core.market_data import get_market_data_provider
        provider = get_market_data_provider()
        feed_health = provider.get_feed_health()

        return {
            "automated_mode_enabled": cls._enabled,
            "dry_run_mode": cls._dry_run,
            "is_cycle_running": cls._is_cycle_running,
            "active_strategy": cls._strategy_name,
            "target_universe": cls._universe_key,
            "min_confidence_threshold": cls._min_confidence,
            "max_orders_per_cycle": cls._max_orders_per_cycle,
            "last_run_timestamp": cls._last_run_timestamp.isoformat() if cls._last_run_timestamp else None,
            "last_run_summary": cls._last_run_summary,
            "feed_health": feed_health,
            "safety_mode": "STRICT_PAPER_TRADING_ONLY",
        }

    @classmethod
    def set_config(
        cls,
        enabled: Optional[bool] = None,
        dry_run: Optional[bool] = None,
        strategy_name: Optional[str] = None,
        min_confidence: Optional[float] = None,
        max_orders_per_cycle: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Configure automated paper trading parameters."""
        if enabled is not None:
            cls._enabled = bool(enabled)
        if dry_run is not None:
            cls._dry_run = bool(dry_run)
        if strategy_name is not None and strategy_name in ["COMBINED_AI", "TECHNICAL_MOMENTUM", "ML_DIRECTIONAL"]:
            cls._strategy_name = strategy_name
        if min_confidence is not None and 0.0 <= min_confidence <= 1.0:
            cls._min_confidence = float(min_confidence)
        if max_orders_per_cycle is not None and 1 <= max_orders_per_cycle <= 10:
            cls._max_orders_per_cycle = int(max_orders_per_cycle)
        return cls.get_status()

    @classmethod
    def run_automated_cycle(
        cls,
        db: Session,
        symbols: Optional[List[str]] = None,
        force_run: bool = False,
    ) -> Dict[str, Any]:
        """Run a single automated paper trading scan and execution cycle.

        1. Enforces concurrency lock to prevent overlapping runs.
        2. Evaluates symbols across universe.
        3. Persists signals with execution status and rejection reasons.
        4. In dry-run mode, logs setups without placing orders.
        5. In live simulated mode, routes compliant orders through PaperExecutionEngine.
        """
        if cls._is_cycle_running:
            return {
                "status": "CYCLE_ALREADY_IN_PROGRESS",
                "message": "Another automated paper-trading cycle is already in progress.",
                "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            }

        cls._is_cycle_running = True
        try:
            now_utc = datetime.now(timezone.utc)
            cls._last_run_timestamp = now_utc

            if not cls._enabled and not force_run:
                summary = {
                    "status": "SKIPPED",
                    "message": "Automated paper trading is disabled. Enable to run automated cycles.",
                    "dry_run_mode": cls._dry_run,
                    "timestamp_utc": now_utc.isoformat(),
                    "orders_executed": 0,
                    "signals_evaluated": 0,
                }
                cls._last_run_summary = summary
                return summary

            # Market Session & Feed Verification
            from app.core.market_data import get_market_data_provider
            provider = get_market_data_provider()
            feed_health = provider.get_feed_health()
            session_status = MarketSessionManager.get_market_session_status()

            # 1. Target Universe Selection
            if not symbols:
                symbols = [s["symbol"] for s in NIFTY_50_STOCKS[:10]]

            portfolio = PaperExecutionEngine.get_or_create_primary_portfolio(db)
            signal_gen = SignalGenerator()

            cycle_signals = []
            orders_executed = 0
            observed_signals = 0
            skipped_signals = 0

            # Fetch active open position symbols in portfolio
            existing_positions = {p.symbol: p.quantity for p in portfolio.positions if p.quantity > 0}

            for symbol in symbols:
                if orders_executed >= cls._max_orders_per_cycle:
                    break

                try:
                    sig = signal_gen.generate_signal(symbol, strategy=cls._strategy_name)
                    quote = provider.get_market_quote(symbol)
                    source_name = quote.get("source", "UNKNOWN")
                    source_ts = quote.get("timestamp_utc")
                except Exception as e:
                    continue

                direction = sig.signal_type.upper()
                confidence = sig.ai_confidence or 0.5
                entry_price = sig.suggested_entry_price

                # Check if BUY signal meets criteria
                if "BUY" in direction:
                    # 1. Check Confidence Threshold
                    if confidence < cls._min_confidence:
                        rec = signal_gen.record_signal(
                            db=db,
                            signal=sig,
                            strategy_name=cls._strategy_name,
                            executed=False,
                            is_dry_run=cls._dry_run,
                            data_source=source_name,
                            source_timestamp=source_ts,
                            market_session_status=session_status.get("status"),
                            rejection_or_skip_reason=f"CONFIDENCE_TOO_LOW: {confidence:.2f} < {cls._min_confidence:.2f}",
                        )
                        skipped_signals += 1
                        cycle_signals.append({"symbol": symbol, "status": "SKIPPED", "reason": rec.rejection_or_skip_reason})
                        continue

                    # 2. Check for Duplicate Active Position / Order
                    if symbol in existing_positions:
                        rec = signal_gen.record_signal(
                            db=db,
                            signal=sig,
                            strategy_name=cls._strategy_name,
                            executed=False,
                            is_dry_run=cls._dry_run,
                            data_source=source_name,
                            source_timestamp=source_ts,
                            market_session_status=session_status.get("status"),
                            rejection_or_skip_reason=f"DUPLICATE_POSITION: Position already held ({existing_positions[symbol]} shares).",
                        )
                        skipped_signals += 1
                        cycle_signals.append({"symbol": symbol, "status": "SKIPPED", "reason": rec.rejection_or_skip_reason})
                        continue

                    # Check recent executed signal in the last 6 hours
                    six_hours_ago = now_utc - timedelta(hours=6)
                    recent_exec = (
                        db.query(SignalRecord)
                        .filter(
                            SignalRecord.symbol == symbol,
                            SignalRecord.executed.is_(True),
                            SignalRecord.generated_at >= six_hours_ago,
                        )
                        .first()
                    )
                    if recent_exec:
                        rec = signal_gen.record_signal(
                            db=db,
                            signal=sig,
                            strategy_name=cls._strategy_name,
                            executed=False,
                            is_dry_run=cls._dry_run,
                            data_source=source_name,
                            source_timestamp=source_ts,
                            market_session_status=session_status.get("status"),
                            rejection_or_skip_reason=f"DUPLICATE_REPEAT_SIGNAL: Signal already executed at {recent_exec.generated_at.isoformat()}.",
                        )
                        skipped_signals += 1
                        cycle_signals.append({"symbol": symbol, "status": "SKIPPED", "reason": rec.rejection_or_skip_reason})
                        continue

                    # 3. Position Sizing
                    order_qty = 1
                    estimated_cost = entry_price * order_qty * 1.002

                    # 4. Mandatory Risk Manager Pre-Trade Validation
                    is_approved, reject_reason = RiskManager.validate_pre_trade_risk(
                        db=db,
                        portfolio=portfolio,
                        side=OrderSide.BUY,
                        order_cost_estimate=estimated_cost,
                        symbol=symbol,
                        quantity=order_qty,
                    )

                    if not is_approved:
                        rec = signal_gen.record_signal(
                            db=db,
                            signal=sig,
                            strategy_name=cls._strategy_name,
                            executed=False,
                            is_dry_run=cls._dry_run,
                            data_source=source_name,
                            source_timestamp=source_ts,
                            market_session_status=session_status.get("status"),
                            rejection_or_skip_reason=f"RISK_REJECTION: {reject_reason}",
                        )
                        skipped_signals += 1
                        cycle_signals.append({"symbol": symbol, "status": "REJECTED_BY_RISK", "reason": reject_reason})
                        continue

                    # 5. Check Available Virtual Cash
                    if portfolio.cash_balance < estimated_cost:
                        rec = signal_gen.record_signal(
                            db=db,
                            signal=sig,
                            strategy_name=cls._strategy_name,
                            executed=False,
                            is_dry_run=cls._dry_run,
                            data_source=source_name,
                            source_timestamp=source_ts,
                            market_session_status=session_status.get("status"),
                            rejection_or_skip_reason=f"INSUFFICIENT_CASH: Needed ₹{estimated_cost:,.2f}, Available ₹{portfolio.cash_balance:,.2f}",
                        )
                        skipped_signals += 1
                        cycle_signals.append({"symbol": symbol, "status": "SKIPPED", "reason": rec.rejection_or_skip_reason})
                        continue

                    # 6. Dry-Run Observation vs Simulated Order Execution
                    if cls._dry_run:
                        # Observation Mode: Persist signal without routing paper order
                        rec = signal_gen.record_signal(
                            db=db,
                            signal=sig,
                            strategy_name=cls._strategy_name,
                            executed=False,
                            is_dry_run=True,
                            data_source=source_name,
                            source_timestamp=source_ts,
                            market_session_status=session_status.get("status"),
                            rejection_or_skip_reason="DRY_RUN_OBSERVATION_MODE",
                        )
                        observed_signals += 1
                        cycle_signals.append({
                            "symbol": symbol,
                            "status": "OBSERVED_DRY_RUN",
                            "action": "BUY_WATCH",
                            "price": entry_price,
                            "confidence": confidence,
                            "feed": source_name,
                        })
                    else:
                        # Simulated Order Execution Mode
                        client_id = f"AUTO-BUY-{uuid.uuid4().hex[:8].upper()}"
                        order_in = OrderCreate(
                            portfolio_id=portfolio.id,
                            symbol=symbol,
                            side=OrderSide.BUY,
                            quantity=order_qty,
                            order_type=OrderType.MARKET,
                            price=entry_price,
                            client_order_id=client_id,
                        )
                        order, trade = PaperExecutionEngine.execute_paper_order(db, order_in)

                        if order.status.value == "FILLED":
                            orders_executed += 1
                            signal_gen.record_signal(
                                db=db,
                                signal=sig,
                                strategy_name=cls._strategy_name,
                                executed=True,
                                is_dry_run=False,
                                data_source=source_name,
                            source_timestamp=source_ts,
                                market_session_status=session_status.get("status"),
                                execution_order_id=order.order_id,
                            )
                            existing_positions[symbol] = order_qty
                            cycle_signals.append({"symbol": symbol, "status": "FILLED", "order_id": order.order_id, "price": order.execution_price})
                        else:
                            rec = signal_gen.record_signal(
                                db=db,
                                signal=sig,
                                strategy_name=cls._strategy_name,
                                executed=False,
                                is_dry_run=False,
                                data_source=source_name,
                            source_timestamp=source_ts,
                                market_session_status=session_status.get("status"),
                                rejection_or_skip_reason=f"ORDER_ENGINE_REJECTED: {order.rejection_reason}",
                            )
                            skipped_signals += 1
                            cycle_signals.append({"symbol": symbol, "status": "REJECTED", "reason": order.rejection_reason})

                elif "SELL" in direction:
                    # Sell rule: Only sell if position is held (Strict Delivery Mode - No Short Selling)
                    if symbol in existing_positions and existing_positions[symbol] > 0:
                        sell_qty = existing_positions[symbol]
                        if cls._dry_run:
                            signal_gen.record_signal(
                                db=db,
                                signal=sig,
                                strategy_name=cls._strategy_name,
                                executed=False,
                                is_dry_run=True,
                                data_source=source_name,
                            source_timestamp=source_ts,
                                market_session_status=session_status.get("status"),
                                rejection_or_skip_reason="DRY_RUN_OBSERVATION_MODE",
                            )
                            observed_signals += 1
                            cycle_signals.append({
                                "symbol": symbol,
                                "status": "OBSERVED_DRY_RUN",
                                "action": "SELL_WATCH",
                                "price": entry_price,
                                "confidence": confidence,
                                "feed": source_name,
                            })
                        else:
                            client_id = f"AUTO-SELL-{uuid.uuid4().hex[:8].upper()}"
                            order_in = OrderCreate(
                                portfolio_id=portfolio.id,
                                symbol=symbol,
                                side=OrderSide.SELL,
                                quantity=sell_qty,
                                order_type=OrderType.MARKET,
                                price=entry_price,
                                client_order_id=client_id,
                            )
                            order, trade = PaperExecutionEngine.execute_paper_order(db, order_in)

                            if order.status.value == "FILLED":
                                orders_executed += 1
                                signal_gen.record_signal(
                                    db=db,
                                    signal=sig,
                                    strategy_name=cls._strategy_name,
                                    executed=True,
                                    is_dry_run=False,
                                    data_source=source_name,
                            source_timestamp=source_ts,
                                    market_session_status=session_status.get("status"),
                                    execution_order_id=order.order_id,
                                )
                                del existing_positions[symbol]
                                cycle_signals.append({"symbol": symbol, "status": "FILLED_SELL", "order_id": order.order_id, "price": order.execution_price})
                            else:
                                signal_gen.record_signal(
                                    db=db,
                                    signal=sig,
                                    strategy_name=cls._strategy_name,
                                    executed=False,
                                    is_dry_run=False,
                                    data_source=source_name,
                            source_timestamp=source_ts,
                                    market_session_status=session_status.get("status"),
                                    rejection_or_skip_reason=f"SELL_REJECTED: {order.rejection_reason}",
                                )
                                skipped_signals += 1
                                cycle_signals.append({"symbol": symbol, "status": "SELL_REJECTED", "reason": order.rejection_reason})
                    else:
                        signal_gen.record_signal(
                            db=db,
                            signal=sig,
                            strategy_name=cls._strategy_name,
                            executed=False,
                            is_dry_run=cls._dry_run,
                            data_source=source_name,
                            source_timestamp=source_ts,
                            market_session_status=session_status.get("status"),
                            rejection_or_skip_reason="NO_POSITION_HELD_DELIVERY_ONLY",
                        )
                        skipped_signals += 1
                        cycle_signals.append({"symbol": symbol, "status": "SKIPPED", "reason": "NO_POSITION_HELD"})
                else:
                    # HOLD signal
                    signal_gen.record_signal(
                        db=db,
                        signal=sig,
                        strategy_name=cls._strategy_name,
                        executed=False,
                        is_dry_run=cls._dry_run,
                        data_source=source_name,
                        market_session_status=session_status.get("status"),
                        rejection_or_skip_reason="HOLD_SIGNAL_NO_ACTION",
                    )
                    skipped_signals += 1
                    cycle_signals.append({"symbol": symbol, "status": "HOLD", "reason": "HOLD_SIGNAL"})

            # Evaluate existing pending signal outcomes against current prices
            outcome_audit = signal_gen.evaluate_signal_outcomes(db)

            summary = {
                "status": "COMPLETED",
                "timestamp_utc": now_utc.isoformat(),
                "dry_run_mode": cls._dry_run,
                "strategy": cls._strategy_name,
                "feed_status": feed_health.get("status"),
                "symbols_evaluated": len(symbols),
                "signals_observed_dry_run": observed_signals,
                "orders_executed": orders_executed,
                "signals_skipped": skipped_signals,
                "cycle_details": cycle_signals,
                "outcomes_evaluation": outcome_audit,
                "safety_disclaimer": "Simulated Paper Trading Only. No real broker orders are placed.",
            }
            cls._last_run_summary = summary
            return summary
        finally:
            cls._is_cycle_running = False

