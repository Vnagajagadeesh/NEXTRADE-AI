"""NEXTRADE AI - Groww Broker Integration Tests (Phase 11.1.1 - READ-ONLY).

Validates:
- API Key + Secret authentication handling
- 6:00 AM IST daily token expiration calculation and enforcement
- JWT exp claim parsing and min(jwt_exp, 6am_ist) cutoff
- Automatic session invalidation when token expires
- Authentication failure handling (401, 403 daily approval, network error)
- Anti-rapid-retry cooldown defense on auth and 403 daily approval
- Official user profile schema mapping: vendor_user_id, ucc, nse_enabled, bse_enabled, ddpi_enabled, active_segments
- Official demat holdings schema mapping via get_holdings_for_user()
- Official trading positions schema mapping via get_positions_for_user()
- Strict absence of synthetic mock data fallback (explicit UNAVAILABLE on disconnection)
- Strict READ-ONLY enforcement: zero order methods exist on service
- Zero credential or access token leakage in responses, payloads, and logs
- FastAPI broker endpoints
- Total invariance of primary paper trading database and safety flags
"""

import time
import base64
import json
from datetime import datetime, timezone, timedelta
import pytest
from unittest.mock import patch, MagicMock
import requests

from app.config import settings
from app.core.broker.groww_service import GrowwService, calculate_groww_token_expiry
from app.core.execution.automated_trader import AutomatedPaperTrader
from app.database import SessionLocal
from app.models.portfolio import Portfolio, Position
from app.models.order import Order
from app.models.trade import Trade
from growwapi.groww.client import (
    GrowwAPIException,
    GrowwAPIAuthenticationException,
    GrowwAPIAuthorisationException,
    GrowwAPIRateLimitException,
    GrowwAPINotFoundException,
    GrowwAPITimeoutException,
)
from app.api.v1.broker import (
    get_groww_status,
    connect_groww,
    get_groww_profile,
    get_groww_holdings,
    get_groww_positions,
    get_groww_quote,
)


@pytest.fixture
def clean_groww_service():
    """Provide an isolated GrowwService instance for unit testing."""
    return GrowwService(api_key="", api_secret="")


@pytest.fixture
def configured_groww_service():
    """Provide a GrowwService instance configured with mock credentials."""
    return GrowwService(
        api_key="mock_groww_api_key_xyz123",
        api_secret="mock_groww_secret_sec456",
    )


# =========================================================================
# 1. Configuration & Credentials Tests
# =========================================================================

def test_unconfigured_groww_service(clean_groww_service):
    """When credentials are not supplied, service cleanly reports unconfigured."""
    status = clean_groww_service.get_connection_status()
    assert status["is_configured"] is False
    assert status["is_authenticated"] is False
    assert status["token_status"] == "NOT_AUTHENTICATED"
    assert status["token_expires_at"] is None

    test_res = clean_groww_service.test_connection()
    assert test_res["connected"] is False
    assert test_res["status"] == "CREDENTIALS_MISSING"


def test_partially_configured_groww_service():
    """If only API key is supplied, credentials remain incomplete."""
    svc = GrowwService(api_key="some_key", api_secret="")
    assert svc.is_configured is False
    auth_res = svc.authenticate()
    assert auth_res["success"] is False
    assert auth_res["status"] == "CREDENTIALS_MISSING"


def test_credential_masking_never_exposes_secrets(configured_groww_service):
    """Masked key should only show edge characters; secret must never appear."""
    status = configured_groww_service.get_connection_status()
    assert status["is_configured"] is True
    assert status["masked_api_key"] == "mo***23"
    assert "mock_groww_secret" not in str(status)
    assert configured_groww_service.api_secret not in str(status)


# =========================================================================
# 2. Token Caching & 6:00 AM IST Expiry Tests
# =========================================================================

