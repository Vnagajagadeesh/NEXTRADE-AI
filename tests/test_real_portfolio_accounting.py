"""NEXTRADE AI - Real Groww Portfolio & Accounting Tests.

Validates:
1. Real Groww portfolio accounting: clear_cash + Demat holdings valuation.
2. Strict prohibition of mock data substitution when unauthenticated.
3. Virtual portfolio reset endpoint strictly rejected (400 Bad Request).
4. Simulated paper orders endpoint strictly rejected (400 Bad Request).
5. Automated trading toggle strictly rejected (400 Bad Request).
"""

from unittest.mock import patch, PropertyMock, MagicMock
import pytest
from fastapi import HTTPException

from app.api.v1.portfolio import get_portfolio, reset_portfolio_disabled
from app.api.v1.orders import submit_paper_order
from app.api.v1.automated_trading import toggle_automated_trading, AutomatedTradingToggleRequest
from app.schemas.order import OrderCreate
from app.core.broker.groww_service import GrowwService, groww_service


def test_real_portfolio_endpoint_unconfigured():
    """When Groww credentials are missing, portfolio must return explicit error, NOT mock balances."""
    with patch.object(GrowwService, "is_configured", new_callable=PropertyMock) as mock_cfg:
        mock_cfg.return_value = False
        res = get_portfolio()
        assert res.is_paper is False
        assert res.is_live is False
        assert res.cash_balance is None
        assert res.funds_status == "CREDENTIALS_MISSING"
        assert res.current_portfolio_value == 0.0
        assert res.error is not None
        assert "Groww credentials not configured" in res.error


def test_real_portfolio_endpoint_authenticated_mapping():
    """When Groww is authenticated, portfolio values must originate strictly from Groww margins and holdings."""
    mock_margins = {
        "clear_cash": 115.00,
        "cnc_balance_available": 115.00,
        "net_margin_used": 0.0,
    }
    mock_holdings_response = {
        "success": True,
        "status": "SUCCESS",
        "data": [
            {
                "trading_symbol": "WIPRO",
                "isin": "INE075A01022",
                "quantity": 2,
                "average_price": 500.00,
                "ltp": 520.00,
                "current_value": 1040.00,
                "pnl": 40.00,
            }
        ],
    }

    mock_client = MagicMock()
    mock_client.get_available_margin_details.return_value = mock_margins

    with patch.object(GrowwService, "is_configured", new_callable=PropertyMock) as mock_cfg, \
         patch.object(GrowwService, "is_authenticated", new_callable=PropertyMock) as mock_auth, \
         patch.object(groww_service, "_client", mock_client), \
         patch.object(groww_service, "get_holdings", return_value=mock_holdings_response):

        mock_cfg.return_value = True
        mock_auth.return_value = True

        res = get_portfolio()

        assert res.is_paper is False
        assert res.is_live is True
        assert res.broker == "GROWW"
        assert res.cash_balance == 115.00
        assert res.invested_capital == 1000.00  # 2 shares @ 500.00
        assert res.current_portfolio_value == 1155.00  # 115 cash + 1040 holdings value
        assert res.total_unrealized_pnl == 40.00
        assert res.positions_count == 1
        assert res.positions[0].symbol == "WIPRO"
        assert res.positions[0].quantity == 2
        assert res.positions[0].current_price == 520.00


def test_portfolio_reset_strictly_rejected():
    """POST /portfolio/reset handler must raise 400 HTTPException."""
    with pytest.raises(HTTPException) as exc_info:
        reset_portfolio_disabled()
    assert exc_info.value.status_code == 400
    assert "Virtual portfolio reset is removed" in exc_info.value.detail


def test_simulated_paper_order_submission_strictly_rejected():
    """POST /orders handler must raise 400 HTTPException."""
    order_in = OrderCreate(
        symbol="TATASTEEL",
        side="BUY",
        order_type="LIMIT",
        quantity=1,
        price=150.0,
    )
    with pytest.raises(HTTPException) as exc_info:
        submit_paper_order(order_in)
    assert exc_info.value.status_code == 400
    assert "Simulated paper trading orders are removed" in exc_info.value.detail


def test_automated_trading_toggle_rejected():
    """POST /automated-trading/toggle handler must raise 400 HTTPException."""
    req = AutomatedTradingToggleRequest(enabled=True)
    with pytest.raises(HTTPException) as exc_info:
        toggle_automated_trading(req)
    assert exc_info.value.status_code == 400
    assert "Automated/unattended live execution is strictly prohibited" in exc_info.value.detail
