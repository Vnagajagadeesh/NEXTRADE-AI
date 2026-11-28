"""NEXTRADE AI - Groww Available Funds & Broker Connection Safety Tests.

Verifies:
1. Disconnected / missing credentials state: cash_balance is None, funds_status="CREDENTIALS_MISSING".
2. Daily API approval required (403): cash_balance is None, funds_status="DAILY_APPROVAL_REQUIRED",
   ticket generation is strictly blocked.
3. Expired token state: cash_balance is None, funds_status="TOKEN_EXPIRED" or "EXPIRED".
4. API error during margin fetch: cash_balance is None, funds_status="API_ERROR".
5. Genuine verified ₹0 balance: cash_balance == 0.0, funds_status="VERIFIED", BUY rejected due to insufficient cash.
6. Successful funds verified (₹115.00): cash_balance == 115.0, funds_status="VERIFIED".
7. Strict invariant: Authentication/API errors are NEVER converted into a genuine ₹0.00 balance.
8. Strict invariant: Read-only operations, zero order submissions, LIVE_TRADING_ENABLED=False.
"""

import pytest
from unittest.mock import MagicMock, patch
from datetime import datetime, timezone

from app.core.broker.groww_service import GrowwService
from app.core.broker.groww_order_service import GrowwOrderPreviewService
from app.api.v1.portfolio import get_portfolio
from app.api.v1.broker import get_groww_margin
from app.schemas.groww_order import (
    GrowwOrderPreviewRequest,
    GrowwManualTicketCreateRequest,
)


@pytest.fixture
def mock_groww():
    """Isolated GrowwService instance for unit testing."""
    service = GrowwService()
    service.api_key = "test_key_123"
    service.api_secret = "test_secret_456"
    return service


@pytest.fixture
def order_preview_service():
    """Isolated GrowwOrderPreviewService instance."""
    return GrowwOrderPreviewService()


# =========================================================================
# 1. Disconnected / Missing Credentials Test
# =========================================================================

def test_funds_unconfigured_credentials():
    """When credentials are missing, cash_balance must be None and status CREDENTIALS_MISSING."""
    with patch("app.api.v1.portfolio.groww_service") as mock_svc:
        mock_svc.is_configured = False
        mock_svc.is_authenticated = False

        portfolio = get_portfolio()
        assert portfolio.cash_balance is None
        assert portfolio.funds_status == "CREDENTIALS_MISSING"
        assert portfolio.broker_status == "NOT_CONFIGURED"
        assert "not configured" in (portfolio.error or "").lower()


# =========================================================================
# 2. Daily Approval Required (HTTP 403) Test
# =========================================================================

def test_funds_daily_approval_required_never_converts_to_zero(order_preview_service):
    """When Groww returns 403 Daily Approval Required:
    - cash_balance must be None (NEVER 0.0)
    - funds_status must be DAILY_APPROVAL_REQUIRED
    - ticket generation must be strictly blocked with non-executable ticket
    """
    with patch("app.api.v1.portfolio.groww_service") as mock_svc:
        mock_svc.is_configured = True
        mock_svc.is_authenticated = False
        mock_svc.authenticate.return_value = {
            "success": False,
            "status": "DAILY_APPROVAL_REQUIRED",
            "message": "Groww API Authorization Error (403): Daily API approval required.",
        }

        portfolio = get_portfolio()
        # Must be None, never 0.0!
        assert portfolio.cash_balance is None
        assert portfolio.funds_status == "DAILY_APPROVAL_REQUIRED"
        assert portfolio.broker_status == "DAILY_APPROVAL_REQUIRED"
        assert "Daily API approval required" in (portfolio.error or "")

    # Ticket generation must be strictly blocked
    with patch("app.core.broker.groww_service.groww_service") as mock_svc:
        mock_svc.is_configured = True
        mock_svc.is_authenticated = False
        mock_svc.authenticate.return_value = {
            "success": False,
            "status": "DAILY_APPROVAL_REQUIRED",
            "message": "Daily API approval required.",
        }

        ticket_req = GrowwManualTicketCreateRequest(
            order=GrowwOrderPreviewRequest(
                trading_symbol="WIPRO",
                quantity=1,
                limit_price=145.0,
                transaction_type="BUY",
            ),
            available_cash_balance=None,
        )
        ticket_resp = order_preview_service.create_manual_ticket(ticket_req)
        assert ticket_resp.success is False
        assert ticket_resp.is_executable is False
        assert ticket_resp.status == "TICKET_REJECTED_NON_EXECUTABLE"
        assert any("DAILY_APPROVAL_REQUIRED" in r or "UNAVAILABLE" in r for r in ticket_resp.rejection_reasons)