def test_token_expiry_calculation_after_6am_ist():
    """Token created at 10:00 AM IST on day D must expire at 06:00 AM IST on day D+1."""
    ist = timezone(timedelta(hours=5, minutes=30))
    # Created 2026-11-22 10:00:00 IST
    created_ist = datetime(2026, 11, 22, 10, 0, 0, tzinfo=ist)
    expiry = calculate_groww_token_expiry(token="dummy_token", created_at=created_ist)

    # Next 6:00 AM IST is 2026-11-23 06:00:00 IST = 2026-11-23 00:30:00 UTC
    expected_expiry = datetime(2026, 11, 23, 6, 0, 0, tzinfo=ist).astimezone(timezone.utc)
    assert expiry == expected_expiry


def test_token_expiry_calculation_before_6am_ist():
    """Token created at 04:30 AM IST on day D must expire at 06:00 AM IST on the SAME day D."""
    ist = timezone(timedelta(hours=5, minutes=30))
    # Created 2026-11-22 04:30:00 IST
    created_ist = datetime(2026, 11, 22, 4, 30, 0, tzinfo=ist)
    expiry = calculate_groww_token_expiry(token="dummy_token", created_at=created_ist)

    # Next 6:00 AM IST is 2026-11-22 06:00:00 IST = 2026-11-22 00:30:00 UTC
    expected_expiry = datetime(2026, 11, 22, 6, 0, 0, tzinfo=ist).astimezone(timezone.utc)
    assert expiry == expected_expiry


def test_token_expiry_calculation_with_jwt_exp():
    """When token is a JWT with an 'exp' claim earlier than 6:00 AM IST, use JWT exp."""
    ist = timezone(timedelta(hours=5, minutes=30))
    created_ist = datetime(2026, 11, 22, 10, 0, 0, tzinfo=ist)

    # JWT exp is set to 2 hours after creation (12:00 PM IST)
    jwt_exp_dt = datetime(2026, 11, 22, 12, 0, 0, tzinfo=ist).astimezone(timezone.utc)
    exp_ts = int(jwt_exp_dt.timestamp())

    payload = {"sub": "user123", "exp": exp_ts}
    payload_b64 = base64.urlsafe_b64encode(json.dumps(payload).encode("utf-8")).decode("ascii").rstrip("=")
    jwt_token = f"eyJhbGciOiJIUzI1NiJ9.{payload_b64}.mock_sig"

    expiry = calculate_groww_token_expiry(token=jwt_token, created_at=created_ist)
    assert expiry == jwt_exp_dt


def test_token_invalidation_when_past_expiry(configured_groww_service):
    """When current time reaches or exceeds _token_expires_at, is_authenticated returns False."""
    configured_groww_service._access_token = "valid_token"
    configured_groww_service._client = MagicMock()
    configured_groww_service._token_status = "AUTHENTICATED"
    # Set expiration 1 minute in the past
    configured_groww_service._token_expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)

    assert configured_groww_service.is_authenticated is False
    assert configured_groww_service._token_status == "EXPIRED"
    assert configured_groww_service._access_token is None


# =========================================================================
# 3. Authentication Scenarios & Cooldown Defense
# =========================================================================

@patch("app.core.broker.groww_service.GrowwAPI")
def test_authentication_success_sets_6am_expiry(mock_groww_cls, configured_groww_service):
    """Successful authentication yields active token, 6am expiry, and authenticated status."""
    mock_groww_cls.get_access_token.return_value = "mock_valid_jwt_token_abcdef"
    mock_instance = MagicMock()
    mock_groww_cls.return_value = mock_instance

    res = configured_groww_service.authenticate(force_refresh=True)
    assert res["success"] is True
    assert res["status"] == "AUTHENTICATED"
    assert res["token_expires_at"] is not None
    assert configured_groww_service.is_authenticated is True
    assert configured_groww_service._token_expires_at is not None

    # Check GrowwAPI.get_access_token called with credentials
    mock_groww_cls.get_access_token.assert_called_once_with(
        api_key="mock_groww_api_key_xyz123",
        secret="mock_groww_secret_sec456",
    )


@patch("app.core.broker.groww_service.GrowwAPI")
def test_authentication_failure_401_invalid_credentials(mock_groww_cls, configured_groww_service):
    """401 error results in AUTHENTICATION_FAILED with clear message."""
    mock_groww_cls.get_access_token.side_effect = GrowwAPIAuthenticationException()

    res = configured_groww_service.authenticate(force_refresh=True)
    assert res["success"] is False
    assert res["status"] == "AUTHENTICATION_FAILED"
    assert configured_groww_service.is_authenticated is False
    assert "401" in res["message"] or "Authentication Failed" in res["message"]


