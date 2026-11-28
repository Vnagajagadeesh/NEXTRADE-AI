"""NEXTRADE AI - Risk Management Engine.

Enforces pre-trade risk controls, daily loss limits, allocation constraints,
and an emergency stop switch for simulated paper trading.
"""

from typing import Tuple, Optional
from sqlalchemy.orm import Session

from app.models.risk import RiskSetting
from app.models.portfolio import Portfolio
from app.models.order import OrderSide


class RiskManager:
    """Pre-trade risk validator and limits manager."""

    @staticmethod
    def get_or_create_settings(db: Session) -> RiskSetting:
        """Fetch active risk settings or initialize default."""
        risk = db.query(RiskSetting).first()
        if not risk:
            risk = RiskSetting(
                max_capital_per_trade_percent=25.0,
                max_portfolio_drawdown_percent=10.0,
                daily_loss_limit_inr=200.0,
                emergency_stop_active=False,
            )
            db.add(risk)
            db.commit()
            db.refresh(risk)
        return risk

    @classmethod
    def validate_pre_trade_risk(
        cls,
        db: Session,
        portfolio: Portfolio,
        side: OrderSide,
        order_cost_estimate: float,
        symbol: Optional[str] = None,
        quantity: int = 1,
    ) -> Tuple[bool, Optional[str]]:
        """Validate order against risk constraints.

        Returns (is_approved, rejection_reason).
        """
        # 0. Invalid quantity validation
        if quantity <= 0:
            return False, f"INVALID_QUANTITY: Order quantity must be greater than zero, got {quantity}."

        settings = cls.get_or_create_settings(db)

        # 1. Emergency stop check
        if settings.emergency_stop_active:
            return False, "EMERGENCY_STOP_TRIGGERED: Simulated trading is halted by safety switch."

        # 2. Maximum capital allocation per trade check (for BUY orders)
        if side == OrderSide.BUY:
            # Total current capital = cash + approximate position values
            # For simplicity & conservative risk, we compare against total initial capital or cash + holdings
            portfolio_value = portfolio.cash_balance + sum(
                p.quantity * (p.current_price or p.average_price or 0.0) for p in portfolio.positions
            )
            if portfolio_value <= 0:
                portfolio_value = portfolio.initial_capital

            max_allowed_per_trade = (settings.max_capital_per_trade_percent / 100.0) * portfolio_value
            if order_cost_estimate > max_allowed_per_trade:
                return (
                    False,
                    f"RISK_LIMIT_EXCEEDED: Trade estimate (₹{order_cost_estimate:,.2f}) exceeds "
                    f"maximum allowed {settings.max_capital_per_trade_percent}% per trade (₹{max_allowed_per_trade:,.2f}).",
                )

            # 2.1 Position limit check: Maximum active holdings constraint
            max_open_positions = 20
            active_symbols = {p.symbol for p in portfolio.positions if p.quantity > 0}
            if symbol and symbol not in active_symbols and len(active_symbols) >= max_open_positions:
                return (
                    False,
                    f"POSITION_LIMIT_EXCEEDED: Portfolio has reached maximum active holdings limit ({max_open_positions} stocks).",
                )

        # 3. Daily loss limit check
        # Sum today's realized losses from trades
        # In a strict risk engine, if cumulative losses exceed limit, block new BUY orders
        total_realized_loss = sum(
            abs(p.realized_pnl) for p in portfolio.positions if p.realized_pnl < 0
        )
        if total_realized_loss >= settings.daily_loss_limit_inr and side == OrderSide.BUY:
            return (
                False,
                f"DAILY_LOSS_LIMIT_EXCEEDED: Realized losses (₹{total_realized_loss:,.2f}) "
                f"have reached daily threshold (₹{settings.daily_loss_limit_inr:,.2f}).",
            )

        # 4. Maximum portfolio drawdown / exposure limit check
        if side == OrderSide.BUY and portfolio.initial_capital > 0:
            portfolio_value = portfolio.cash_balance + sum(
                p.quantity * (p.current_price or p.average_price or 0.0) for p in portfolio.positions
            )
            drawdown_amount = portfolio.initial_capital - portfolio_value
            if drawdown_amount > 0:
                drawdown_pct = (drawdown_amount / portfolio.initial_capital) * 100.0
                if drawdown_pct >= settings.max_portfolio_drawdown_percent:
                    return (
                        False,
                        f"DRAWDOWN_LIMIT_EXCEEDED: Portfolio drawdown ({drawdown_pct:.1f}%) "
                        f"has reached maximum threshold ({settings.max_portfolio_drawdown_percent:.1f}%).",
                    )

        return True, None
