"""NEXTRADE AI - Groww Order Preview & Pre-Trade Risk Tests (Phase 12.2).

Validates:
1. Exact Decimal fee calculations & rounding (ROUND_HALF_UP).
2. Published minimum brokerage rule (lower of ₹20 or 0.1% trade value, subject to min of ₹5 or 2.5% trade value).
3. Published NSE transaction charges: 0.00307% (not 0.00297%).
4. Three mandatory BUY test examples:
   - ₹145.00 turnover: total debit is approximately ₹149.45 (Approved).
   - ₹495.00 turnover: total debit is approximately ₹501.49 (Rejected: exceeds ₹500 cap).
   - ₹499.50 turnover: total debit is approximately ₹505.99 (Rejected: exceeds ₹500 cap).
5. Subscription status: Explicitly tracked as UNKNOWN.
6. Price source validation: Rejection of delayed Yahoo Finance or unverified quotes for execution.
7. Actual required cash calculation (not assuming flat ₹500).
8. Pre-submission guard, idempotency replay prevention & uncertain submission protocol.
9. Total safety, read-only guarantees, and primary database invariance.
"""

import os
from decimal import Decimal
import pytest
from pydantic import ValidationError

from app.config import settings
from app.core.broker.groww_order_service import (
    GrowwOrderPreviewService,
    MAX_TRADE_CAPITAL_INR,
)
from app.schemas.groww_order import (
    GrowwOrderPreviewRequest,
    GrowwOrderPreviewResponse,
    GrowwOrderPreSubmissionCheckRequest,
    GrowwOrderPreSubmissionCheckResponse,
    GrowwOrderExecutionRequest,
    GrowwOrderExecutionResponse,
    GrowwOrderReconciliationRequest,
    GrowwOrderReconciliationResponse,
    GrowwManualTicketCreateRequest,
    GrowwManualTicketCreateResponse,
    GrowwManualReconciliationRequest,
    GrowwManualReconciliationResponse,
)
from app.api.v1.broker import (
    preview_groww_order,
    get_groww_order_capabilities,
    verify_groww_pre_submission,
    execute_groww_order,
    reconcile_groww_order,
)
from dashboard.utils import DashboardClient
from app.database import SessionLocal
from app.models.portfolio import Portfolio, Position
from app.models.order import Order
from app.models.trade import Trade


@pytest.fixture
def order_service():
    """Isolated GrowwOrderPreviewService instance."""
    return GrowwOrderPreviewService()


# =========================================================================
# 1. Official Groww SDK Order API & Subscription Status Inspection
# =========================================================================

def test_groww_sdk_order_capabilities_and_subscription_status(order_service):
    """Verify official Groww SDK support and confirm subscription status is UNKNOWN."""
    caps = order_service.inspect_sdk_capabilities()

    assert caps["sdk_available"] is True
    assert caps["place_order_supported"] is True
    assert caps["get_order_status_supported"] is True
    assert caps["get_order_list_supported"] is True
    assert caps["get_trade_list_supported"] is True
    assert caps["trade_list_method_name"] == "GrowwAPI.get_trade_list_for_order"
    assert caps["cnc_supported"] is True
    assert caps["nse_supported"] is True
    assert caps["limit_supported"] is True
    assert caps["cash_segment_supported"] is True

    # Subscription status cannot be confirmed without live order dispatch (which is prohibited)
    assert caps["subscription_status"] == "UNKNOWN"
    assert "subscription_notes" in caps

    # Mode remains PREVIEW_ONLY
    assert caps["mode"] == "PREVIEW_ONLY"
    assert caps["order_placement_active_in_app"] is False


# =========================================================================
# 2. Independent Calculator Tests (Three Mandatory BUY Examples)
# =========================================================================

def test_example_1_turnover_145_approved(order_service):
    """₹145 turnover: estimated total debit should be approximately ₹149.45 (Approved).
    
    Calculation breakdown:
    - Turnover: 1 share @ ₹145.00 = ₹145.00
    - Brokerage: min(20, 0.1% of 145 = 0.145) = 0.145
                 Minimum rule: min(5, 2.5% of 145 = 3.625) = 3.625
                 max(0.145, 3.625) = 3.625 -> rounded = ₹3.63
    - STT (0.1%): 0.145 -> ₹0.15
    - NSE charges (0.00307%): 0.00445 -> ₹0.00
    - NSE IPF (0.0001%): 0.000145 -> ₹0.00
    - SEBI (0.0001%): 0.000145 -> ₹0.00
    - Stamp duty (0.015%): 0.02175 -> ₹0.02
    - Taxable services: 3.63 + 0.00 + 0.00 + 0.00 = 3.63
    - GST (18% of 3.63): 0.6534 -> ₹0.65
    - Total charges: 3.63 + 0.15 + 0.00 + 0.00 + 0.00 + 0.02 + 0.65 = ₹4.45
    - Total Debit: 145.00 + 4.45 = ₹149.45 (Approved, <= ₹500.00)
    """
    req = GrowwOrderPreviewRequest(
        trading_symbol="TATASTEEL",
        quantity=1,
        limit_price=145.00,
        transaction_type="BUY",
    )

    res = order_service.preview_order(req)
    assert res.is_valid is True
    assert res.is_allowed is True
    assert res.order_value == 145.00
    assert res.estimated_brokerage == 3.63
    assert res.estimated_stt == 0.15
    assert res.estimated_exchange_charges == 0.00
    assert res.estimated_ipf_charges == 0.00
    assert res.estimated_sebi_charges == 0.00
    assert res.estimated_stamp_duty == 0.02
    assert res.estimated_gst == 0.65
    assert res.total_estimated_charges == 4.45
    assert res.estimated_total_debit == 149.45
    assert res.actual_required_funds == 149.45
    assert res.subscription_status == "UNKNOWN"
    assert len(res.rejection_reasons) == 0