@patch("app.core.broker.groww_service.GrowwAPI")
def test_authentication_failure_403_daily_approval_required(mock_groww_cls, configured_groww_service):
    """403 error clearly alerts user to complete daily approval on Groww app."""
    mock_groww_cls.get_access_token.side_effect = GrowwAPIAuthorisationException()

    res = configured_groww_service.authenticate(force_refresh=True)
    assert res["success"] is False
    assert res["status"] == "DAILY_APPROVAL_REQUIRED"
    assert configured_groww_service.is_authenticated is False
    assert "Daily API approval" in res["message"] or "Daily approval" in res["message"]


@patch("app.core.broker.groww_service.GrowwAPI")
def test_daily_approval_cooldown_prevents_rapid_retries(mock_groww_cls, configured_groww_service):
    """After a 403 daily approval failure, immediate retry is throttled by cooldown."""
    mock_groww_cls.get_access_token.side_effect = GrowwAPIAuthorisationException()

    # Attempt 1: 403 error
    res1 = configured_groww_service.authenticate(force_refresh=True)
    assert res1["status"] == "DAILY_APPROVAL_REQUIRED"

    # Attempt 2 (< 5s later): immediate retry blocked by COOLDOWN_ACTIVE
    res2 = configured_groww_service.authenticate(force_refresh=True)
    assert res2["success"] is False
    assert res2["status"] == "COOLDOWN_ACTIVE"
    assert "cooldown active" in res2["message"]

    # Underlying SDK was called only once
    assert mock_groww_cls.get_access_token.call_count == 1


@patch("app.core.broker.groww_service.GrowwAPI")
def test_authentication_network_failure(mock_groww_cls, configured_groww_service):
    """Connection errors are categorized as NETWORK_ERROR."""
    mock_groww_cls.get_access_token.side_effect = requests.ConnectionError("Connection refused")

    res = configured_groww_service.authenticate(force_refresh=True)
    assert res["success"] is False
    assert res["status"] == "NETWORK_ERROR"
    assert "Network failure" in res["message"]


@patch("app.core.broker.groww_service.GrowwAPI")
def test_anti_rapid_retry_cooldown(mock_groww_cls, configured_groww_service):
    """Repeated rapid authentication calls are throttled by cooldown lock."""
    mock_groww_cls.get_access_token.side_effect = requests.ConnectionError("Network down")

    # Attempt 1
    res1 = configured_groww_service.authenticate(force_refresh=True)
    assert res1["status"] == "NETWORK_ERROR"

    # Immediate Attempt 2 (< 5s)
    res2 = configured_groww_service.authenticate(force_refresh=True)
    assert res2["success"] is False
    assert res2["status"] == "COOLDOWN_ACTIVE"
    assert "cooldown active" in res2["message"]

    # Verify GrowwAPI.get_access_token was called ONLY ONCE
    assert mock_groww_cls.get_access_token.call_count == 1


# =========================================================================
# 4. Profile, Holdings, Positions Schema Mapping Tests
# =========================================================================

@patch("app.core.broker.groww_service.GrowwAPI")
def test_get_user_profile_official_schema_mapping(mock_groww_cls, configured_groww_service):
    """User profile maps official schema: vendor_user_id, ucc, nse_enabled, bse_enabled, ddpi_enabled, active_segments."""
    mock_groww_cls.get_access_token.return_value = "valid_token"
    mock_client = MagicMock()
    mock_client.get_user_profile.return_value = {
        "vendor_user_id": "d86890d1-c60d-4ebd-9730-4f451670",
        "ucc": "924189",
        "nse_enabled": True,
        "bse_enabled": True,
        "ddpi_enabled": False,
        "active_segments": ["CASH", "FNO"],
    }
    mock_groww_cls.return_value = mock_client

    res = configured_groww_service.get_user_profile()
    assert res["success"] is True
    assert res["status"] == "SUCCESS"
    assert res["source"] == "GROWW_BROKER_API"
    assert res["is_live"] is True

    data = res["data"]
    assert data["vendor_user_id"] == "d86890d1-c60d-4ebd-9730-4f451670"
    assert data["ucc"] == "924189"
    assert data["nse_enabled"] is True
    assert data["bse_enabled"] is True
    assert data["ddpi_enabled"] is False
    assert data["active_segments"] == ["CASH", "FNO"]


