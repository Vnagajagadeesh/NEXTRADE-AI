"""NEXTRADE AI - Risk Management Unit Tests (direct service calls, zero network)."""

import pytest

from app.core.execution.paper_engine import PaperExecutionEngine
from app.core.risk.manager import RiskManager
from app.models.order import OrderSide, OrderStatus
from app.schemas.order import OrderCreate


def test_risk_settings_created_with_defaults(db):
    settings = RiskManager.get_or_create_settings(db)
    assert settings.emergency_stop_active is False
    assert 0 < settings.max_capital_per_trade_percent <= 100
    assert settings.daily_loss_limit_inr > 0


def test_risk_settings_idempotent(db):
    s1 = RiskManager.get_or_create_settings(db)
    s2 = RiskManager.get_or_create_settings(db)
    assert s1.id == s2.id


def test_risk_validate_buy_within_limits(db):
    portfolio = PaperExecutionEngine.get_or_create_primary_portfolio(db)
    portfolio.cash_balance = 50_000.0
    db.commit()

    # Small trade well within 25% limit
    approved, reason = RiskManager.validate_pre_trade_risk(
        db, portfolio, OrderSide.BUY, order_cost_estimate=100.0
    )
    assert approved is True
    assert reason is None


def test_risk_validate_buy_exceeds_per_trade_limit(db):
    portfolio = PaperExecutionEngine.get_or_create_primary_portfolio(db)
    portfolio.cash_balance = 1000.0
    db.commit()

    # Trade costs 400 = 40% of 1000 → exceeds 25% limit
    approved, reason = RiskManager.validate_pre_trade_risk(
        db, portfolio, OrderSide.BUY, order_cost_estimate=400.0
    )
    assert approved is False
    assert "RISK_LIMIT_EXCEEDED" in reason


def test_emergency_stop_blocks_all_orders(db, mock_market_provider):
    """When emergency stop is active, paper orders are REJECTED immediately."""
    portfolio = PaperExecutionEngine.get_or_create_primary_portfolio(db)
    portfolio.cash_balance = 50_000.0
    db.commit()

    risk = RiskManager.get_or_create_settings(db)
    risk.emergency_stop_active = True
    db.commit()

    order_in = OrderCreate(symbol="ITC.NS", side=OrderSide.BUY, quantity=1,
                           client_order_id="ESTOP-TEST-001")
    order, trade = PaperExecutionEngine.execute_paper_order(db, order_in)

    assert order.status == OrderStatus.REJECTED
    assert "EMERGENCY_STOP" in order.rejection_reason
    assert trade is None

    # Deactivate
    risk.emergency_stop_active = False
    db.commit()


def test_emergency_stop_deactivation_allows_orders(db, mock_market_provider):
    portfolio = PaperExecutionEngine.get_or_create_primary_portfolio(db)
    portfolio.cash_balance = 50_000.0
    db.commit()

    risk = RiskManager.get_or_create_settings(db)
    risk.emergency_stop_active = False
    db.commit()

    order_in = OrderCreate(symbol="ITC.NS", side=OrderSide.BUY, quantity=1,
                           client_order_id="ESTOP-RESUME-001")
    order, trade = PaperExecutionEngine.execute_paper_order(db, order_in)
    assert order.status == OrderStatus.FILLED