def test_example_2_turnover_495_must_be_rejected(order_service):
    """₹495 turnover: estimated total debit should be approximately ₹501.49 and MUST be rejected.
    
    Calculation breakdown:
    - Turnover: 1 share @ ₹495.00 = ₹495.00
    - Brokerage: min(20, 0.1% of 495 = 0.495) = 0.495
                 Minimum rule: min(5, 2.5% of 495 = 12.375) = 5.00
                 max(0.495, 5.00) = 5.00 -> ₹5.00
    - STT (0.1%): 0.495 -> ₹0.50
    - NSE charges (0.00307%): 0.01519 -> ₹0.02
    - NSE IPF (0.0001%): 0.000495 -> ₹0.00
    - SEBI (0.0001%): 0.000495 -> ₹0.00
    - Stamp duty (0.015%): 0.07425 -> ₹0.07
    - Taxable services: 5.00 + 0.02 = 5.02
    - GST (18% of 5.02): 0.9036 -> ₹0.90
    - Total charges: 5.00 + 0.50 + 0.02 + 0.00 + 0.00 + 0.07 + 0.90 = ₹6.49
    - Total Debit: 495.00 + 6.49 = ₹501.49 (Exceeds ₹500.00 -> MUST BE REJECTED)
    """
    req = GrowwOrderPreviewRequest(
        trading_symbol="TEST495",
        quantity=1,
        limit_price=495.00,
        transaction_type="BUY",
    )

    res = order_service.preview_order(req)
    assert res.is_valid is True
    assert res.is_allowed is False
    assert res.order_value == 495.00
    assert res.estimated_brokerage == 5.00
    assert res.estimated_stt == 0.50
    assert res.estimated_exchange_charges == 0.02
    assert res.estimated_stamp_duty == 0.07
    assert res.estimated_gst == 0.90
    assert res.total_estimated_charges == 6.49
    assert res.estimated_total_debit == 501.49
    assert res.actual_required_funds == 501.49
    assert any("exceeds Phase 12 maximum cap of ₹500.00" in r for r in res.rejection_reasons)


def test_example_3_turnover_499_50_must_be_rejected(order_service):
    """₹499.50 turnover: MUST be rejected.
    
    Calculation breakdown:
    - Turnover: 1 share @ ₹499.50 = ₹499.50
    - Brokerage: ₹5.00
    - STT (0.1%): ₹0.50
    - NSE charges (0.00307%): ₹0.02
    - Stamp duty: ₹0.07
    - GST (18% of 5.02): ₹0.90
    - Total charges: ₹6.49
    - Total Debit: 499.50 + 6.49 = ₹505.99 (Exceeds ₹500.00 -> MUST BE REJECTED)
    """
    req = GrowwOrderPreviewRequest(
        trading_symbol="TEST499",
        quantity=1,
        limit_price=499.50,
        transaction_type="BUY",
    )

    res = order_service.preview_order(req)
    assert res.is_valid is True
    assert res.is_allowed is False
    assert res.estimated_total_debit == 505.99
    assert res.estimated_total_debit > 500.00
    assert any("exceeds Phase 12 maximum cap of ₹500.00" in r for r in res.rejection_reasons)


# =========================================================================
# 3. Price Source & Staleness Safety Guard
# =========================================================================

def test_price_source_yahoo_finance_strictly_rejected(order_service):
    """Rejecting orders where execution quote is derived from delayed Yahoo Finance."""
    req = GrowwOrderPreviewRequest(
        trading_symbol="TATASTEEL",
        quantity=1,
        limit_price=145.00,
        transaction_type="BUY",
        price_source="YAHOO_FINANCE",
    )
    res = order_service.preview_order(req)
    assert res.is_allowed is False
    assert any("delayed yahoo finance" in r.lower() for r in res.rejection_reasons)


def test_unverified_execution_price_rejected(order_service):
    """Rejecting orders where limit price is unverified."""
    req = GrowwOrderPreviewRequest(
        trading_symbol="TATASTEEL",
        quantity=1,
        limit_price=145.00,
        transaction_type="BUY",
        is_price_verified=False,
    )
    res = order_service.preview_order(req)
    assert res.is_allowed is False
    assert any("not verified" in r for r in res.rejection_reasons)


# =========================================================================
# 4. Prohibited Attributes Rejection
# =========================================================================

def test_market_orders_strictly_prohibited():
    """Attempting MARKET order is rejected at schema validation level."""
    with pytest.raises(ValidationError) as exc:
        GrowwOrderPreviewRequest(
            trading_symbol="TATASTEEL",
            order_type="MARKET",
            quantity=1,
            limit_price=150.0,
            transaction_type="BUY",
        )
    assert "Only LIMIT orders are permitted" in str(exc.value)


def test_intraday_mis_strictly_prohibited():
    """Attempting intraday MIS is rejected at schema validation level."""
    with pytest.raises(ValidationError) as exc:
        GrowwOrderPreviewRequest(
            trading_symbol="TATASTEEL",
            product="MIS",
            quantity=1,
            limit_price=150.0,
            transaction_type="BUY",
        )
    assert "Only CNC delivery product is permitted" in str(exc.value)


def test_fno_derivatives_strictly_prohibited():
    """Attempting derivatives FNO segment is rejected at schema validation level."""
    with pytest.raises(ValidationError) as exc:
        GrowwOrderPreviewRequest(
            trading_symbol="NIFTY26NOV25000CE",
            segment="FNO",
            quantity=1,
            limit_price=150.0,
            transaction_type="BUY",
        )
    assert "Only CASH equity segment is permitted" in str(exc.value)