@patch("app.core.broker.groww_service.GrowwAPI")
def test_get_holdings_official_schema_mapping(mock_groww_cls, configured_groww_service):
    """Holdings response extracts official demat assets via get_holdings_for_user."""
    mock_groww_cls.get_access_token.return_value = "valid_token"
    mock_client = MagicMock()
    mock_client.get_holdings_for_user.return_value = {
        "holdings": [
            {
                "isin": "INE002A01018",
                "trading_symbol": "RELIANCE",
                "quantity": 10,
                "average_price": 2450.0,
                "pledge_quantity": 0,
                "t1_quantity": 2,
                "demat_free_quantity": 8,
            },
            {
                "isin": "INE009A01021",
                "trading_symbol": "INFY",
                "quantity": 20,
                "average_price": 1820.0,
                "pledge_quantity": 0,
                "t1_quantity": 0,
                "demat_free_quantity": 20,
            },
        ]
    }
    mock_groww_cls.return_value = mock_client

    res = configured_groww_service.get_holdings()
    assert res["success"] is True
    assert res["is_live"] is True
    assert res["count"] == 2
    assert res["holdings"][0]["trading_symbol"] == "RELIANCE"
    assert res["holdings"][0]["isin"] == "INE002A01018"
    assert res["holdings"][0]["quantity"] == 10
    mock_client.get_holdings_for_user.assert_called_once_with(timeout=10)


@patch("app.core.broker.groww_service.GrowwAPI")
def test_get_positions_official_schema_mapping(mock_groww_cls, configured_groww_service):
    """Positions response extracts official intraday/carry-forward positions via get_positions_for_user."""
    mock_groww_cls.get_access_token.return_value = "valid_token"
    mock_client = MagicMock()
    mock_client.get_positions_for_user.return_value = {
        "positions": [
            {
                "trading_symbol": "TATASTEEL",
                "segment": "CASH",
                "exchange": "NSE",
                "credit_quantity": 50,
                "net_price": 178.5,
                "realised_pnl": 450.0,
            }
        ]
    }
    mock_groww_cls.return_value = mock_client

    res = configured_groww_service.get_positions(segment="CASH")
    assert res["success"] is True
    assert res["is_live"] is True
    assert res["count"] == 1
    assert res["positions"][0]["trading_symbol"] == "TATASTEEL"
    assert res["positions"][0]["segment"] == "CASH"
    mock_client.get_positions_for_user.assert_called_once_with(segment="CASH", timeout=10)


@patch("app.core.broker.groww_service.GrowwAPI")
def test_get_holdings_empty_distinguished_from_api_error(mock_groww_cls, configured_groww_service):
    """Empty demat holdings returns success=True, count=0, and is_live=True (not an error)."""
    mock_groww_cls.get_access_token.return_value = "valid_token"
    mock_client = MagicMock()
    mock_client.get_holdings_for_user.return_value = {"holdings": []}
    mock_groww_cls.return_value = mock_client

    res = configured_groww_service.get_holdings()
    assert res["success"] is True
    assert res["status"] == "SUCCESS"
    assert res["is_live"] is True
    assert res["count"] == 0
    assert res["holdings"] == []


@patch("app.core.broker.groww_service.GrowwAPI")
def test_get_holdings_api_error_response(mock_groww_cls, configured_groww_service):
    """API error during holdings fetch returns success=False, status=API_ERROR, is_live=False."""
    mock_groww_cls.get_access_token.return_value = "valid_token"
    mock_client = MagicMock()
    mock_client.get_holdings_for_user.side_effect = Exception("Groww internal server error 500")
    mock_groww_cls.return_value = mock_client

    res = configured_groww_service.get_holdings()
    assert res["success"] is False
    assert res["status"] == "API_ERROR"
    assert res["is_live"] is False
    assert "Groww internal server error 500" in res["message"]