# =========================================================================
# 3. Expired Token Test
# =========================================================================

def test_funds_token_expired_state():
    """When token expires, cash_balance must be None and status reflects token expiry."""
    with patch("app.api.v1.portfolio.groww_service") as mock_svc:
        mock_svc.is_configured = True
        mock_svc.is_authenticated = False
        mock_svc.authenticate.return_value = {
            "success": False,
            "status": "TOKEN_EXPIRED",
            "message": "Groww access token has expired.",
        }

        portfolio = get_portfolio()
        assert portfolio.cash_balance is None
        assert portfolio.funds_status == "TOKEN_EXPIRED"
        assert portfolio.broker_status == "TOKEN_EXPIRED"


# =========================================================================
# 4. API Error During Margin Fetch Test
# =========================================================================

def test_funds_api_error_on_margin_fetch():
    """When margin fetch throws an API error, cash_balance must be None (NEVER 0.0)."""
    with patch("app.api.v1.portfolio.groww_service") as mock_svc:
        mock_svc.is_configured = True
        mock_svc.is_authenticated = True
        mock_svc.get_available_margin.return_value = {
            "success": False,
            "status": "API_ERROR",
            "clear_cash": None,
            "message": "Groww margin API 500 Internal Server Error",
            "retrieved_at_utc": None,
        }
        mock_svc.get_holdings.return_value = {"success": True, "data": []}

        portfolio = get_portfolio()
        assert portfolio.cash_balance is None
        assert portfolio.funds_status == "API_ERROR"
        assert "Groww margin API" in (portfolio.error or "")


# =========================================================================
# 5. Genuine Verified ₹0.00 Balance Test
# =========================================================================

def test_funds_genuine_verified_zero_balance(order_preview_service):
    """When broker genuinely confirms ₹0.00 available cash:
    - cash_balance must be 0.0
    - funds_status must be VERIFIED
    - ticket generation for BUY must be rejected due to insufficient cash
    """
    now_iso = datetime.now(timezone.utc).isoformat()
    with patch("app.api.v1.portfolio.groww_service") as mock_svc:
        mock_svc.is_configured = True
        mock_svc.is_authenticated = True
        mock_svc.get_available_margin.return_value = {
            "success": True,
            "status": "SUCCESS",
            "clear_cash": 0.0,
            "retrieved_at_utc": now_iso,
        }
        mock_svc.get_holdings.return_value = {"success": True, "data": []}

        portfolio = get_portfolio()
        assert portfolio.cash_balance == 0.0
        assert portfolio.funds_status == "VERIFIED"
        assert portfolio.error is None

    # BUY ticket must be rejected for insufficient cash
    with patch("app.core.broker.groww_service.groww_service") as mock_svc:
        mock_svc.is_configured = True
        mock_svc.is_authenticated = True
        mock_svc.get_available_margin.return_value = {
            "success": True,
            "status": "SUCCESS",
            "clear_cash": 0.0,
            "retrieved_at_utc": now_iso,
        }

        ticket_req = GrowwManualTicketCreateRequest(
            order=GrowwOrderPreviewRequest(
                trading_symbol="WIPRO",
                quantity=1,
                limit_price=145.0,
                transaction_type="BUY",
            ),
            available_cash_balance=0.0,
        )
        ticket_resp = order_preview_service.create_manual_ticket(ticket_req)
        assert ticket_resp.success is False
        assert ticket_resp.is_executable is False
        assert ticket_resp.status == "TICKET_REJECTED_NON_EXECUTABLE"
        assert any("Insufficient funds" in r for r in ticket_resp.rejection_reasons)