def test_bse_exchange_strictly_prohibited():
    """Attempting BSE exchange is rejected at schema validation level."""
    with pytest.raises(ValidationError) as exc:
        GrowwOrderPreviewRequest(
            trading_symbol="TATASTEEL",
            exchange="BSE",
            quantity=1,
            limit_price=150.0,
            transaction_type="BUY",
        )
    assert "Only NSE exchange is permitted" in str(exc.value)


# =========================================================================
# 5. Sell Order Preview Calculations
# =========================================================================

def test_sell_order_preview_calculation(order_service):
    """Sell order preview calculates charges and net credit."""
    req = GrowwOrderPreviewRequest(
        trading_symbol="TATASTEEL",
        quantity=1,
        limit_price=150.00,
        transaction_type="SELL",
    )
    res = order_service.preview_order(req)
    assert res.is_allowed is True
    assert res.estimated_stamp_duty == 0.0  # Stamp duty only on BUY
    assert res.estimated_net_credit is not None
    assert res.estimated_net_credit < 150.00
    assert res.estimated_net_credit == round(150.00 - res.total_estimated_charges, 2)


# =========================================================================
# 6. REST API & Dashboard Client Integration
# =========================================================================

def test_fastapi_preview_endpoints():
    """Verify FastAPI router preview and capabilities endpoints."""
    caps = get_groww_order_capabilities()
    assert caps["sdk_available"] is True
    assert caps["place_order_supported"] is True
    assert caps["subscription_status"] == "UNKNOWN"

    req = GrowwOrderPreviewRequest(
        trading_symbol="WIPRO",
        quantity=1,
        limit_price=145.00,
        transaction_type="BUY",
    )
    res = preview_groww_order(req)
    assert res.is_allowed is True
    assert res.estimated_total_debit <= 500.00
    assert res.subscription_status == "UNKNOWN"


def test_dashboard_client_preview_methods():
    """Verify DashboardClient methods invoke preview service cleanly."""
    caps = DashboardClient.get_groww_order_capabilities()
    assert caps["place_order_supported"] is True

    req_dict = {
        "trading_symbol": "WIPRO",
        "exchange": "NSE",
        "segment": "CASH",
        "product": "CNC",
        "order_type": "LIMIT",
        "validity": "DAY",
        "transaction_type": "BUY",
        "quantity": 1,
        "limit_price": 145.00,
    }
    preview = DashboardClient.preview_groww_order(req_dict)
    assert preview["is_allowed"] is True
    assert preview["estimated_total_debit"] <= 500.00


# =========================================================================
# 7. Safety Flags & Database Invariance Audit
# =========================================================================

def test_safety_flags_and_database_invariance(db):
    """Ensure order preview never touches paper trading database or live trading state."""
    assert settings.LIVE_TRADING_ENABLED is False

    db_session = SessionLocal()
    try:
        portfolio = db_session.query(Portfolio).first()
        assert portfolio.initial_capital == 1000.0
        assert portfolio.cash_balance == 643.56

        assert db_session.query(Order).count() == 2
        assert db_session.query(Trade).count() == 2
        assert db_session.query(Position).count() == 1
    finally:
        db_session.close()


# =========================================================================
# 8. Phase 12.3: Pre-Submission Guard, Market Hours & Persistent Duplicates
# =========================================================================

def test_market_hours_validation():
    """Verify market hours validator enforces 09:15-15:30 IST on working weekdays."""
    from datetime import datetime, timezone
    from app.core.broker.market_hours import is_nse_market_open

    # 1. Open Session: Wednesday 2026-11-25 at 10:30 IST (05:00 UTC) -> OPEN
    open_dt = datetime(2026, 11, 25, 5, 0, 0, tzinfo=timezone.utc)
    is_open, msg = is_nse_market_open(open_dt)
    assert is_open is True
    assert "OPEN" in msg

    # 2. Before Market: Wednesday 2026-11-25 at 08:30 IST (03:00 UTC) -> CLOSED
    early_dt = datetime(2026, 11, 25, 3, 0, 0, tzinfo=timezone.utc)
    is_open, msg = is_nse_market_open(early_dt)
    assert is_open is False
    assert "not open yet" in msg

    # 3. After Market: Wednesday 2026-11-25 at 16:00 IST (10:30 UTC) -> CLOSED
    late_dt = datetime(2026, 11, 25, 10, 30, 0, tzinfo=timezone.utc)
    is_open, msg = is_nse_market_open(late_dt)
    assert is_open is False
    assert "closed for the day" in msg

    # 4. Weekend: Sunday 2026-11-29 at 11:00 IST (05:30 UTC) -> CLOSED
    weekend_dt = datetime(2026, 11, 29, 5, 30, 0, tzinfo=timezone.utc)
    is_open, msg = is_nse_market_open(weekend_dt)
    assert is_open is False
    assert "weekend" in msg

    # 5. Exchange Holiday: 2026-01-26 Republic Day at 11:00 IST -> CLOSED
    holiday_dt = datetime(2026, 1, 26, 5, 30, 0, tzinfo=timezone.utc)
    is_open, msg = is_nse_market_open(holiday_dt)
    assert is_open is False
    assert "exchange holiday" in msg


