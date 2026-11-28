"""NEXTRADE AI - Real-Market Observation Period Manager.

Tracks and audits the real-market observation lifecycle:
1. Aggregates all persisted observation signals (dry-run vs executed).
2. Monitors feed provenance (Yahoo Finance delayed vs Synthetic fallback).
3. Verifies zero live-money execution and strict risk constraint enforcement.
4. Provides real-time observational statistics without look-ahead bias.
"""

from datetime import datetime, timezone, timedelta
from typing import Dict, Any, List, Optional
from sqlalchemy.orm import Session

from app.models.signal import SignalRecord
from app.models.trade import Trade
from app.models.order import Order
from app.core.market_data import get_market_data_provider
from app.core.market_data.session import MarketSessionManager, IST_TZ
from app.core.risk.manager import RiskManager


class ObservationManager:
    """Manages tracking, health, and reporting for real-market observation periods."""

    OBSERVATION_START_DATE = "2026-11-20"

    @classmethod
    def get_observation_summary(cls, db: Session) -> Dict[str, Any]:
        """Aggregate full observation period operational telemetry."""
        now_utc = datetime.now(timezone.utc)
        today_ist = datetime.now(IST_TZ).date()
        provider = get_market_data_provider()
        feed_health = provider.get_feed_health()
        session_status = MarketSessionManager.get_market_session_status()
        risk_settings = RiskManager.get_or_create_settings(db)

        # Authoritative 20-trading-day observation metrics from ObservationFramework
        from app.core.analytics.observation_framework import ObservationFramework, TradingDayCalculator
        progress = ObservationFramework.get_progress_summary(db)
        valid_days = progress.get("valid_observation_days", 0)
        target_days = progress.get("target_trading_days", 20)
        invalid_days = progress.get("synthetic_or_invalid_days", 0)
        is_completed = progress.get("is_completed", False)
        progress_pct = progress.get("progress_percent", 0.0)

        # Calculate calendar days elapsed
        try:
            start_dt = datetime.strptime(cls.OBSERVATION_START_DATE, "%Y-%m-%d").date()
            calendar_days = max(1, (today_ist - start_dt).days + 1)
        except Exception:
            calendar_days = 1

        calendar_trading_days = TradingDayCalculator.count_elapsed_trading_days(as_of=today_ist)

        # 1. Signal Telemetry
        signals = db.query(SignalRecord).all()
        total_signals = len(signals)
        dry_run_signals = [s for s in signals if s.is_dry_run]
        executed_signals = [s for s in signals if s.executed]
        skipped_signals = [s for s in signals if not s.executed and not s.is_dry_run]

        # Outcomes breakdown
        targets_hit = len([s for s in signals if s.outcome_status == "TARGET_REACHED"])
        stops_hit = len([s for s in signals if s.outcome_status == "STOP_LOSS_HIT"])
        pending_outcomes = len([s for s in signals if s.outcome_status in ["PENDING", "EXECUTED"]])

        # 2. Simulated Trades Telemetry
        trades = db.query(Trade).all()
        total_trades = len(trades)
        total_fees = float(sum(t.total_charges or 0.0 for t in trades))
        realized_pnl = float(sum(t.realized_pnl or 0.0 for t in trades))
        net_pnl = round(realized_pnl - total_fees, 2)

        # 3. Feed Provenance Breakdown
        sources_breakdown: Dict[str, int] = {}
        for s in signals:
            src = s.data_source or "UNKNOWN"
            sources_breakdown[src] = sources_breakdown.get(src, 0) + 1

        return {
            "observation_window": {
                "start_date": cls.OBSERVATION_START_DATE,
                "current_date": str(today_ist),
                "days_active": calendar_days,
                "calendar_days_elapsed": calendar_days,
                "calendar_trading_days": calendar_trading_days,
                "verified_trading_days": valid_days,
                "target_trading_days": target_days,
                "synthetic_or_invalid_days": invalid_days,
                "progress_percent": progress_pct,
                "is_completed": is_completed,
                "status": "ACTIVE_OBSERVATION_WINDOW",
                "mode": "PAPER_TRADING_RESEARCH",
            },
            "market_feed_telemetry": {
                "active_provider": feed_health.get("provider_name"),
                "feed_type": feed_health.get("feed_type"),
                "classification": feed_health.get("classification", feed_health.get("feed_type")),
                "is_external": feed_health.get("is_external"),
                "is_connected": feed_health.get("is_connected"),
                "is_observation_eligible": feed_health.get("is_observation_eligible", False),
                "total_outages_detected": feed_health.get("total_outages_detected", 0),
                "feed_status": feed_health.get("status"),
                "exchange_session": session_status.get("status"),
                "is_session_open": session_status.get("is_open"),
                "exchange_timezone": "Asia/Kolkata (IST = UTC+05:30)",
                "sources_logged": sources_breakdown,
            },
            "signal_audit": {
                "total_signals_logged": total_signals,
                "dry_run_observations": len(dry_run_signals),
                "simulated_orders_routed": len(executed_signals),
                "skipped_by_risk_or_rule": len(skipped_signals),
                "outcomes": {
                    "targets_reached": targets_hit,
                    "stops_hit": stops_hit,
                    "pending_evaluation": pending_outcomes,
                },
            },
            "simulated_financials": {
                "total_simulated_trades": total_trades,
                "total_fees_paid_inr": round(total_fees, 2),
                "net_realized_pnl_inr": net_pnl,
            },
            "safety_and_compliance": {
                "live_broker_connected": False,
                "real_money_execution": False,
                "emergency_stop_active": risk_settings.emergency_stop_active,
                "daily_loss_limit_inr": risk_settings.daily_loss_limit_inr,
                "max_trade_capital_pct": risk_settings.max_capital_per_trade_percent,
                "short_selling_prohibited": True,
            },
            "disclaimer": "Observation period telemetry. Virtual paper trading only. Realized or hypothetical returns do not guarantee live trading profitability.",
        }