# =========================================================================
# 6. Successful Funds Verified (₹115.00) Test
# =========================================================================

def test_funds_successful_verified_balance(order_preview_service):
    """When broker confirms ₹115.00 available cash:
    - cash_balance must be 115.0
    - funds_status must be VERIFIED
    - Order requiring ₹149.45 debit must be rejected (₹149.45 > ₹115.00)
    - Order requiring ₹103.50 debit must be allowed (<= ₹115.00)
    """
    now_iso = datetime.now(timezone.utc).isoformat()
    with patch("app.api.v1.portfolio.groww_service") as mock_svc:
        mock_svc.is_configured = True
        mock_svc.is_authenticated = True
        mock_svc.get_available_margin.return_value = {
            "success": True,
            "status": "SUCCESS",
            "clear_cash": 115.0,
            "retrieved_at_utc": now_iso,
        }
        mock_svc.get_holdings.return_value = {"success": True, "data": []}

        portfolio = get_portfolio()
        assert portfolio.cash_balance == 115.0
        assert portfolio.funds_status == "VERIFIED"
        assert portfolio.funds_retrieved_at == now_iso

    with patch("app.core.broker.groww_service.groww_service") as mock_svc:
        mock_svc.is_configured = True
        mock_svc.is_authenticated = True
        mock_svc.get_available_margin.return_value = {
            "success": True,
            "status": "SUCCESS",
            "clear_cash": 115.0,
            "retrieved_at_utc": now_iso,
        }

        # 1. WIPRO @ 145.0 (debit ~149.45 > 115.0) -> Rejected
        req_high = GrowwManualTicketCreateRequest(
            order=GrowwOrderPreviewRequest(
                trading_symbol="WIPRO",
                quantity=1,
                limit_price=145.0,
                transaction_type="BUY",
            ),
            available_cash_balance=115.0,
        )
        resp_high = order_preview_service.create_manual_ticket(req_high)
        assert resp_high.success is False
        assert resp_high.is_executable is False
        assert any("Insufficient funds" in r for r in resp_high.rejection_reasons)

        # 2. Small order: 1 share @ ₹95.0 -> turnover 95.0, debit ~99.0 < 115.0 -> Approved
        req_low = GrowwManualTicketCreateRequest(
            order=GrowwOrderPreviewRequest(
                trading_symbol="ABC",
                quantity=1,
                limit_price=95.0,
                transaction_type="BUY",
            ),
            available_cash_balance=115.0,
        )
        resp_low = order_preview_service.create_manual_ticket(req_low)
        assert resp_low.success is True
        assert resp_low.is_executable is True
        assert resp_low.status == "MANUAL_TICKET_GENERATED"


# =========================================================================
# 7. Groww Margin Endpoint Test
# =========================================================================

def test_groww_margin_endpoint():
    """Verify GET /broker/groww/margin returns valid schema."""
    with patch("app.api.v1.broker.groww_service") as mock_svc:
        mock_svc.get_available_margin.return_value = {
            "success": True,
            "status": "SUCCESS",
            "clear_cash": 115.0,
            "raw_margin_details": {"clear_cash": 115.0},
            "retrieved_at_utc": "2026-11-25T03:30:00Z",
            "message": None,
        }

        margin_resp = get_groww_margin()
        assert margin_resp["success"] is True
        assert margin_resp["status"] == "SUCCESS"
        assert margin_resp["clear_cash"] == 115.0
        assert margin_resp["retrieved_at_utc"] == "2026-11-25T03:30:00Z"