def test_persistent_order_store_duplicate_prevention():
    """Verify SQLite persistent store blocks duplicate reference IDs and identical intent hashes."""
    from app.core.broker.persistent_order_store import PersistentOrderStore
    import tempfile

    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        temp_db = f.name

    try:
        store = PersistentOrderStore(db_path=temp_db)
        # Register first intent
        ok, msg = store.register_order_intent(
            order_reference_id="NXT_REF_001",
            idempotency_hash="hash_001",
            trading_symbol="TATASTEEL",
            transaction_type="BUY",
            quantity=1,
            limit_price=145.00,
            turnover=145.00,
            total_debit=149.45,
        )
        assert ok is True

        # Second intent with SAME reference ID must fail
        ok2, msg2 = store.register_order_intent(
            order_reference_id="NXT_REF_001",
            idempotency_hash="hash_002",
            trading_symbol="TATASTEEL",
            transaction_type="BUY",
            quantity=1,
            limit_price=145.00,
            turnover=145.00,
            total_debit=149.45,
        )
        assert ok2 is False
        assert "order_reference_id 'NXT_REF_001' already exists" in msg2

        # Third intent with SAME hash must fail
        ok3, msg3 = store.register_order_intent(
            order_reference_id="NXT_REF_003",
            idempotency_hash="hash_001",
            trading_symbol="TATASTEEL",
            transaction_type="BUY",
            quantity=1,
            limit_price=145.00,
            turnover=145.00,
            total_debit=149.45,
        )
        assert ok3 is False
        assert "Identical order intent hash" in msg3
    finally:
        try:
            if os.path.exists(temp_db):
                os.remove(temp_db)
        except OSError:
            pass


def test_persistent_uncertain_submission_reconciliation():
    """Verify uncertain submission tracking and ambiguous manual review escalation."""
    from app.core.broker.persistent_order_store import PersistentOrderStore
    import tempfile

    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        temp_db = f.name

    try:
        store = PersistentOrderStore(db_path=temp_db)
        store.register_order_intent(
            order_reference_id="NXT_UNCERTAIN_01",
            idempotency_hash="hash_unc_01",
            trading_symbol="WIPRO",
            transaction_type="BUY",
            quantity=1,
            limit_price=145.00,
            turnover=145.00,
            total_debit=149.45,
        )

        # Mark timeout
        store.record_uncertain_submission("NXT_UNCERTAIN_01", "Gateway timeout after 15s")
        row = store.get_order_intent("NXT_UNCERTAIN_01")
        assert row["status"] == "UNCERTAIN_TIMEOUT"
        assert row["reconciliation_state"] == "PENDING_BROKER_QUERY"

        # Ambiguous resolution escalates to MANUAL_REVIEW_REQUIRED
        recon = store.reconcile_uncertain_submission(
            order_reference_id="NXT_UNCERTAIN_01",
            broker_order_id=None,
            broker_status=None,
            is_ambiguous=True,
            notes="Order missing from broker order list but status endpoint timed out",
        )
        assert recon["status"] == "MANUAL_REVIEW_REQUIRED"
        assert recon["reconciliation_state"] == "AMBIGUOUS_MANUAL_REVIEW"
    finally:
        try:
            if os.path.exists(temp_db):
                os.remove(temp_db)
        except OSError:
            pass


def test_pre_submission_guard_funds_and_market_hours(order_service):
    """Verify pre-submission guard checks available funds and market hours."""
    from app.core.broker.persistent_order_store import persistent_order_store
    persistent_order_store.clear_for_testing()

    req = GrowwOrderPreviewRequest(
        trading_symbol="TATASTEEL",
        quantity=1,
        limit_price=145.00,
        transaction_type="BUY",
    )
    key = order_service.generate_idempotency_key(req, client_nonce="nonce_funds_001")

    # 1. Insufficient funds check: Available ₹100.00 < Required ₹149.45 -> Rejected
    check_req_nofunds = GrowwOrderPreSubmissionCheckRequest(
        order=req,
        idempotency_key=key,
        order_reference_id="NXT_FUNDS_001",
        available_cash_balance=100.00,
        override_dt_utc="2026-11-25T05:00:00Z",  # Open session Wednesday
    )
    res_nofunds = order_service.verify_pre_submission_guard(check_req_nofunds)
    assert any("Insufficient funds" in r for r in res_nofunds.rejection_reasons)

    # 2. Market hours closed: Sunday -> Rejected
    key2 = order_service.generate_idempotency_key(req, client_nonce="nonce_mkt_002")
    check_req_closed = GrowwOrderPreSubmissionCheckRequest(
        order=req,
        idempotency_key=key2,
        order_reference_id="NXT_MKT_002",
        available_cash_balance=500.00,
        override_dt_utc="2026-11-29T05:00:00Z",  # Sunday weekend
    )
    res_closed = order_service.verify_pre_submission_guard(check_req_closed)
    assert any("Market hours check failed" in r for r in res_closed.rejection_reasons)
    assert res_closed.market_hours_status == "CLOSED"

    # 3. Clean operational readiness check during open hours with sufficient funds
    key3 = order_service.generate_idempotency_key(req, client_nonce="nonce_clean_003")
    check_req_clean = GrowwOrderPreSubmissionCheckRequest(
        order=req,
        idempotency_key=key3,
        order_reference_id="NXT_CLEAN_003",
        available_cash_balance=200.00,
        override_dt_utc="2026-11-25T05:00:00Z",  # Wednesday open hours
    )
    res_clean = order_service.verify_pre_submission_guard(check_req_clean)
    assert res_clean.is_blocked is True  # Real execution is disabled!
    assert res_clean.operational_readiness["groww_subscription_status"] == "UNKNOWN"
    assert res_clean.operational_readiness["static_ip_compliance"] == "NOT_REQUIRED"
    assert res_clean.operational_readiness["atomic_pre_submission_safety"] == "PASS"
    assert res_clean.operational_readiness["persistent_duplicate_protection"] == "PASS"
    assert res_clean.operational_readiness["market_hours_validation"] == "PASS"
    assert "PASS" in res_clean.operational_readiness["execution_disabled_policy"]

    # 4. Duplicate dispatch attempt for same reference must fail in persistent store
    res_dup = order_service.verify_pre_submission_guard(check_req_clean)
    assert any("Persistent Duplicate Blocked" in r for r in res_dup.rejection_reasons)
    assert res_dup.duplicate_protection_status == "DUPLICATE_BLOCKED"


