"""NEXTRADE AI - Dashboard Backend Data Client & Utilities.

Provides a unified interface to query the FastAPI backend via HTTP,
with seamless in-process fallback to direct database and execution engines
if the API server is not running in a separate process.
"""

import requests
from typing import Dict, Any, List, Optional
from app.config import settings
from app.database import SessionLocal
from app.core.risk.manager import RiskManager
from app.core.universe.nifty50 import (
    get_nifty50_symbols,
    get_smallcap_watchlist,
    get_stock_by_symbol,
)
from app.core.market_data import get_market_data_provider
from app.core.indicators.technical import TechnicalIndicators
from app.core.signals.generator import SignalGenerator
from app.core.prediction.baseline_model import BaselineAIModel
from app.schemas.order import OrderCreate
from app.models.order import Order, OrderSide, OrderType, OrderStatus
from app.models.trade import Trade

API_BASE_URL = settings.STREAMLIT_BACKEND_URL


class DashboardClient:
    """Resilient data client for Streamlit dashboard."""

    @staticmethod
    def is_api_alive() -> bool:
        """Check if FastAPI backend is reachable via HTTP."""
        try:
            r = requests.get(f"{API_BASE_URL}/health", timeout=1.0)
            return r.status_code == 200
        except Exception:
            return False

    @classmethod
    def get_portfolio(cls) -> Dict[str, Any]:
        """Fetch portfolio summary with cash, holdings, and PnL directly from Groww."""
        if cls.is_api_alive():
            try:
                r = requests.get(f"{API_BASE_URL}/portfolio", timeout=3.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass

        # Direct Real Groww Portfolio service layer fallback
        from app.api.v1.portfolio import get_portfolio as get_groww_portfolio
        return get_groww_portfolio().model_dump()

    @classmethod
    def execute_order(
        cls,
        symbol: str,
        side: str,
        quantity: int,
        order_type: str = "LIMIT",
        price: Optional[float] = None,
        client_order_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Simulated paper execution is removed. Real trades require execute_groww_order."""
        return {
            "success": False,
            "status": "SIMULATED_ORDERS_DISABLED",
            "message": "Simulated paper trading orders are removed. Use execute_groww_order() for authorized Groww orders.",
        }

    @classmethod
    def reset_portfolio(cls, initial_capital: float = 1000.0) -> Dict[str, Any]:
        """Virtual account reset is removed in Real Trading mode."""
        return {
            "success": False,
            "status": "RESET_DISABLED",
            "message": "Portfolio reset is disabled in Real Trading mode.",
        }

    @classmethod
    def get_trades(cls, limit: int = 50) -> List[Dict[str, Any]]:
        """Fetch actual executed orders and trades from Groww."""
        if cls.is_api_alive():
            try:
                r = requests.get(f"{API_BASE_URL}/trades", params={"limit": limit}, timeout=5.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass

        from app.api.v1.trades import get_trade_history as get_groww_trades
        return [t.model_dump() for t in get_groww_trades(limit=limit)]

    @classmethod
    def get_local_order_intents(cls, limit: int = 50) -> List[Dict[str, Any]]:
        """Fetch local registered order intents, blocked intents, and uncertain submission states."""
        from app.core.broker.persistent_order_store import persistent_order_store
        return persistent_order_store.get_all_intents(limit=limit)

    @classmethod
    def get_risk_status(cls) -> Dict[str, Any]:
        """Fetch current risk constraints and emergency stop status."""
        db = SessionLocal()
        try:
            r = RiskManager.get_or_create_settings(db)
            return {
                "emergency_stop_active": r.emergency_stop_active,
                "max_capital_per_trade_percent": r.max_capital_per_trade_percent,
                "max_portfolio_drawdown_percent": r.max_portfolio_drawdown_percent,
                "daily_loss_limit_inr": r.daily_loss_limit_inr,
            }
        finally:
            db.close()

    @classmethod
    def toggle_emergency_stop(cls, active: bool) -> bool:
        """Toggle emergency safety halt."""
        db = SessionLocal()
        try:
            r = RiskManager.get_or_create_settings(db)
            r.emergency_stop_active = active
            db.commit()
            return r.emergency_stop_active
        finally:
            db.close()

    @classmethod
    def get_universe(cls, category: str = "ALL") -> List[Dict[str, str]]:
        """Return stock universe metadata."""
        if category == "NIFTY50":
            return get_nifty50_symbols()
        elif category == "SMALLCAP":
            return get_smallcap_watchlist()
        return get_nifty50_symbols() + get_smallcap_watchlist()

    @classmethod
    def get_quote(cls, symbol: str) -> Dict[str, Any]:
        """Fetch latest price quote with simulated label."""
        provider = get_market_data_provider()
        return provider.get_market_quote(symbol)

    @classmethod
    def get_history(cls, symbol: str, period: str = "3mo") -> Any:
        """Fetch OHLCV DataFrame."""
        provider = get_market_data_provider()
        return provider.get_historical_data(symbol, period=period, interval="1d")

    @classmethod
    def get_indicators(cls, symbol: str) -> Dict[str, Any]:
        """Calculate technical indicators."""
        df = cls.get_history(symbol, period="3mo")
        return TechnicalIndicators.compute_all_indicators(df, symbol=symbol)

    @classmethod
    def get_signal(cls, symbol: str) -> Any:
        """Generate quantitative trading signal."""
        gen = SignalGenerator()
        return gen.generate_signal(symbol)

    @classmethod
    def get_ai_prediction(cls, symbol: str, horizon_days: int = 5) -> Dict[str, Any]:
        """Generate directional ML prediction."""
        df = cls.get_history(symbol, period="6mo")
        model = BaselineAIModel()
        return model.predict_direction(symbol, df, horizon_days=horizon_days)

    @classmethod
    def get_market_session(cls) -> Dict[str, Any]:
        """Fetch Indian equity market session status."""
        from app.core.market_data.session import MarketSessionManager
        return MarketSessionManager.get_market_session_status()

    @classmethod
    def run_backtest(cls, symbol: str, strategy: str = "RSI_MACD_MOMENTUM", initial_capital: float = 100000.0) -> Any:
        """Execute historical backtesting."""
        from app.core.backtest.engine import HistoricalBacktestEngine
        from app.schemas.backtest import BacktestRequest
        req = BacktestRequest(symbol=symbol, strategy=strategy, initial_capital=initial_capital)
        return HistoricalBacktestEngine.run_backtest(req)

    @classmethod
    def train_ml_model(cls, symbol: str, model_type: str = "random_forest", horizon_days: int = 5) -> Dict[str, Any]:
        """Train reproducible ML directional model."""
        from app.core.prediction.ml_pipeline import MLTrainingPipeline
        df = cls.get_history(symbol, period="1y")
        return MLTrainingPipeline.train_and_evaluate_model(
            symbol=symbol,
            df=df,
            model_type=model_type,
            horizon_days=horizon_days,
        )

    # ── Phase 5 Extended Paper Trading & Monitoring Client Methods ────────────

    @classmethod
    def get_automated_trading_status(cls) -> Dict[str, Any]:
        """Fetch automated paper trading engine status."""
        if cls.is_api_alive():
            try:
                r = requests.get(f"{API_BASE_URL}/automated-trading/status", timeout=2.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.core.execution.automated_trader import AutomatedPaperTrader
        return AutomatedPaperTrader.get_status()

    @classmethod
    def toggle_automated_trading(
        cls,
        enabled: bool,
        dry_run: Optional[bool] = None,
        strategy_name: Optional[str] = None,
        min_confidence: Optional[float] = None,
        max_orders_per_cycle: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Toggle automated paper trading mode and dry run flag."""
        payload = {
            "enabled": enabled,
            "dry_run": dry_run,
            "strategy_name": strategy_name,
            "min_confidence": min_confidence,
            "max_orders_per_cycle": max_orders_per_cycle,
        }
        if cls.is_api_alive():
            try:
                r = requests.post(f"{API_BASE_URL}/automated-trading/toggle", json=payload, timeout=2.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.core.execution.automated_trader import AutomatedPaperTrader
        return AutomatedPaperTrader.set_config(
            enabled=enabled,
            dry_run=dry_run,
            strategy_name=strategy_name,
            min_confidence=min_confidence,
            max_orders_per_cycle=max_orders_per_cycle,
        )

    @classmethod
    def run_automated_cycle(cls, symbols: Optional[List[str]] = None, force_run: bool = True) -> Dict[str, Any]:
        """Trigger an automated paper trading scan cycle."""
        payload = {"symbols": symbols, "force_run": force_run}
        if cls.is_api_alive():
            try:
                r = requests.post(f"{API_BASE_URL}/automated-trading/run-cycle", json=payload, timeout=5.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.core.execution.automated_trader import AutomatedPaperTrader
        db = SessionLocal()
        try:
            return AutomatedPaperTrader.run_automated_cycle(db, symbols=symbols, force_run=force_run)
        finally:
            db.close()

    @classmethod
    def get_signal_history(cls, symbol: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
        """Retrieve historical persisted signals with execution status."""
        params = {"limit": limit}
        if symbol:
            params["symbol"] = symbol
        if cls.is_api_alive():
            try:
                r = requests.get(f"{API_BASE_URL}/signals/history", params=params, timeout=2.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.models.signal import SignalRecord
        db = SessionLocal()
        try:
            q = db.query(SignalRecord).order_by(SignalRecord.generated_at.desc())
            if symbol:
                q = q.filter(SignalRecord.symbol == symbol)
            records = q.limit(limit).all()
            return [
                {
                    "signal_id": r.signal_id,
                    "symbol": r.symbol,
                    "generated_at": r.generated_at.isoformat() if r.generated_at else "",
                    "strategy_name": r.strategy_name,
                    "signal_direction": r.signal_direction,
                    "signal_strength": r.signal_strength,
                    "entry_reference_price": r.entry_reference_price,
                    "suggested_stop_loss": r.suggested_stop_loss,
                    "suggested_take_profit": r.suggested_take_profit,
                    "risk_reward_ratio": r.risk_reward_ratio,
                    "confidence_score": r.confidence_score,
                    "executed": r.executed,
                    "execution_order_id": r.execution_order_id,
                    "rejection_or_skip_reason": r.rejection_or_skip_reason,
                    "outcome_status": r.outcome_status,
                    "outcome_pnl_percent": r.outcome_pnl_percent,
                }
                for r in records
            ]
        finally:
            db.close()

    @classmethod
    def evaluate_signal_outcomes(cls) -> Dict[str, Any]:
        """Evaluate pending signal outcomes against current market prices."""
        if cls.is_api_alive():
            try:
                r = requests.post(f"{API_BASE_URL}/signals/evaluate-outcomes", timeout=3.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.core.signals.generator import SignalGenerator
        db = SessionLocal()
        try:
            return SignalGenerator.evaluate_signal_outcomes(db)
        finally:
            db.close()

    @classmethod
    def get_extended_performance(cls) -> Dict[str, Any]:
        """Calculate comprehensive risk-adjusted metrics (Sharpe, Drawdown, Profit Factor)."""
        if cls.is_api_alive():
            try:
                r = requests.get(f"{API_BASE_URL}/performance/extended", timeout=3.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.core.analytics.performance import PerformanceAnalyticsCalculator
        db = SessionLocal()
        try:
            return PerformanceAnalyticsCalculator.calculate_extended_metrics(db)
        finally:
            db.close()

    @classmethod
    def get_strategy_comparison(cls, symbol: str = "RELIANCE.NS", period: str = "1y") -> Dict[str, Any]:
        """Run 4-way strategy comparison."""
        params = {"symbol": symbol, "period": period}
        if cls.is_api_alive():
            try:
                r = requests.get(f"{API_BASE_URL}/performance/strategy-comparison", params=params, timeout=5.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.core.analytics.strategy_comparator import StrategyComparator
        return StrategyComparator.compare_strategies(symbol=symbol, period=period)

    @classmethod
    def get_daily_report(cls) -> Dict[str, Any]:
        """Generate daily paper trading operational audit report."""
        if cls.is_api_alive():
            try:
                r = requests.get(f"{API_BASE_URL}/performance/daily-report", timeout=3.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.core.analytics.daily_report import DailyReportGenerator
        db = SessionLocal()
        try:
            return DailyReportGenerator.generate_daily_report(db)
        finally:
            db.close()

    @classmethod
    def get_feed_health(cls) -> Dict[str, Any]:
        """Retrieve operational feed diagnostics and data freshness."""
        if cls.is_api_alive():
            try:
                r = requests.get(f"{API_BASE_URL}/market-data/feed-health", timeout=2.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        provider = get_market_data_provider()
        return provider.get_feed_health()

    @classmethod
    def get_observation_status(cls) -> Dict[str, Any]:
        """Retrieve real-market paper-trading observation telemetry."""
        if cls.is_api_alive():
            try:
                r = requests.get(f"{API_BASE_URL}/performance/observation-status", timeout=3.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.core.analytics.observation_manager import ObservationManager
        db = SessionLocal()
        try:
            return ObservationManager.get_observation_summary(db)
        finally:
            db.close()

    @classmethod
    def get_phase7_progress(cls) -> Dict[str, Any]:
        """Retrieve 20-trading-day observation framework progress and expectancy."""
        if cls.is_api_alive():
            try:
                r = requests.get(f"{API_BASE_URL}/observation/progress", timeout=3.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.core.analytics.observation_framework import ObservationFramework
        db = SessionLocal()
        try:
            return ObservationFramework.get_progress_summary(db)
        finally:
            db.close()

    @classmethod
    def get_observation_snapshots(cls, limit: int = 30) -> List[Dict[str, Any]]:
        """Retrieve historical daily observation snapshots."""
        if cls.is_api_alive():
            try:
                r = requests.get(f"{API_BASE_URL}/observation/snapshots?limit={limit}", timeout=3.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.models.observation import DailyObservationSnapshot
        db = SessionLocal()
        try:
            snapshots = (
                db.query(DailyObservationSnapshot)
                .order_by(DailyObservationSnapshot.snapshot_date.desc())
                .limit(limit)
                .all()
            )
            return [
                {
                    "snapshot_date": str(s.snapshot_date),
                    "trading_day_number": s.trading_day_number,
                    "is_valid_trading_day": s.is_valid_trading_day,
                    "session_status": s.session_status,
                    "feed_provider": s.feed_provider,
                    "is_synthetic": s.is_synthetic,
                    "signals_generated_count": s.signals_generated_count,
                    "dry_run_count": s.dry_run_count,
                    "executed_orders_count": s.executed_orders_count,
                    "outcomes_resolved_count": s.outcomes_resolved_count,
                    "targets_hit_count": s.targets_hit_count,
                    "stops_hit_count": s.stops_hit_count,
                    "ambiguous_count": s.ambiguous_count,
                    "daily_gross_pnl": s.daily_gross_pnl,
                    "daily_fees": s.daily_fees,
                    "daily_net_pnl": s.daily_net_pnl,
                    "outage_warning": s.outage_warning,
                }
                for s in snapshots
            ]
        finally:
            db.close()

    @classmethod
    def record_snapshot_today(cls, notes: Optional[str] = None) -> Dict[str, Any]:
        """Capture or refresh today's observation snapshot."""
        if cls.is_api_alive():
            try:
                params = {"notes": notes} if notes else {}
                r = requests.post(f"{API_BASE_URL}/observation/snapshot-today", params=params, timeout=3.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.core.analytics.observation_framework import ObservationFramework
        db = SessionLocal()
        try:
            snap = ObservationFramework.record_daily_snapshot(db, notes=notes)
            return {
                "snapshot_date": str(snap.snapshot_date),
                "trading_day_number": snap.trading_day_number,
                "is_valid_trading_day": snap.is_valid_trading_day,
                "feed_provider": snap.feed_provider,
                "is_synthetic": snap.is_synthetic,
                "signals_generated_count": snap.signals_generated_count,
                "outcomes_resolved_count": snap.outcomes_resolved_count,
            }
        finally:
            db.close()

    @classmethod
    def evaluate_outcomes(cls) -> Dict[str, Any]:
        """Evaluate pending signal outcomes with conservative risk and fee modeling."""
        if cls.is_api_alive():
            try:
                r = requests.post(f"{API_BASE_URL}/observation/evaluate-outcomes", timeout=3.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.core.signals.generator import SignalGenerator
        db = SessionLocal()
        try:
            return SignalGenerator.evaluate_signal_outcomes(db)
        finally:
            db.close()

    @classmethod
    def get_observation_progress(cls) -> Dict[str, Any]:
        """Alias for get_phase7_progress."""
        return cls.get_phase7_progress()

    @classmethod
    def evaluate_signal_outcomes(cls) -> Dict[str, Any]:
        """Alias for evaluate_outcomes."""
        return cls.evaluate_outcomes()

    @classmethod
    def get_signals(cls, limit: int = 50) -> List[Dict[str, Any]]:
        """Retrieve recent signals for display (alias for get_signal_history)."""
        return cls.get_signal_history(limit=limit)

    # -------------------------------------------------------------
    # Groww Broker Integration (Phase 11.1 - READ-ONLY)
    # -------------------------------------------------------------
    @classmethod
    def get_groww_status(cls) -> Dict[str, Any]:
        """Fetch sanitized Groww broker connection status."""
        if cls.is_api_alive():
            try:
                r = requests.get(f"{API_BASE_URL}/broker/groww/status", timeout=2.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.core.broker.groww_service import groww_service
        return groww_service.get_connection_status()

    @classmethod
    def get_groww_margin(cls) -> Dict[str, Any]:
        """Fetch verified available margin from Groww."""
        if cls.is_api_alive():
            try:
                r = requests.get(f"{API_BASE_URL}/broker/groww/margin", timeout=3.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.core.broker.groww_service import groww_service
        return groww_service.get_available_margin()

    @classmethod
    def test_groww_connection(cls) -> Dict[str, Any]:
        """Trigger a safe read-only Groww connection test."""
        if cls.is_api_alive():
            try:
                r = requests.post(f"{API_BASE_URL}/broker/groww/connect", timeout=10.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.core.broker.groww_service import groww_service
        return groww_service.test_connection()

    @classmethod
    def get_groww_profile(cls) -> Dict[str, Any]:
        """Fetch read-only user profile from Groww."""
        if cls.is_api_alive():
            try:
                r = requests.get(f"{API_BASE_URL}/broker/groww/profile", timeout=5.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.core.broker.groww_service import groww_service
        return groww_service.get_user_profile()

    @classmethod
    def get_groww_holdings(cls) -> Dict[str, Any]:
        """Fetch read-only demat holdings from Groww."""
        if cls.is_api_alive():
            try:
                r = requests.get(f"{API_BASE_URL}/broker/groww/holdings", timeout=5.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.core.broker.groww_service import groww_service
        return groww_service.get_holdings()

    @classmethod
    def get_groww_positions(cls, segment: Optional[str] = None) -> Dict[str, Any]:
        """Fetch read-only open positions from Groww."""
        if cls.is_api_alive():
            try:
                params = {"segment": segment} if segment else {}
                r = requests.get(f"{API_BASE_URL}/broker/groww/positions", params=params, timeout=5.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.core.broker.groww_service import groww_service
        return groww_service.get_positions(segment=segment)

    @classmethod
    def get_groww_quote(
        cls,
        symbol: str = "WIPRO",
        exchange: str = "NSE",
        segment: str = "CASH",
    ) -> Dict[str, Any]:
        """Fetch market quote from Groww API (READ-ONLY)."""
        if cls.is_api_alive():
            try:
                params = {"symbol": symbol, "exchange": exchange, "segment": segment}
                r = requests.get(f"{API_BASE_URL}/broker/groww/quote", params=params, timeout=10.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.core.broker.groww_service import groww_service
        return groww_service.get_quote(trading_symbol=symbol, exchange=exchange, segment=segment)

    # -------------------------------------------------------------
    # Groww Order Preview & Pre-Trade Risk Calculator (Phase 12)
    # -------------------------------------------------------------
    @classmethod
    def preview_groww_order(cls, req_data: Dict[str, Any]) -> Dict[str, Any]:
        """Generate pre-trade risk evaluation and statutory fee breakdown."""
        if cls.is_api_alive():
            try:
                r = requests.post(f"{API_BASE_URL}/broker/groww/order/preview", json=req_data, timeout=5.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.core.broker.groww_order_service import groww_order_preview_service
        from app.schemas.groww_order import GrowwOrderPreviewRequest
        req = GrowwOrderPreviewRequest(**req_data)
        return groww_order_preview_service.preview_order(req).model_dump()

    @classmethod
    def get_groww_order_capabilities(cls) -> Dict[str, Any]:
        """Retrieve Groww API order capabilities matrix."""
        if cls.is_api_alive():
            try:
                r = requests.get(f"{API_BASE_URL}/broker/groww/order/capabilities", timeout=5.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.core.broker.groww_order_service import groww_order_preview_service
        return groww_order_preview_service.inspect_sdk_capabilities()

    @classmethod
    def verify_groww_pre_submission(cls, req_data: Dict[str, Any]) -> Dict[str, Any]:
        """Execute pre-submission safety assertion and persistent duplicate check."""
        if cls.is_api_alive():
            try:
                r = requests.post(f"{API_BASE_URL}/broker/groww/order/pre-submission-check", json=req_data, timeout=5.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.core.broker.groww_order_service import groww_order_preview_service
        from app.schemas.groww_order import GrowwOrderPreSubmissionCheckRequest
        req = GrowwOrderPreSubmissionCheckRequest(**req_data)
        return groww_order_preview_service.verify_pre_submission_guard(req).model_dump()

    @classmethod
    def execute_groww_order(cls, req_data: Dict[str, Any]) -> Dict[str, Any]:
        """Execute approved Groww order with explicit confirmation gate and safety locks."""
        if cls.is_api_alive():
            try:
                r = requests.post(f"{API_BASE_URL}/broker/groww/order/execute", json=req_data, timeout=10.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.core.broker.groww_order_service import groww_order_preview_service
        from app.schemas.groww_order import GrowwOrderExecutionRequest
        req = GrowwOrderExecutionRequest(**req_data)
        return groww_order_preview_service.execute_order(req).model_dump()

    @classmethod
    def reconcile_groww_order(cls, order_reference_id: str) -> Dict[str, Any]:
        """Reconcile order reference against Groww broker status."""
        if cls.is_api_alive():
            try:
                r = requests.get(f"{API_BASE_URL}/broker/groww/order/status/{order_reference_id}", timeout=10.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.core.broker.groww_order_service import groww_order_preview_service
        return groww_order_preview_service.reconcile_order(order_reference_id).model_dump()

    @classmethod
    def create_groww_manual_ticket(cls, req_data: Dict[str, Any]) -> Dict[str, Any]:
        """Create assisted manual order ticket and persistent audit entry."""
        if cls.is_api_alive():
            try:
                r = requests.post(f"{API_BASE_URL}/broker/groww/order/manual-ticket", json=req_data, timeout=5.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.core.broker.groww_order_service import groww_order_preview_service
        from app.schemas.groww_order import GrowwManualTicketCreateRequest
        req = GrowwManualTicketCreateRequest(**req_data)
        return groww_order_preview_service.create_manual_ticket(req).model_dump()

    @classmethod
    def reconcile_groww_manual_order(cls, req_data: Dict[str, Any]) -> Dict[str, Any]:
        """Reconcile manually placed order ticket using actual Groww Order ID."""
        if cls.is_api_alive():
            try:
                r = requests.post(f"{API_BASE_URL}/broker/groww/order/manual-reconcile", json=req_data, timeout=10.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.core.broker.groww_order_service import groww_order_preview_service
        from app.schemas.groww_order import GrowwManualReconciliationRequest
        req = GrowwManualReconciliationRequest(**req_data)
        return groww_order_preview_service.reconcile_manual_ticket(req).model_dump()


    # -------------------------------------------------------------
    # Live Market Signal Monitor (Phase 11.5)
    # -------------------------------------------------------------
    @classmethod
    def get_market_signals(cls, symbols: Optional[List[str]] = None) -> Dict[str, Any]:
        """Fetch multi-strategy market signal snapshots and agreement metrics."""
        if cls.is_api_alive():
            try:
                params = [("symbols", s) for s in symbols] if symbols else None
                r = requests.get(f"{API_BASE_URL}/monitor/signals", params=params, timeout=15.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.core.signals.monitor import market_signal_monitor
        resp = market_signal_monitor.evaluate_watchlist(symbols=symbols)
        return resp.model_dump()

    @classmethod
    def get_monitor_history(cls, limit: int = 50) -> List[Dict[str, Any]]:
        """Fetch rolling history of evaluated signals."""
        if cls.is_api_alive():
            try:
                r = requests.get(f"{API_BASE_URL}/monitor/history", params={"limit": limit}, timeout=5.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.core.signals.monitor import market_signal_monitor
        return market_signal_monitor.get_history(limit=limit)

    @classmethod
    def get_monitor_status(cls) -> Dict[str, Any]:
        """Fetch monitor engine health and metrics."""
        if cls.is_api_alive():
            try:
                r = requests.get(f"{API_BASE_URL}/monitor/status", timeout=3.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.core.signals.monitor import market_signal_monitor
        return market_signal_monitor.get_status()

    @classmethod
    def get_market_overview(cls) -> Dict[str, Any]:
        """Fetch NIFTY 50 benchmark performance and market session timing."""
        if cls.is_api_alive():
            try:
                r = requests.get(f"{API_BASE_URL}/monitor/overview", timeout=5.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.core.signals.monitor import market_signal_monitor
        return market_signal_monitor.get_market_overview()

    @classmethod
    def get_advanced_opportunity(
        cls,
        symbol: str,
        period: str = "6mo",
        run_ml_ensemble: bool = True,
    ) -> Dict[str, Any]:
        """Fetch Phase 13 Strategy Ensemble Controller evaluation."""
        if cls.is_api_alive():
            try:
                r = requests.post(
                    f"{API_BASE_URL}/predictions/advanced-opportunity",
                    json={"symbol": symbol, "period": period, "run_ml_ensemble": run_ml_ensemble},
                    timeout=12.0,
                )
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass

        # In-process fallback
        from app.core.strategy.ensemble_controller import StrategyEnsembleController
        provider = get_market_data_provider()
        sym = symbol.strip().upper()
        if not sym.endswith(".NS") and not sym.startswith("^"):
            sym = f"{sym}.NS"
        df = provider.get_historical_data(sym, period=period, interval="1d")
        bench = provider.get_historical_data("^NSEI", period=period, interval="1d")
        return StrategyEnsembleController.evaluate_opportunity(
            symbol=symbol,
            df=df,
            benchmark_df=bench,
            run_ml_ensemble=run_ml_ensemble,
        )

    @classmethod
    def run_walk_forward_evaluation(
        cls,
        symbol: str,
        period: str = "1y",
        train_window: int = 60,
        test_window: int = 20,
    ) -> Dict[str, Any]:
        """Run Phase 13 rolling walk-forward backtest and baseline audit."""
        if cls.is_api_alive():
            try:
                r = requests.post(
                    f"{API_BASE_URL}/backtest/walk-forward",
                    json={
                        "symbol": symbol,
                        "period": period,
                        "train_window": train_window,
                        "test_window": test_window,
                    },
                    timeout=15.0,
                )
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass

        # In-process fallback
        from app.core.backtest.walk_forward_engine import WalkForwardEngine
        provider = get_market_data_provider()
        sym = symbol.strip().upper()
        if not sym.endswith(".NS") and not sym.startswith("^"):
            sym = f"{sym}.NS"
        df = provider.get_historical_data(sym, period=period, interval="1d")
        bench = provider.get_historical_data("^NSEI", period=period, interval="1d")
        return WalkForwardEngine.evaluate_walk_forward(
            symbol=symbol,
            df=df,
            benchmark_df=bench,
            train_window=train_window,
            test_window=test_window,
        )

    # ── Autonomous Research & Decision Intelligence Methods ─────────────────

    @classmethod
    def get_market_intelligence(cls) -> Dict[str, Any]:
        """Fetch live NSE market regime, sector momentum, and breadth."""
        if cls.is_api_alive():
            try:
                r = requests.get(f"{API_BASE_URL}/research/market-intelligence", timeout=10.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.core.research.market_intelligence import market_intelligence_engine
        return market_intelligence_engine.get_market_intelligence()

    @classmethod
    def get_stock_research(cls, symbol: str) -> Dict[str, Any]:
        """Fetch comprehensive stock research report (Fundamentals, Technicals, News)."""
        if cls.is_api_alive():
            try:
                r = requests.get(f"{API_BASE_URL}/research/stock/{symbol}", timeout=10.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.core.research.stock_research import stock_research_engine
        return stock_research_engine.research_stock(symbol)

    @classmethod
    def scan_opportunities(cls, max_candidates: int = 15) -> Dict[str, Any]:
        """Scan eligible NSE universe and return ranked candidates."""
        if cls.is_api_alive():
            try:
                r = requests.get(f"{API_BASE_URL}/research/scan", params={"max_candidates": max_candidates}, timeout=30.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.core.research.decision_engine import decision_engine
        return decision_engine.scan_opportunities(max_candidates=max_candidates)

    @classmethod
    def get_stock_decision(cls, symbol: str, existing_holding_qty: int = 0) -> Dict[str, Any]:
        """Generate BUY / SELL / HOLD / WAIT decision for a stock."""
        if cls.is_api_alive():
            try:
                r = requests.get(
                    f"{API_BASE_URL}/research/decision/{symbol}",
                    params={"existing_holding_qty": existing_holding_qty},
                    timeout=10.0,
                )
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.core.research.decision_engine import decision_engine
        return decision_engine.evaluate_stock(symbol, existing_holding_qty=existing_holding_qty)

    @classmethod
    def calculate_trade_plan(
        cls,
        symbol: str,
        entry_price: float,
        stop_loss: float,
        target_1: float,
        target_2: float,
        available_cash: Optional[float] = None,
        force_quantity: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Calculate position size under ₹500 cap, exact statutory charges, and net returns."""
        payload = {
            "symbol": symbol,
            "entry_price": entry_price,
            "stop_loss": stop_loss,
            "target_1": target_1,
            "target_2": target_2,
            "available_cash": available_cash,
            "force_quantity": force_quantity,
        }
        if cls.is_api_alive():
            try:
                r = requests.post(f"{API_BASE_URL}/research/calculate-plan", json=payload, timeout=5.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.core.research.position_calculator import position_sizing_engine
        return position_sizing_engine.calculate_trade_plan(
            symbol=symbol,
            entry_price=entry_price,
            stop_loss=stop_loss,
            target_1=target_1,
            target_2=target_2,
            available_cash=available_cash,
            force_quantity=force_quantity,
        )

    @classmethod
    def get_recommendation_history(cls, limit: int = 50, symbol: Optional[str] = None) -> List[Dict[str, Any]]:
        """Retrieve auditable history of past recommendations."""
        params = {"limit": limit}
        if symbol:
            params["symbol"] = symbol
        if cls.is_api_alive():
            try:
                r = requests.get(f"{API_BASE_URL}/research/history", params=params, timeout=5.0)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
        from app.core.research.recommendation_store import recommendation_store
        return recommendation_store.get_history(limit=limit, symbol=symbol)




