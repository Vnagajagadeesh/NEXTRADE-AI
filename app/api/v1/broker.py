"""NEXTRADE AI - Broker Integration API Router (Phase 11.1 - READ-ONLY).

Exposes secure, read-only endpoints to interact with Groww broker API:
- Status check
- Connection test
- Profile retrieval
- Demat holdings inspection
- Current positions inspection

SAFETY ENFORCEMENT:
- Live execution is hard-blocked at runtime (`LIVE_TRADING_ENABLED=False` raises `RuntimeError` if enabled in `app/config.py`).
- Order preview, pre-submission guard, and guarded `/order/execute` enforce `EXECUTION_BLOCKED_SAFETY_LOCK`, explicit `CONFIRM_BUY_NSE_CNC_LIMIT` confirmation, and a ₹500.00 capital cap.
- No credential leakage in responses or logs.
"""

from typing import Optional
from fastapi import APIRouter, Query, status

from app.core.broker.groww_service import groww_service
from app.core.broker.groww_order_service import groww_order_preview_service
from app.schemas.broker import (
    GrowwConnectionStatusResponse,
    GrowwConnectionTestResponse,
    GrowwProfileResponse,
    GrowwHoldingsResponse,
    GrowwPositionsResponse,
    GrowwQuoteResponse,
    GrowwMarginResponse,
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

router = APIRouter(prefix="/broker/groww", tags=["Broker Integration - Groww (Read-Only)"])


@router.get(
    "/status",
    response_model=GrowwConnectionStatusResponse,
    summary="Get Groww connection status",
    description="Returns sanitized connection and authentication status. Zero credentials exposed.",
)
def get_groww_status():
    """Retrieve connection status of Groww broker integration."""
    return groww_service.get_connection_status()


@router.get(
    "/margin",
    response_model=GrowwMarginResponse,
    summary="Get Groww available margin and cash balance",
    description="Returns verified live unencumbered cash balance and margin breakdown.",
)
def get_groww_margin():
    """Retrieve verified available margin from Groww Trading API."""
    return groww_service.get_available_margin()


@router.post(
    "/connect",
    response_model=GrowwConnectionTestResponse,
    summary="Test Groww connection",
    description="Attempts authentication and basic profile handshake. Read-only operation.",
)
def connect_groww():
    """Execute safe read-only connection test against Groww Trading API."""
    return groww_service.test_connection()


@router.get(
    "/profile",
    response_model=GrowwProfileResponse,
    summary="Get user profile from Groww",
    description="Retrieves live authenticated user profile details from Groww. Pure read-only.",
)
def get_groww_profile():
    """Fetch live user profile from Groww."""
    return groww_service.get_user_profile()


@router.get(
    "/holdings",
    response_model=GrowwHoldingsResponse,
    summary="Get demat holdings from Groww",
    description="Retrieves live equity demat holdings from Groww. Pure read-only.",
)
def get_groww_holdings():
    """Fetch live demat holdings from Groww."""
    return groww_service.get_holdings()


@router.get(
    "/positions",
    response_model=GrowwPositionsResponse,
    summary="Get trading positions from Groww",
    description="Retrieves live open trading positions from Groww. Pure read-only.",
)
def get_groww_positions(segment: Optional[str] = Query(default="CASH", description="Segment e.g. CASH, FNO")):
    """Fetch live open positions from Groww."""
    return groww_service.get_positions(segment=segment)


@router.get(
    "/quote",
    response_model=GrowwQuoteResponse,
    summary="Get market quote from Groww",
    description="Retrieves market quote for an equity symbol from Groww. Pure read-only.",
)
def get_groww_quote(
    symbol: str = Query(default="WIPRO", description="Trading symbol, e.g. WIPRO"),
    exchange: str = Query(default="NSE", description="Exchange, e.g. NSE, BSE"),
    segment: str = Query(default="CASH", description="Segment, e.g. CASH, FNO"),
):
    """Fetch market quote from Groww."""
    return groww_service.get_quote(trading_symbol=symbol, exchange=exchange, segment=segment)


@router.post(
    "/order/preview",
    response_model=GrowwOrderPreviewResponse,
    summary="Preview Groww equity order & estimate charges (Phase 12)",
    description="Calculates exact brokerage, STT, exchange fees, and statutory charges. Enforces ₹500.00 maximum capital cap. PREVIEW ONLY.",
)
def preview_groww_order(req: GrowwOrderPreviewRequest):
    """Generate pre-trade risk evaluation and statutory fee breakdown."""
    return groww_order_preview_service.preview_order(req)


@router.get(
    "/order/capabilities",
    summary="Get Groww order placement capabilities & permissions",
    description="Inspects SDK order placement support, exchange coverage, and execution rules.",
)
def get_groww_order_capabilities():
    """Retrieve Groww API order capabilities matrix."""
    return groww_order_preview_service.inspect_sdk_capabilities()


@router.post(
    "/order/pre-submission-check",
    response_model=GrowwOrderPreSubmissionCheckResponse,
    summary="Final immediate pre-submission safety assertion (Phase 12.1)",
    description="Re-verifies strict ₹500 cap, enforces order idempotency, asserts uncertain submission protocol, and blocks execution.",
)
def verify_groww_pre_submission(req: GrowwOrderPreSubmissionCheckRequest):
    """Execute immediate pre-submission guard against real order submission."""
    return groww_order_preview_service.verify_pre_submission_guard(req)


@router.post(
    "/order/execute",
    response_model=GrowwOrderExecutionResponse,
    summary="Execute approved Groww order with explicit confirmation gate",
    description="Requires explicit user confirmation. Enforces hard safety locks (LIVE_TRADING_ENABLED=False) to prevent unauthorized orders.",
)
def execute_groww_order(req: GrowwOrderExecutionRequest):
    """Execute real Groww order subject to safety lock and explicit user confirmation."""
    return groww_order_preview_service.execute_order(req)


@router.post(
    "/order/reconcile",
    response_model=GrowwOrderReconciliationResponse,
    summary="Reconcile order reference with Groww broker",
    description="Queries Groww API by client order reference to confirm execution status and eliminate uncertain timeout states.",
)
def reconcile_groww_order(req: GrowwOrderReconciliationRequest):
    """Reconcile an uncertain order submission against Groww broker records."""
    return groww_order_preview_service.reconcile_order(req.order_reference_id)


@router.get(
    "/order/status/{order_reference_id}",
    response_model=GrowwOrderReconciliationResponse,
    summary="Query Groww order status by client reference",
    description="Fetches live or cached order state for a given order reference ID.",
)
def get_groww_order_status_by_ref(order_reference_id: str):
    """Query order state by client reference ID."""
    return groww_order_preview_service.reconcile_order(order_reference_id)


@router.post(
    "/order/manual-ticket",
    response_model=GrowwManualTicketCreateResponse,
    summary="Create assisted manual order ticket",
    description="Generates copyable plain-text order ticket and audit record for manual submission in Groww app.",
)
def create_groww_manual_ticket(req: GrowwManualTicketCreateRequest):
    """Generate manual order ticket with strict pre-trade safety checks and copyable instructions."""
    return groww_order_preview_service.create_manual_ticket(req)


@router.post(
    "/order/manual-reconcile",
    response_model=GrowwManualReconciliationResponse,
    summary="Reconcile manually placed order with actual Groww Order ID",
    description="Records order as broker-confirmed only after explicit user verification of actual Groww Order ID.",
)
def reconcile_groww_manual_order(req: GrowwManualReconciliationRequest):
    """Record manual order as broker-confirmed with Groww Order ID and verified status."""
    return groww_order_preview_service.reconcile_manual_ticket(req)