# =========================================================================
# 8. Real Trading Readiness & Order Execution Workflow Tests
# =========================================================================

def test_order_execution_requires_exact_user_confirmation(order_service):
    """Execution must strictly reject if user confirmation is missing or incorrect."""
    # Attempt without confirmation
    exec_req_no_conf = GrowwOrderExecutionRequest(
        order_reference_id="NXT_TEST_001",
        idempotency_key="test_hash_001",
        user_confirmation=False,
        user_confirmation_text="",
    )
    res = order_service.execute_order(exec_req_no_conf)
    assert res.success is False
    assert res.status == "USER_CONFIRMATION_REJECTED"
    assert "Explicit confirmation flag" in res.message

    # Attempt with wrong text
    exec_req_wrong_txt = GrowwOrderExecutionRequest(
        order_reference_id="NXT_TEST_001",
        idempotency_key="test_hash_001",
        user_confirmation=True,
        user_confirmation_text="YES_CONFIRM",
    )
    res2 = order_service.execute_order(exec_req_wrong_txt)
    assert res2.success is False
    assert res2.status == "USER_CONFIRMATION_REJECTED"


def test_order_execution_rejects_unregistered_intent(order_service):
    """Execution must reject if order reference ID does not exist in persistent store."""
    exec_req = GrowwOrderExecutionRequest(
        order_reference_id="NXT_UNREGISTERED_999",
        idempotency_key="test_hash_999",
        user_confirmation=True,
        user_confirmation_text="CONFIRM_BUY_NSE_CNC_LIMIT",
    )
    res = order_service.execute_order(exec_req)
    assert res.success is False
    assert res.status == "INTENT_NOT_FOUND"


def test_order_execution_workflow_safety_interlock_blocks_real_order(order_service):
    """When LIVE_TRADING_ENABLED=False, execute_order must strictly block with EXECUTION_BLOCKED_SAFETY_LOCK."""
    # 1. Register a valid intent first via pre-submission guard
    req = GrowwOrderPreviewRequest(
        trading_symbol="WIPRO",
        quantity=1,
        limit_price=145.0,
        transaction_type="BUY",
    )
    key = order_service.generate_idempotency_key(req, client_nonce="nonce_exec_lock_001")
    ref_id = "NXT_EXEC_LOCK_001"
    check_req = GrowwOrderPreSubmissionCheckRequest(
        order=req,
        idempotency_key=key,
        order_reference_id=ref_id,
        available_cash_balance=200.0,
        override_dt_utc="2026-11-25T05:00:00Z",
    )
    order_service.verify_pre_submission_guard(check_req)

    # 2. Attempt execution with exact confirmation
    exec_req = GrowwOrderExecutionRequest(
        order_reference_id=ref_id,
        idempotency_key=key,
        user_confirmation=True,
        user_confirmation_text="CONFIRM_BUY_NSE_CNC_LIMIT",
    )
    exec_res = order_service.execute_order(exec_req)

    # Must be BLOCKED by safety lock
    assert exec_res.success is False
    assert exec_res.status == "EXECUTION_BLOCKED_SAFETY_LOCK"
    assert exec_res.safety_lock_active is True
    assert exec_res.live_trading_enabled is False
    assert "LIVE_TRADING_ENABLED=False" in exec_res.message
    assert exec_res.trading_symbol == "WIPRO"
    assert exec_res.quantity == 1
    assert exec_res.limit_price == 145.0
    assert exec_res.estimated_total_debit <= 500.0


def test_order_execution_rejects_idempotency_mismatch(order_service):
    """Execution must reject if submitted idempotency key doesn't match the registered hash."""
    req = GrowwOrderPreviewRequest(
        trading_symbol="TATASTEEL",
        quantity=1,
        limit_price=150.0,
        transaction_type="BUY",
    )
    key = order_service.generate_idempotency_key(req, client_nonce="nonce_mismatch_001")
    ref_id = "NXT_MISMATCH_001"
    check_req = GrowwOrderPreSubmissionCheckRequest(
        order=req,
        idempotency_key=key,
        order_reference_id=ref_id,
        available_cash_balance=300.0,
        override_dt_utc="2026-11-25T05:00:00Z",
    )
    order_service.verify_pre_submission_guard(check_req)

    # Attempt execution with wrong idempotency key
    exec_req = GrowwOrderExecutionRequest(
        order_reference_id=ref_id,
        idempotency_key="tampered_or_different_key",
        user_confirmation=True,
        user_confirmation_text="CONFIRM_BUY_NSE_CNC_LIMIT",
    )
    res = order_service.execute_order(exec_req)
    assert res.success is False
    assert res.status == "IDEMPOTENCY_MISMATCH"


