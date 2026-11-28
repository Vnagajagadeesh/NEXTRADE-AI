"""NEXTRADE AI - Daily Paper Trading Monitoring & Reporting Engine.

Generates consolidated daily executive reports for paper trading:
1. Market session status and data-source health.
2. Signals generated, executed, and rejected today.
3. Open simulated positions and positions closed today.
4. Daily gross turnover, fees paid, and net realized P&L.
5. Risk status, daily loss limit utilization, and breaker triggers.
6. Data hygiene audit and anomaly warnings.
"""

from datetime import datetime, timezone, date
from typing import Dict, Any, List, Optional
from sqlalchemy.orm import Session

from app.core.market_data.session import MarketSessionManager
from app.core.market_data import get_market_data_provider
from app.core.risk.manager import RiskManager
from app.models.portfolio import Portfolio, Position
from app.models.trade import Trade
from app.models.order import Order
from app.models.signal import SignalRecord
from app.core.execution.paper_engine import PaperExecutionEngine


class DailyReportGenerator:
    """Consolidates end-of-day operational reports for paper trading."""

    @classmethod
    def generate_daily_report(
        cls,
        db: Session,
        report_date: Optional[date] = None,
    ) -> Dict[str, Any]:
        """Generate comprehensive daily monitoring audit report."""
        now_utc = datetime.now(timezone.utc)
        target_date = report_date or now_utc.date()

        portfolio = PaperExecutionEngine.get_or_create_primary_portfolio(db)

        # 1. Market Session & Feed Provenance Status
        session_status = MarketSessionManager.get_market_session_status()
        provider = get_market_data_provider()
        provider_name = provider.__class__.__name__
        feed_provenance = (
            "Yahoo Finance (15-min Delayed Research Data)"
            if "YFinance" in provider_name
            else "NEXTRADE Synthetic Market Engine (Deterministic Geometric Brownian Motion)"
        )

        # 2. Daily Trades & Orders
        all_trades = db.query(Trade).filter(Trade.portfolio_id == portfolio.id).all()
        # Filter trades executed on target_date
        today_trades = [
            t for t in all_trades
            if t.executed_at and t.executed_at.date() == target_date
        ]

        today_orders = (
            db.query(Order)
            .filter(Order.portfolio_id == portfolio.id)
            .all()
        )
        today_orders = [o for o in today_orders if o.created_at and o.created_at.date() == target_date]

        # Financials for today
        daily_turnover = float(sum(t.price * t.quantity for t in today_trades))
        daily_fees = float(sum(t.total_charges or 0.0 for t in today_trades))
        daily_gross_pnl = float(sum(t.realized_pnl or 0.0 for t in today_trades))
        daily_net_pnl = round(daily_gross_pnl - daily_fees, 2)

        # 3. Signals Generated Today
        all_signals = db.query(SignalRecord).all()
        today_signals = [s for s in all_signals if s.generated_at and s.generated_at.date() == target_date]
        signals_executed = [s for s in today_signals if s.executed]
        signals_skipped = [s for s in today_signals if not s.executed]

        # 4. Open Positions vs Closed Positions
        positions = db.query(Position).filter(Position.portfolio_id == portfolio.id).all()
        open_positions = [
            {
                "symbol": p.symbol,
                "quantity": p.quantity,
                "average_price": p.average_price,
                "current_price": p.current_price,
                "unrealized_pnl": p.unrealized_pnl,
            }
            for p in positions if p.quantity > 0
        ]
        total_unrealized_pnl = round(float(sum(p["unrealized_pnl"] or 0.0 for p in open_positions)), 2)

        # 5. Risk Limits & Breach Events
        risk_settings = RiskManager.get_or_create_settings(db)
        daily_loss_utilization_pct = 0.0
        if daily_net_pnl < 0 and risk_settings.daily_loss_limit_inr > 0:
            daily_loss_utilization_pct = min(100.0, round((abs(daily_net_pnl) / risk_settings.daily_loss_limit_inr) * 100.0, 1))

        risk_status = {
            "emergency_stop_active": risk_settings.emergency_stop_active,
            "daily_loss_limit_inr": risk_settings.daily_loss_limit_inr,
            "current_daily_net_loss": round(abs(min(0.0, daily_net_pnl)), 2),
            "daily_loss_limit_utilization_pct": daily_loss_utilization_pct,
            "max_capital_per_trade_percent": risk_settings.max_capital_per_trade_percent,
            "max_portfolio_drawdown_percent": risk_settings.max_portfolio_drawdown_percent,
            "is_daily_loss_breached": abs(min(0.0, daily_net_pnl)) >= risk_settings.daily_loss_limit_inr,
        }

        # 6. Data Hygiene Warnings
        data_quality_warnings = []
        if not session_status.get("is_open"):
            data_quality_warnings.append(
                f"Market is currently {session_status.get('status')} ({session_status.get('reason')}). Orders filled during off-hours use last closing price."
            )
        if "Synthetic" in feed_provenance:
            data_quality_warnings.append(
                "Market data feed is operating in SYNTHETIC SIMULATION mode. Live tick fills are purely experimental."
            )

        return {
            "report_date": str(target_date),
            "generated_at_utc": now_utc.isoformat(),
            "market_session": {
                "exchange": session_status.get("exchange", "NSE"),
                "status": session_status.get("status"),
                "is_open": session_status.get("is_open"),
                "current_time_ist": session_status.get("current_time_ist"),
                "feed_provenance": feed_provenance,
            },
            "daily_trading_activity": {
                "orders_submitted": len(today_orders),
                "trades_executed": len(today_trades),
                "daily_turnover_inr": round(daily_turnover, 2),
                "daily_charges_paid_inr": round(daily_fees, 2),
                "daily_gross_realized_pnl": round(daily_gross_pnl, 2),
                "daily_net_realized_pnl": daily_net_pnl,
            },
            "signals_activity": {
                "total_generated": len(today_signals),
                "executed": len(signals_executed),
                "skipped": len(signals_skipped),
                "skip_reasons_summary": [s.rejection_or_skip_reason for s in signals_skipped if s.rejection_or_skip_reason],
            },
            "portfolio_snapshot": {
                "cash_balance": round(portfolio.cash_balance, 2),
                "open_positions_count": len(open_positions),
                "open_positions": open_positions,
                "total_unrealized_pnl": total_unrealized_pnl,
            },
            "risk_and_compliance": risk_status,
            "data_quality_warnings": data_quality_warnings,
            "safety_declaration": "Strict Paper Trading Mode. Zero connection to live brokerage accounts. All financial values simulated.",
        }