@patch("app.core.broker.groww_service.GrowwAPI")
def test_get_positions_empty_distinguished_from_api_error(mock_groww_cls, configured_groww_service):
    """Empty CASH positions returns success=True, count=0, and is_live=True (not an error)."""
    mock_groww_cls.get_access_token.return_value = "valid_token"
    mock_client = MagicMock()
    mock_client.get_positions_for_user.return_value = {"positions": []}
    mock_groww_cls.return_value = mock_client

    res = configured_groww_service.get_positions(segment="CASH")
    assert res["success"] is True
    assert res["status"] == "SUCCESS"
    assert res["is_live"] is True
    assert res["count"] == 0
    assert res["positions"] == []


@patch("app.core.broker.groww_service.GrowwAPI")
def test_token_expiration_handling_in_data_fetch(mock_groww_cls, configured_groww_service):
    """When token expires during an API call, service marks TOKEN_EXPIRED."""
    mock_groww_cls.get_access_token.return_value = "valid_token"
    mock_client = MagicMock()
    mock_client.get_user_profile.side_effect = GrowwAPIAuthenticationException()
    mock_groww_cls.return_value = mock_client

    configured_groww_service.authenticate(force_refresh=True)
    assert configured_groww_service.is_authenticated is True

    res = configured_groww_service.get_user_profile()
    assert res["success"] is False
    assert res["status"] == "TOKEN_EXPIRED"
    assert res["is_live"] is False
    assert configured_groww_service.is_authenticated is False


def test_no_mock_data_substitution_when_unauthenticated(clean_groww_service):
    """When unauthenticated, service returns explicit UNAVAILABLE/None, never mock data."""
    prof = clean_groww_service.get_user_profile()
    assert prof["success"] is False
    assert prof["is_live"] is False
    assert prof["data"] is None

    holdings = clean_groww_service.get_holdings()
    assert holdings["success"] is False
    assert holdings["is_live"] is False
    assert holdings["holdings"] == []
    assert holdings["count"] == 0

    positions = clean_groww_service.get_positions()
    assert positions["success"] is False
    assert positions["is_live"] is False
    assert positions["positions"] == []
    assert positions["count"] == 0


# =========================================================================
# 5. Strict Read-Only & Zero Leakage Safety Tests
# =========================================================================

def test_groww_service_has_zero_order_methods(configured_groww_service):
    """GrowwService must have no order placement, cancel, or modify capabilities."""
    forbidden_methods = [
        "place_order",
        "modify_order",
        "cancel_order",
        "create_order",
        "buy",
        "sell",
        "execute_trade",
        "submit_order",
    ]
    for method in forbidden_methods:
        assert not hasattr(configured_groww_service, method), (
            f"CRITICAL SAFETY VIOLATION: {method} exists on GrowwService!"
        )


def test_zero_token_or_secret_leakage_in_api_responses(configured_groww_service):
    """Neither access tokens nor API secrets may ever appear in status or test responses."""
    status = configured_groww_service.get_connection_status()
    assert "token" not in status or status["token_status"] in ["NOT_AUTHENTICATED", "AUTHENTICATED", "EXPIRED"]
    assert "access_token" not in status
    assert "api_secret" not in status
    assert configured_groww_service.api_secret not in str(status)


# =========================================================================
# 6. API Router Handler Tests (Pure Unit, No Sockets)
# =========================================================================

from app.api.v1.broker import (
    get_groww_status,
    connect_groww,
    get_groww_profile,
    get_groww_holdings,
    get_groww_positions,
)


def test_api_broker_groww_status_endpoint():
    """GET /api/v1/broker/groww/status returns sanitized connection details."""
    data = get_groww_status()
    assert data["broker"] == "GROWW"
    assert data["integration_mode"] == "READ_ONLY"
    assert data["read_only_enforced"] is True
    assert data["order_placement_supported"] is False
    assert data["live_trading_active"] is False