def test_reconciliation_workflow(order_service):
    """Reconciliation endpoint must query intent and handle non-existent vs existing states."""
    # Query non-existent reference
    recon_unknown = order_service.reconcile_order("NXT_NONEXISTENT_REF")
    assert recon_unknown.status == "NOT_FOUND"
    assert recon_unknown.reconciliation_state == "INTENT_NOT_FOUND"

    # Query existing registered intent
    req = GrowwOrderPreviewRequest(
        trading_symbol="INFY",
        quantity=1,
        limit_price=400.0,
        transaction_type="BUY",
    )
    key = order_service.generate_idempotency_key(req, client_nonce="nonce_recon_001")
    ref_id = "NXT_RECON_001"
    check_req = GrowwOrderPreSubmissionCheckRequest(
        order=req,
        idempotency_key=key,
        order_reference_id=ref_id,
        available_cash_balance=500.0,
        override_dt_utc="2026-11-25T05:00:00Z",
    )
    order_service.verify_pre_submission_guard(check_req)

    recon_res = order_service.reconcile_order(ref_id)
    assert recon_res.order_reference_id == ref_id
    assert recon_res.reconciliation_state in ("RESOLVED", "AMBIGUOUS_MANUAL_REVIEW", "PENDING_BROKER_QUERY", "NONE")


def test_dashboard_client_execution_and_reconciliation_methods():
    """Verify DashboardClient methods for execute and reconcile work cleanly."""
    req_dict = {
        "order_reference_id": "NXT_DASH_001",
        "idempotency_key": "dash_test_key",
        "user_confirmation": False,
        "user_confirmation_text": "",
    }
    res = DashboardClient.execute_groww_order(req_dict)
    assert res["success"] is False
    assert res["status"] == "USER_CONFIRMATION_REJECTED"

    recon_res = DashboardClient.reconcile_groww_order("NXT_DASH_NONEXISTENT")
    assert recon_res["status"] == "NOT_FOUND"


# =========================================================================
# 9. Assisted Real-Money Trading Mode Specification Tests
# =========================================================================

def test_assisted_manual_static_ip_not_required(order_service):
    """Static IP requirement must be removed from manual assisted trading workflow."""
    caps = order_service.inspect_sdk_capabilities()
    assert caps["static_ip_readiness"] == "NOT_REQUIRED"
    assert "not required for Assisted Manual Trading" in caps["static_ip_notes"]
    assert caps["execution_mode"] == "ASSISTED_MANUAL_GROWW"

    # Preview also reports static IP not required
    preview = order_service.preview_order(
        GrowwOrderPreviewRequest(
            trading_symbol="WIPRO",
            quantity=1,
            limit_price=145.0,
            transaction_type="BUY",
        )
    )
    assert preview.static_ip_status == "NOT_REQUIRED_FOR_MANUAL_ASSISTED_TRADING"
    assert preview.execution_mode == "ASSISTED_MANUAL_GROWW"


def test_assisted_manual_price_source_labeling_never_claims_live(order_service):
    """Manually entered prices must clearly be labeled as user-entered and NEVER as live."""
    # User entered price
    preview_user = order_service.preview_order(
        GrowwOrderPreviewRequest(
            trading_symbol="WIPRO",
            quantity=1,
            limit_price=145.0,
            transaction_type="BUY",
            price_source="USER_ENTERED",
        )
    )
    assert "User-Entered (Manual)" in preview_user.price_label
    assert "NOT an API-verified live price" in preview_user.price_label
    assert preview_user.is_live_price is False

    # Delayed price must be strictly rejected for execution
    preview_delayed = order_service.preview_order(
        GrowwOrderPreviewRequest(
            trading_symbol="WIPRO",
            quantity=1,
            limit_price=145.0,
            transaction_type="BUY",
            price_source="DELAYED",
        )
    )
    assert preview_delayed.is_allowed is False
    assert any("prohibited" in r for r in preview_delayed.rejection_reasons)
    assert preview_delayed.is_live_price is False

    # Attempt to claim live price when market API is 403 must reject
    preview_live = order_service.preview_order(
        GrowwOrderPreviewRequest(
            trading_symbol="WIPRO",
            quantity=1,
            limit_price=145.0,
            transaction_type="BUY",
            price_source="LIVE",
        )
    )
    assert preview_live.is_allowed is False
    assert any("403 Forbidden" in r for r in preview_live.rejection_reasons)
    assert preview_live.is_live_price is False


def test_assisted_manual_funds_check_rejection(order_service):
    """Orders exceeding verified available funds must be strictly rejected even if <= ₹500."""
    # Order debit is ~₹149.45. Available cash is ₹115.00 -> Must reject!
    preview_req = GrowwOrderPreviewRequest(
        trading_symbol="WIPRO",
        quantity=1,
        limit_price=145.0,
        transaction_type="BUY",
        available_cash_balance=115.00,
    )
    preview = order_service.preview_order(preview_req)
    assert preview.is_allowed is False
    assert preview.funds_check_passed is False
    assert any("Insufficient funds" in r for r in preview.rejection_reasons)

    # Order with sufficient funds (e.g. ₹200.00 cash) -> Allowed
    preview_req_ok = GrowwOrderPreviewRequest(
        trading_symbol="WIPRO",
        quantity=1,
        limit_price=145.0,
        transaction_type="BUY",
        available_cash_balance=200.00,
    )
    preview_ok = order_service.preview_order(preview_req_ok)
    assert preview_ok.is_allowed is True
    assert preview_ok.funds_check_passed is True


