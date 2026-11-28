"""NEXTRADE AI - Paper Order Execution Engine.

Executes simulated equity transactions with:
- Idempotency checking to prevent duplicate orders.
- Automated Indian statutory cost simulation (STT, GST, SEBI, exchange fees).
- Full position tracking (average price, unrealized/realized P&L).
- Pre-trade risk enforcement and emergency stop validation.
- All records permanently labelled as PAPER.
"""

import uuid
from datetime import datetime, timezone
from typing import Optional, Dict, Any, Tuple
from sqlalchemy.orm import Session

from app.config import settings
from app.models.portfolio import Portfolio, Position
from app.models.order import Order, OrderSide, OrderType, OrderStatus
from app.models.trade import Trade
from app.schemas.order import OrderCreate
from app.core.execution.costs import calculate_indian_trade_charges
from app.core.market_data import get_market_data_provider
from app.core.risk.manager import RiskManager


class PaperExecutionEngine:
    """Core simulated execution engine for Indian equities."""

    @staticmethod
    def get_or_create_primary_portfolio(db: Session) -> Portfolio:
        """Fetch existing portfolio or create initial one with default capital."""
        portfolio = db.query(Portfolio).first()
        if not portfolio:
            portfolio = Portfolio(
                name="Primary Paper Portfolio",
                initial_capital=settings.DEFAULT_INITIAL_CAPITAL,
                cash_balance=settings.DEFAULT_INITIAL_CAPITAL,
                currency=settings.CURRENCY,
                is_paper=True,
            )
            db.add(portfolio)
            db.commit()
            db.refresh(portfolio)
        return portfolio

    @classmethod
    def execute_paper_order(
        cls,
        db: Session,
        order_in: OrderCreate,
    ) -> Tuple[Order, Optional[Trade]]:
        """Validate, price, and execute a simulated paper order."""
        # 1. Resolve Target Portfolio
        if order_in.portfolio_id:
            portfolio = db.query(Portfolio).filter(Portfolio.id == order_in.portfolio_id).first()
            if not portfolio:
                raise ValueError(f"Portfolio with ID {order_in.portfolio_id} not found.")
        else:
            portfolio = cls.get_or_create_primary_portfolio(db)

        # 2. Idempotency Check: Prevent duplicate simulated orders
        if order_in.client_order_id:
            existing_order = (
                db.query(Order)
                .filter(Order.client_order_id == order_in.client_order_id)
                .first()
            )
            if existing_order:
                trade = db.query(Trade).filter(Trade.order_id == existing_order.id).first()
                return existing_order, trade

        symbol = order_in.symbol.strip().upper()
        if not symbol.endswith(".NS") and not symbol.endswith(".BO"):
            symbol = f"{symbol}.NS"

        # 2.5 Validation: Quantity and Limit Price
        if order_in.quantity <= 0:
            order_unique_id = f"PAPER-ORD-{uuid.uuid4().hex[:10].upper()}"
            order = Order(
                order_id=order_unique_id,
                portfolio_id=portfolio.id,
                symbol=symbol,
                side=order_in.side,
                order_type=order_in.order_type,
                quantity=order_in.quantity,
                price=order_in.price or 0.0,
                execution_price=0.0,
                status=OrderStatus.REJECTED,
                rejection_reason=f"INVALID_QUANTITY: Order quantity must be greater than zero, got {order_in.quantity}.",
                client_order_id=order_in.client_order_id,
                is_paper=True,
            )
            db.add(order)
            db.commit()
            db.refresh(order)
            return order, None

        if order_in.order_type == OrderType.LIMIT and (order_in.price is None or order_in.price <= 0):
            order_unique_id = f"PAPER-ORD-{uuid.uuid4().hex[:10].upper()}"
            order = Order(
                order_id=order_unique_id,
                portfolio_id=portfolio.id,
                symbol=symbol,
                side=order_in.side,
                order_type=order_in.order_type,
                quantity=order_in.quantity,
                price=order_in.price or 0.0,
                execution_price=0.0,
                status=OrderStatus.REJECTED,
                rejection_reason="INVALID_PRICE: Limit order requires a positive price.",
                client_order_id=order_in.client_order_id,
                is_paper=True,
            )
            db.add(order)
            db.commit()
            db.refresh(order)
            return order, None

        # 3. Determine Execution Price
        market_provider = get_market_data_provider()
        current_market_price = market_provider.get_latest_price(symbol)
        if current_market_price <= 0:
            order_unique_id = f"PAPER-ORD-{uuid.uuid4().hex[:10].upper()}"
            order = Order(
                order_id=order_unique_id,
                portfolio_id=portfolio.id,
                symbol=symbol,
                side=order_in.side,
                order_type=order_in.order_type,
                quantity=order_in.quantity,
                price=order_in.price or 0.0,
                execution_price=0.0,
                status=OrderStatus.REJECTED,
                rejection_reason=f"INVALID_SYMBOL: Unable to retrieve market price for symbol '{symbol}'.",
                client_order_id=order_in.client_order_id,
                is_paper=True,
            )
            db.add(order)
            db.commit()
            db.refresh(order)
            return order, None

        execution_price = current_market_price
        if order_in.order_type == OrderType.LIMIT and order_in.price:
            # In simulation, if limit buy is below current market, fill at requested limit or market
            execution_price = order_in.price

        # 4. Calculate Indian regulatory and brokerage charges
        charges = calculate_indian_trade_charges(
            side=order_in.side,
            quantity=order_in.quantity,
            price=execution_price,
            flat_brokerage=0.0,
        )
        gross_amount = charges["turnover"]
        total_charges = charges["total_charges"]
        net_amount = charges["net_amount"]

        # Create Order entity
        order_unique_id = f"PAPER-ORD-{uuid.uuid4().hex[:10].upper()}"
        order = Order(
            order_id=order_unique_id,
            portfolio_id=portfolio.id,
            symbol=symbol,
            side=order_in.side,
            order_type=order_in.order_type,
            quantity=order_in.quantity,
            price=execution_price,
            execution_price=execution_price,
            status=OrderStatus.PENDING,
            client_order_id=order_in.client_order_id,
            is_paper=True,
        )

        # 5. Pre-Trade Risk Checks
        approved, rejection_reason = RiskManager.validate_pre_trade_risk(
            db=db,
            portfolio=portfolio,
            side=order_in.side,
            order_cost_estimate=net_amount,
            symbol=symbol,
            quantity=order_in.quantity,
        )
        if not approved:
            order.status = OrderStatus.REJECTED
            order.rejection_reason = rejection_reason
            db.add(order)
            db.commit()
            db.refresh(order)
            return order, None

        # 6. Specific Side Validation & Balance / Position Execution
        if order_in.side == OrderSide.BUY:
            # Check cash balance
            if portfolio.cash_balance < net_amount:
                order.status = OrderStatus.REJECTED
                order.rejection_reason = (
                    f"INSUFFICIENT_FUNDS: Available cash ₹{portfolio.cash_balance:,.2f} "
                    f"is less than required ₹{net_amount:,.2f} (including simulated charges ₹{total_charges:,.2f})."
                )
                db.add(order)
                db.commit()
                db.refresh(order)
                return order, None

            # Deduct cash
            portfolio.cash_balance -= net_amount

            # Update or create Position
            pos = (
                db.query(Position)
                .filter(Position.portfolio_id == portfolio.id, Position.symbol == symbol)
                .first()
            )
            if pos:
                # Calculate new weighted average price
                total_qty = pos.quantity + order_in.quantity
                total_cost = (pos.quantity * pos.average_price) + gross_amount
                pos.average_price = round(total_cost / total_qty, 2)
                pos.quantity = total_qty
                pos.current_price = execution_price
                pos.unrealized_pnl = round(
                    (execution_price - pos.average_price) * pos.quantity, 2
                )
            else:
                pos = Position(
                    portfolio_id=portfolio.id,
                    symbol=symbol,
                    exchange="NSE",
                    quantity=order_in.quantity,
                    average_price=execution_price,
                    current_price=execution_price,
                    unrealized_pnl=0.0,
                    realized_pnl=0.0,
                )
                db.add(pos)

            realized_pnl = 0.0

        elif order_in.side == OrderSide.SELL:
            # Find existing position
            pos = (
                db.query(Position)
                .filter(Position.portfolio_id == portfolio.id, Position.symbol == symbol)
                .first()
            )
            if not pos or pos.quantity < order_in.quantity:
                current_qty = pos.quantity if pos else 0
                order.status = OrderStatus.REJECTED
                order.rejection_reason = (
                    f"INSUFFICIENT_HOLDINGS: Requested to sell {order_in.quantity} shares, "
                    f"but only {current_qty} are available in portfolio."
                )
                db.add(order)
                db.commit()
                db.refresh(order)
                return order, None

            # Calculate Realized PnL: (Sell Price - Average Cost Price) * qty - total fees
            gross_pnl = (execution_price - pos.average_price) * order_in.quantity
            realized_pnl = round(gross_pnl - total_charges, 2)

            # Credit net sale proceeds to cash balance
            portfolio.cash_balance += net_amount

            # Update position
            pos.realized_pnl += realized_pnl
            pos.quantity -= order_in.quantity
            pos.current_price = execution_price

            if pos.quantity == 0:
                pos.unrealized_pnl = 0.0
            else:
                pos.unrealized_pnl = round(
                    (execution_price - pos.average_price) * pos.quantity, 2
                )

        # 7. Complete Order & Create Trade Record
        order.status = OrderStatus.FILLED
        db.add(order)
        db.flush()

        trade_unique_id = f"PAPER-TRD-{uuid.uuid4().hex[:10].upper()}"
        trade = Trade(
            trade_id=trade_unique_id,
            order_id=order.id,
            portfolio_id=portfolio.id,
            symbol=symbol,
            side=order_in.side,
            quantity=order_in.quantity,
            price=execution_price,
            gross_amount=gross_amount,
            brokerage=charges["brokerage"],
            stt=charges["stt"],
            exchange_charges=charges["exchange_charges"],
            gst=charges["gst"],
            stamp_duty=charges["stamp_duty"],
            sebi_charges=charges["sebi_charges"],
            total_charges=total_charges,
            net_amount=net_amount,
            realized_pnl=realized_pnl,
            is_paper=True,
            executed_at=datetime.now(timezone.utc),
        )
        db.add(trade)
        db.commit()
        db.refresh(order)
        db.refresh(trade)

        return order, trade

    @classmethod
    def get_portfolio_summary(cls, db: Session, portfolio_id: Optional[int] = None) -> Dict[str, Any]:
        """Compute live valuation and metrics for the virtual portfolio."""
        if portfolio_id:
            portfolio = db.query(Portfolio).filter(Portfolio.id == portfolio_id).first()
        else:
            portfolio = cls.get_or_create_primary_portfolio(db)

        if not portfolio:
            raise ValueError("Portfolio not found")

        market_provider = get_market_data_provider()

        positions_summary = []
        invested_capital = 0.0
        total_market_value = 0.0
        total_unrealized_pnl = 0.0
        total_realized_pnl = 0.0

        for pos in portfolio.positions:
            if pos.quantity > 0:
                current_p = market_provider.get_latest_price(pos.symbol)
                pos.current_price = current_p
                market_val = pos.quantity * current_p
                unrealized = round((current_p - pos.average_price) * pos.quantity, 2)
                pos.unrealized_pnl = unrealized

                invested_capital += pos.quantity * pos.average_price
                total_market_value += market_val
                total_unrealized_pnl += unrealized

            total_realized_pnl += pos.realized_pnl

            positions_summary.append(
                {
                    "id": pos.id,
                    "symbol": pos.symbol,
                    "exchange": pos.exchange,
                    "quantity": pos.quantity,
                    "average_price": round(pos.average_price, 2),
                    "current_price": round(pos.current_price, 2),
                    "unrealized_pnl": round(pos.unrealized_pnl, 2),
                    "realized_pnl": round(pos.realized_pnl, 2),
                    "market_value": round(pos.quantity * pos.current_price, 2),
                    "created_at": pos.created_at,
                    "updated_at": pos.updated_at,
                }
            )

        # db.commit() removed from read-only summary calculation to prevent transaction conflicts

        current_portfolio_value = round(portfolio.cash_balance + total_market_value, 2)
        total_pnl = round(total_unrealized_pnl + total_realized_pnl, 2)
        total_return_pct = (
            round(((current_portfolio_value - portfolio.initial_capital) / portfolio.initial_capital) * 100, 2)
            if portfolio.initial_capital > 0
            else 0.0
        )

        return {
            "id": portfolio.id,
            "name": portfolio.name,
            "currency": portfolio.currency,
            "initial_capital": round(portfolio.initial_capital, 2),
            "cash_balance": round(portfolio.cash_balance, 2),
            "invested_capital": round(invested_capital, 2),
            "current_portfolio_value": current_portfolio_value,
            "total_unrealized_pnl": round(total_unrealized_pnl, 2),
            "total_realized_pnl": round(total_realized_pnl, 2),
            "total_pnl": total_pnl,
            "total_return_percent": total_return_pct,
            "positions_count": len([p for p in portfolio.positions if p.quantity > 0]),
            "is_paper": True,
            "created_at": portfolio.created_at,
            "updated_at": portfolio.updated_at,
            "positions": positions_summary,
        }