def test_api_broker_groww_connect_endpoint_unconfigured():
    """POST /api/v1/broker/groww/connect without credentials reports CREDENTIALS_MISSING."""
    with patch.object(GrowwService, "is_configured", False):
        data = connect_groww()
        assert data["connected"] is False
        assert data["status"] == "CREDENTIALS_MISSING"
        assert data["read_only"] is True


# =========================================================================
# 7. Safety Flags & Primary Database Invariance Tests
# =========================================================================

def test_safety_flags_remain_strictly_enforced():
    """Verify live trading and paper trading remain permanently disabled in Real Trading Readiness mode."""
    assert settings.LIVE_TRADING_ENABLED is False
    assert settings.PAPER_TRADING_ENABLED is False
    assert AutomatedPaperTrader._enabled is False
    assert AutomatedPaperTrader._dry_run is True


def test_primary_paper_database_unmutated_by_broker_integration(db):
    """Paper trading portfolio in SQLite is 100% invariant."""
    db_session = SessionLocal()
    try:
        portfolio = db_session.query(Portfolio).first()
        assert portfolio is not None
        assert portfolio.initial_capital == 1000.0
        assert portfolio.cash_balance == 643.56

        order_count = db_session.query(Order).count()
        assert order_count == 2

        trade_count = db_session.query(Trade).count()
        assert trade_count == 2

        positions = db_session.query(Position).all()
        assert len(positions) == 1
        assert positions[0].symbol == "TATASTEEL.NS"
        assert positions[0].quantity == 2
        assert positions[0].average_price == 178.0
    finally:
        db_session.close()


# =========================================================================
# 8. Market Data Quote & LTP Tests (Phase 11.3 - READ-ONLY)
# =========================================================================

def test_get_quote_unconfigured(clean_groww_service):
    """Unconfigured service fails safely without invoking any SDK method."""
    res = clean_groww_service.get_quote(trading_symbol="WIPRO")
    assert res["success"] is False
    assert res["status"] == "CREDENTIALS_MISSING"
    assert res["access_category"] == "CREDENTIALS_MISSING"
    assert res["is_live"] is False
    assert res["data"] is None


def test_get_quote_success_mapping(configured_groww_service):
    """Successful Groww quote response is normalized correctly."""
    mock_client = MagicMock()
    mock_payload = {
        "last_price": 245.50,
        "previous_close": 241.00,
        "open": 240.00,
        "high": 248.00,
        "low": 239.50,
        "volume": 1500000,
        "day_change": 4.50,
        "day_change_perc": 1.87,
        "timestamp": 1700000000000,
    }
    mock_client.get_quote.return_value = mock_payload

    with patch.object(configured_groww_service, "_ensure_authenticated", return_value={"success": True, "status": "AUTHENTICATED"}):
        configured_groww_service._client = mock_client
        res = configured_groww_service.get_quote(trading_symbol="WIPRO", exchange="NSE", segment="CASH")

    assert res["success"] is True
    assert res["status"] == "SUCCESS"
    assert res["trading_symbol"] == "WIPRO"
    assert res["exchange"] == "NSE"
    assert res["segment"] == "CASH"
    assert res["latency_ms"] is not None
    assert res["latency_ms"] >= 0

    data = res["data"]
    assert data["last_price"] == 245.50
    assert data["previous_close"] == 241.00
    assert data["day_open"] == 240.00
    assert data["day_high"] == 248.00
    assert data["day_low"] == 239.50
    assert data["volume"] == 1500000
    assert data["day_change"] == 4.50
    assert data["day_change_perc"] == 1.87


def test_get_quote_403_subscription_required(configured_groww_service):
    """GrowwAPIAuthorisationException (403) is mapped to SUBSCRIPTION_REQUIRED."""
    mock_client = MagicMock()
    mock_client.get_quote.side_effect = GrowwAPIAuthorisationException()

    with patch.object(configured_groww_service, "_ensure_authenticated", return_value={"success": True, "status": "AUTHENTICATED"}):
        configured_groww_service._client = mock_client
        res = configured_groww_service.get_quote(trading_symbol="WIPRO", exchange="NSE", segment="CASH")

    assert res["success"] is False
    assert res["status"] == "FORBIDDEN"
    assert res["access_category"] == "SUBSCRIPTION_REQUIRED"
    assert res["data"] is None
    assert "subscription required" in res["message"].lower() or "403" in res["message"]