def test_assisted_manual_ticket_generation_and_copyable_summary(order_service):
    """Verify manual ticket creation generates structured copyable plain text summary."""
    from unittest.mock import patch
    from app.core.broker.persistent_order_store import persistent_order_store
    persistent_order_store.clear_for_testing()

    ticket_req = GrowwManualTicketCreateRequest(
        order=GrowwOrderPreviewRequest(
            trading_symbol="TATASTEEL",
            quantity=1,
            limit_price=140.0,
            transaction_type="BUY",
            available_cash_balance=300.00,
        ),
        available_cash_balance=300.00,
        user_notes="Assisted ticket test",
    )
    with patch("app.core.broker.groww_service.groww_service.get_available_margin", return_value={"status": "SUCCESS", "success": True, "clear_cash": 300.00, "available_cash": 300.00}):
        ticket_resp = order_service.create_manual_ticket(ticket_req)

    assert ticket_resp.success is True
    assert ticket_resp.status == "MANUAL_TICKET_GENERATED"
    assert ticket_resp.trading_symbol == "TATASTEEL"
    assert ticket_resp.transaction_type == "BUY"
    assert ticket_resp.quantity == 1
    assert ticket_resp.limit_price == 140.0
    assert ticket_resp.static_ip_status == "NOT_REQUIRED_FOR_MANUAL_ASSISTED_TRADING"
    assert "NEXTRADE AI never executes orders directly" in ticket_resp.execution_notice

    # Verify copyable plain text summary structure
    summary = ticket_resp.copyable_order_summary
    assert "GROWW MANUAL ASSISTED ORDER TICKET" in summary
    assert "Stock Symbol:           TATASTEEL" in summary
    assert "Order Action:           BUY" in summary
    assert "Product:                CNC" in summary
    assert "Order Type:             LIMIT" in summary
    assert "Strict Cap: ₹500.00" in summary
    assert "OFFICIAL GROWW APP INSTRUCTIONS" in summary
    assert "NEXTRADE AI DOES NOT EXECUTE OR ROUTE THIS ORDER" in summary


def test_assisted_manual_ticket_blocked_when_debit_exceeds_available_cash_no_buy_instructions(order_service):
    """When estimated debit exceeds available cash, ticket must be NON-EXECUTABLE with no actionable BUY steps."""
    from unittest.mock import patch
    from app.core.broker.persistent_order_store import persistent_order_store
    persistent_order_store.clear_for_testing()

    # Turnover ₹145 -> estimated debit ~₹149.45. Available cash ₹115.00
    ticket_req = GrowwManualTicketCreateRequest(
        order=GrowwOrderPreviewRequest(
            trading_symbol="WIPRO",
            quantity=1,
            limit_price=145.0,
            transaction_type="BUY",
            available_cash_balance=115.00,
        ),
        available_cash_balance=115.00,
    )
    with patch("app.core.broker.groww_service.groww_service.get_available_margin", return_value={"status": "SUCCESS", "success": True, "clear_cash": 115.00, "available_cash": 115.00}):
        ticket_resp = order_service.create_manual_ticket(ticket_req)

    # 1. Ticket must be rejected as NON-EXECUTABLE
    assert ticket_resp.success is False
    assert ticket_resp.is_executable is False
    assert ticket_resp.status == "TICKET_REJECTED_NON_EXECUTABLE"
    assert ticket_resp.funds_check_passed is False
    assert any("Insufficient funds" in r for r in ticket_resp.rejection_reasons)

    # 2. Must clearly mark summary as NON-EXECUTABLE
    summary = ticket_resp.copyable_order_summary
    assert "NON-EXECUTABLE — DO NOT PLACE IN GROWW" in summary
    assert "REJECTION NOTICE — ACTIONABLE BUY INSTRUCTIONS ARE BLOCKED" in summary

    # 3. Actionable BUY instructions must be completely ABSENT
    assert "OFFICIAL GROWW APP INSTRUCTIONS" not in summary
    assert "1. Open your official Groww Mobile App" not in summary
    assert "Tap 'BUY' to submit order manually" not in summary


def test_assisted_manual_both_limits_enforced_independently(order_service):
    """Enforce both limits independently: debit <= 500 and debit <= freshly retrieved cash."""
    # Case A: Debit > ₹500, Cash = ₹1000.00 (Fails ₹500 cap, passes cash)
    req_cap_fail = GrowwOrderPreviewRequest(
        trading_symbol="WIPRO",
        quantity=1,
        limit_price=495.0,  # Debit ~₹501.49
        transaction_type="BUY",
        available_cash_balance=1000.00,
    )
    prev_a = order_service.preview_order(req_cap_fail)
    assert prev_a.is_allowed is False
    assert any("exceeds Phase 12 maximum cap" in r or "exceeds" in r for r in prev_a.rejection_reasons)
    assert not any("Insufficient funds" in r for r in prev_a.rejection_reasons)

    # Case B: Debit <= ₹500, Cash = ₹115.00 (Passes ₹500 cap, fails cash)
    req_cash_fail = GrowwOrderPreviewRequest(
        trading_symbol="WIPRO",
        quantity=1,
        limit_price=145.0,  # Debit ~₹149.45
        transaction_type="BUY",
        available_cash_balance=115.00,
    )
    prev_b = order_service.preview_order(req_cash_fail)
    assert prev_b.is_allowed is False
    assert any("Insufficient funds" in r for r in prev_b.rejection_reasons)
    assert not any("exceeds Phase 12 maximum cap" in r for r in prev_b.rejection_reasons)

    # Case C: Debit > ₹500, Cash = ₹100.00 (Fails both independently)
    req_both_fail = GrowwOrderPreviewRequest(
        trading_symbol="WIPRO",
        quantity=1,
        limit_price=495.0,  # Debit ~₹501.49
        transaction_type="BUY",
        available_cash_balance=100.00,
    )
    prev_c = order_service.preview_order(req_both_fail)
    assert prev_c.is_allowed is False
    assert any("exceeds" in r for r in prev_c.rejection_reasons)
    assert any("Insufficient funds" in r for r in prev_c.rejection_reasons)