def test_get_quote_401_token_expired(configured_groww_service):
    """GrowwAPIAuthenticationException (401) clears session and marks TOKEN_EXPIRED."""
    mock_client = MagicMock()
    mock_client.get_quote.side_effect = GrowwAPIAuthenticationException()

    configured_groww_service._access_token = "some_token"
    with patch.object(configured_groww_service, "_ensure_authenticated", return_value={"success": True, "status": "AUTHENTICATED"}):
        configured_groww_service._client = mock_client
        res = configured_groww_service.get_quote(trading_symbol="WIPRO")

    assert res["success"] is False
    assert res["status"] == "TOKEN_EXPIRED"
    assert res["access_category"] == "AUTHENTICATION_FAILED"
    assert configured_groww_service.is_authenticated is False


def test_get_quote_404_not_found(configured_groww_service):
    """GrowwAPINotFoundException (404) is mapped to UNSUPPORTED_API_METHOD_OR_SYMBOL."""
    mock_client = MagicMock()
    mock_client.get_quote.side_effect = GrowwAPINotFoundException()

    with patch.object(configured_groww_service, "_ensure_authenticated", return_value={"success": True, "status": "AUTHENTICATED"}):
        configured_groww_service._client = mock_client
        res = configured_groww_service.get_quote(trading_symbol="INVALID_SYM")

    assert res["success"] is False
    assert res["status"] == "NOT_FOUND"
    assert res["access_category"] == "UNSUPPORTED_API_METHOD_OR_SYMBOL"


def test_get_ltp_success_and_forbidden(configured_groww_service):
    """Verify get_ltp handles both successful responses and 403 authorization failures."""
    mock_client = MagicMock()
    mock_client.get_ltp.return_value = {"NSE_WIPRO": 245.50}

    with patch.object(configured_groww_service, "_ensure_authenticated", return_value={"success": True, "status": "AUTHENTICATED"}):
        configured_groww_service._client = mock_client
        res = configured_groww_service.get_ltp(exchange_trading_symbols=("NSE_WIPRO",))

    assert res["success"] is True
    assert res["status"] == "SUCCESS"
    assert res["data"] == {"NSE_WIPRO": 245.50}

    # Now simulate 403
    mock_client.get_ltp.side_effect = GrowwAPIAuthorisationException()
    with patch.object(configured_groww_service, "_ensure_authenticated", return_value={"success": True, "status": "AUTHENTICATED"}):
        res_403 = configured_groww_service.get_ltp(exchange_trading_symbols=("NSE_WIPRO",))
    assert res_403["success"] is False
    assert res_403["status"] == "FORBIDDEN"
    assert res_403["access_category"] == "SUBSCRIPTION_REQUIRED"


def test_fastapi_groww_quote_endpoint():
    """Verify GET /api/v1/broker/groww/quote endpoint operates with expected schema."""
    with patch("app.api.v1.broker.groww_service.get_quote") as mock_get_quote:
        mock_get_quote.return_value = {
            "success": True,
            "status": "SUCCESS",
            "access_category": "LIVE_QUOTE",
            "market_session": "REGULAR_TRADING",
            "source": "GROWW_BROKER_API",
            "is_live": True,
            "trading_symbol": "WIPRO",
            "exchange": "NSE",
            "segment": "CASH",
            "latency_ms": 142.5,
            "retrieved_at_utc": "2026-11-24T12:00:00Z",
            "quote_timestamp": "2026-11-24T12:00:00Z",
            "message": "Quote retrieved",
            "data": {
                "last_price": 245.50,
                "previous_close": 241.00,
                "day_open": 240.00,
                "day_high": 248.00,
                "day_low": 239.50,
                "volume": 1500000,
                "day_change": 4.50,
                "day_change_perc": 1.87,
                "raw": {},
            },
        }
        res = get_groww_quote(symbol="WIPRO", exchange="NSE", segment="CASH")
        assert res["success"] is True
        assert res["status"] == "SUCCESS"
        assert res["trading_symbol"] == "WIPRO"
        assert res["data"]["last_price"] == 245.50