def test_assisted_manual_reconciliation_workflow(order_service):
    """Order is recorded as broker-confirmed ONLY after broker verification; else USER_REPORTED_UNVERIFIED."""
    from app.core.broker.persistent_order_store import persistent_order_store
    from unittest.mock import patch, MagicMock
    persistent_order_store.clear_for_testing()

    # 1. Create a local manual ticket
    ticket_req = GrowwManualTicketCreateRequest(
        order=GrowwOrderPreviewRequest(
            trading_symbol="WIPRO",
            quantity=1,
            limit_price=145.0,
            transaction_type="BUY",
            available_cash_balance=250.00,
        ),
        order_reference_id="TICKET_RECON_TEST_001",
        available_cash_balance=250.00,
    )
    with patch("app.core.broker.groww_service.groww_service.get_available_margin", return_value={"status": "SUCCESS", "success": True, "clear_cash": 250.00, "available_cash": 250.00}):
        t_resp = order_service.create_manual_ticket(ticket_req)
    assert t_resp.success is True

    # 2. Attempt reconciliation without user verification -> Rejected
    unverified_req = GrowwManualReconciliationRequest(
        order_reference_id="TICKET_RECON_TEST_001",
        broker_order_id="1000000000987654",
        user_verified=False,
    )
    recon_fail = order_service.reconcile_manual_ticket(unverified_req)
    assert recon_fail.success is False
    assert recon_fail.status == "USER_VERIFICATION_REQUIRED"

    # 3. User enters Order ID, but broker verification is unavailable -> USER_REPORTED_UNVERIFIED (NOT broker confirmed)
    valid_unverified_req = GrowwManualReconciliationRequest(
        order_reference_id="TICKET_RECON_TEST_001",
        broker_order_id="1000000000987654",
        user_verified=True,
        user_broker_status="FILLED",
        notes="User entered ID from app.",
    )
    recon_unverified = order_service.reconcile_manual_ticket(valid_unverified_req)
    assert recon_unverified.success is True
    assert recon_unverified.status == "USER_REPORTED_UNVERIFIED"
    assert recon_unverified.reconciliation_state == "PENDING_BROKER_VERIFICATION"
    assert recon_unverified.is_broker_confirmed is False
    assert "could not be verified in Groww order history" in recon_unverified.message

    intent_unverified = persistent_order_store.get_order_intent("TICKET_RECON_TEST_001")
    assert intent_unverified["status"] == "USER_REPORTED_UNVERIFIED"
    assert intent_unverified["broker_order_id"] == "1000000000987654"

    # 4. When broker API verifies the order ID in order history -> BROKER_CONFIRMED
    from app.core.broker.groww_service import groww_service, GrowwService
    from unittest.mock import PropertyMock
    mock_client = MagicMock()
    mock_client.get_order_list.return_value = {
        "order_list": [
            {
                "groww_order_id": "1000000000987654",
                "trading_symbol": "WIPRO",
                "order_status": "FILLED",
                "quantity": 1,
            }
        ]
    }
    with patch.object(GrowwService, "is_authenticated", new_callable=PropertyMock, return_value=True), patch.object(groww_service, "_client", mock_client):
        recon_confirmed = order_service.reconcile_manual_ticket(valid_unverified_req)
        assert recon_confirmed.success is True
        assert recon_confirmed.status == "BROKER_CONFIRMED"
        assert recon_confirmed.reconciliation_state == "VERIFIED_ON_BROKER"
        assert recon_confirmed.is_broker_confirmed is True
        assert "confirmed on broker" in recon_confirmed.message

    intent_confirmed = persistent_order_store.get_order_intent("TICKET_RECON_TEST_001")
    assert intent_confirmed["status"] == "BROKER_CONFIRMED"
    assert intent_confirmed["reconciliation_state"] == "VERIFIED_ON_BROKER"


def test_assisted_manual_dashboard_client_integration():
    """Verify DashboardClient methods support assisted ticket generation and reconciliation."""
    from unittest.mock import patch
    from app.core.broker.persistent_order_store import persistent_order_store
    persistent_order_store.clear_for_testing()

    ticket_req = {
        "order": {
            "trading_symbol": "ITC",
            "quantity": 1,
            "limit_price": 200.0,
            "transaction_type": "BUY",
            "available_cash_balance": 300.0,
        },
        "order_reference_id": "TICKET_CLIENT_TEST_001",
        "available_cash_balance": 300.0,
    }
    with patch("app.core.broker.groww_service.groww_service.get_available_margin", return_value={"status": "SUCCESS", "success": True, "clear_cash": 300.0, "available_cash": 300.0}):
        t_resp = DashboardClient.create_groww_manual_ticket(ticket_req)
    assert t_resp["success"] is True
    assert t_resp["order_reference_id"] == "TICKET_CLIENT_TEST_001"
    assert t_resp["status"] == "MANUAL_TICKET_GENERATED"

    recon_req = {
        "order_reference_id": "TICKET_CLIENT_TEST_001",
        "broker_order_id": "GROWW_ORD_99999",
        "user_verified": True,
        "user_broker_status": "ACKED",
    }
    r_resp = DashboardClient.reconcile_groww_manual_order(recon_req)
    assert r_resp["success"] is True
    # Without mock broker list, must be USER_REPORTED_UNVERIFIED
    assert r_resp["status"] == "USER_REPORTED_UNVERIFIED"
    assert r_resp["broker_order_id"] == "GROWW_ORD_99999"
    assert r_resp["is_broker_confirmed"] is False



