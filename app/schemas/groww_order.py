"""NEXTRADE AI - Groww Order Schemas (Phase 12 - PREVIEW ONLY).

Schemas for pre-trade risk evaluation, fee estimation, and order validation.
Strictly PREVIEW-ONLY: zero order submission supported in this phase.
"""

from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field, field_validator


class GrowwOrderPreviewRequest(BaseModel):
    """Request model for pre-trade risk preview."""

    trading_symbol: str = Field(..., description="NSE trading symbol e.g. TATASTEEL, WIPRO")
    exchange: str = Field(default="NSE", description="Exchange: strictly NSE")
    segment: str = Field(default="CASH", description="Segment: strictly CASH equity")
    product: str = Field(default="CNC", description="Product: strictly CNC (Cash & Carry delivery)")
    order_type: str = Field(default="LIMIT", description="Order type: strictly LIMIT (Market orders prohibited)")
    validity: str = Field(default="DAY", description="Validity: strictly DAY")
    transaction_type: str = Field(..., description="BUY or SELL")
    quantity: int = Field(..., ge=1, description="Quantity: positive integer >= 1")
    limit_price: float = Field(..., gt=0.0, description="Limit price in INR (> 0.0)")
    price_source: str = Field(default="USER_ENTERED", description="Price quote origin: USER_ENTERED, DELAYED, LIVE")
    is_price_verified: bool = Field(default=True, description="Explicit confirmation of verified limit price")
    available_cash_balance: Optional[float] = Field(default=None, description="Optional verified available cash in Groww wallet")

    @field_validator("trading_symbol")
    @classmethod
    def clean_symbol(cls, v: str) -> str:
        s = v.strip().upper()
        if s.endswith(".NS"):
            s = s[:-3]
        if not s:
            raise ValueError("Trading symbol cannot be empty.")
        return s

    @field_validator("exchange")
    @classmethod
    def validate_exchange(cls, v: str) -> str:
        s = v.strip().upper()
        if s != "NSE":
            raise ValueError("Only NSE exchange is permitted for Phase 12 equity trades.")
        return s

    @field_validator("segment")
    @classmethod
    def validate_segment(cls, v: str) -> str:
        s = v.strip().upper()
        if s != "CASH":
            raise ValueError("Only CASH equity segment is permitted. Derivatives (FNO) prohibited.")
        return s

    @field_validator("product")
    @classmethod
    def validate_product(cls, v: str) -> str:
        s = v.strip().upper()
        if s != "CNC":
            raise ValueError("Only CNC delivery product is permitted. Intraday (MIS) prohibited.")
        return s

    @field_validator("order_type")
    @classmethod
    def validate_order_type(cls, v: str) -> str:
        s = v.strip().upper()
        if s != "LIMIT":
            raise ValueError("Only LIMIT orders are permitted. MARKET orders are strictly prohibited.")
        return s

    @field_validator("transaction_type")
    @classmethod
    def validate_transaction_type(cls, v: str) -> str:
        s = v.strip().upper()
        if s not in ("BUY", "SELL"):
            raise ValueError("Transaction type must be BUY or SELL.")
        return s


class GrowwOrderPreviewResponse(BaseModel):
    """Response model containing detailed fee estimation and pre-trade limit verdict."""

    is_valid: bool
    is_allowed: bool
    max_capital_cap: float = 500.00
    trading_symbol: str
    exchange: str = "NSE"
    segment: str = "CASH"
    product: str = "CNC"
    order_type: str = "LIMIT"
    validity: str = "DAY"
    transaction_type: str
    quantity: int
    limit_price: float
    order_value: float
    estimated_brokerage: float
    estimated_stt: float
    estimated_exchange_charges: float
    estimated_ipf_charges: float = 0.0
    estimated_gst: float
    estimated_stamp_duty: float
    estimated_sebi_charges: float
    total_estimated_charges: float
    estimated_total_debit: float
    estimated_net_credit: Optional[float] = None
    actual_required_funds: float = 0.0
    subscription_status: str = "UNKNOWN"
    brokerage_formula: str = "lower of ₹20 or 0.1% trade value, subject to min of ₹5 or 2.5% trade value"
    rounding_method: str = "Decimal ROUND_HALF_UP"
    price_label: str = Field(default="User-Entered (Manual) — NOT an API-verified live price")
    is_live_price: bool = Field(default=False)
    available_cash_balance: Optional[float] = None
    funds_check_passed: bool = True
    copyable_order_summary: str = Field(default="")
    static_ip_status: str = Field(default="NOT_REQUIRED_FOR_MANUAL_ASSISTED_TRADING")
    execution_mode: str = Field(default="ASSISTED_MANUAL_GROWW")
    rejection_reasons: List[str] = Field(default_factory=list)
    safety_flags: Dict[str, bool] = Field(default_factory=dict)
    preview_generated_at_utc: str
    execution_blocked_notice: str


class GrowwOrderPreSubmissionCheckRequest(BaseModel):
    """Request model for final immediate pre-submission safety, market hours, and idempotency check."""

    order: GrowwOrderPreviewRequest
    idempotency_key: str = Field(..., description="Unique client idempotency key to prevent double submission")
    order_reference_id: Optional[str] = Field(default=None, description="Persistent unique client order reference (e.g. NEXTRADE_20261124_001)")
    client_order_reference: Optional[str] = Field(default=None, description="Optional client order reference ID")
    available_cash_balance: Optional[float] = Field(default=None, description="Current unencumbered cash balance in Groww trading wallet")
    override_dt_utc: Optional[str] = Field(default=None, description="Optional ISO datetime string to override current time for market hours testing")


class GrowwOrderPreSubmissionCheckResponse(BaseModel):
    """Response model for pre-submission safety assertion and operational readiness."""

    passed: bool
    is_blocked: bool
    estimated_total_debit: float
    actual_required_funds: float = 0.0
    max_capital_cap: float = 500.00
    subscription_status: str = "UNKNOWN"
    static_ip_readiness: str = "NOT_REQUIRED"
    market_hours_status: str = "CLOSED"
    duplicate_protection_status: str = "PERSISTENT_STORE_VALIDATED"
    operational_readiness: Dict[str, str] = Field(default_factory=dict)
    idempotency_key: str
    order_reference_id: Optional[str] = None
    copyable_order_summary: Optional[str] = None
    rejection_reasons: List[str] = Field(default_factory=list)
    reconciliation_protocol: Dict[str, Any]
    safety_assertions: Dict[str, bool]
    message: str


class GrowwManualTicketCreateRequest(BaseModel):
    """Request model for creating an assisted manual order ticket."""

    order: GrowwOrderPreviewRequest
    order_reference_id: Optional[str] = Field(default=None, description="Client reference ID e.g. TICKET_WIPRO_20261124_001")
    idempotency_key: Optional[str] = Field(default=None, description="Unique idempotency token")
    available_cash_balance: Optional[float] = Field(default=None, description="Verified available cash balance in Groww wallet")
    user_notes: Optional[str] = Field(default="", description="Optional user notes")


class GrowwManualTicketCreateResponse(BaseModel):
    """Response model for assisted manual order ticket generation."""

    success: bool
    order_reference_id: str
    idempotency_key: str
    trading_symbol: str
    transaction_type: str
    quantity: int
    limit_price: float
    order_value: float
    total_charges: float
    estimated_total_debit: float
    available_cash_balance: Optional[float] = None
    funds_check_passed: bool = True
    cap_check_passed: bool = True
    cash_check_passed: bool = True
    is_executable: bool = True
    status: str = "MANUAL_TICKET_GENERATED"
    price_label: str = "User-Entered (Manual) — NOT an API-verified live price"
    is_live_price: bool = False
    copyable_order_summary: str
    static_ip_status: str = "NOT_REQUIRED_FOR_MANUAL_ASSISTED_TRADING"
    execution_notice: str = "ASSISTED MANUAL MODE: Place this order manually in your Groww app. NEXTRADE AI never executes orders directly."
    rejection_reasons: List[str] = Field(default_factory=list)
    message: str
    created_at_utc: str


class GrowwManualReconciliationRequest(BaseModel):
    """Request model to manually reconcile an order with actual Groww broker confirmation."""

    order_reference_id: str = Field(..., description="Client ticket reference ID to reconcile")
    broker_order_id: str = Field(..., description="Actual Groww Order ID obtained from Groww mobile app or website")
    user_verified: bool = Field(default=True, description="User attestation: verified in Groww app")
    user_broker_status: str = Field(default="ACKED", description="Groww status observed: ACKED, OPEN, FILLED, EXECUTED, CANCELLED")
    notes: Optional[str] = Field(default="", description="Optional verification notes")


class GrowwManualReconciliationResponse(BaseModel):
    """Response model after recording user manual verification."""

    success: bool
    order_reference_id: str
    broker_order_id: str
    status: str
    reconciliation_state: str
    is_broker_confirmed: bool = False
    details: Dict[str, Any] = Field(default_factory=dict)
    message: str
    timestamp_utc: str


class GrowwOrderExecutionRequest(BaseModel):
    """Request model for final execution of an approved and pre-checked Groww order.

    Requires explicit user confirmation with the exact mandatory phrase.
    """

    order_reference_id: str = Field(..., description="Persistent unique client order reference (must exist in store)")
    idempotency_key: str = Field(..., description="Unique idempotency token matching the registered intent")
    user_confirmation: bool = Field(..., description="Explicit user confirmation checkbox must be True")
    user_confirmation_text: str = Field(
        ...,
        description="Explicit confirmation token; must exactly match 'CONFIRM_BUY_NSE_CNC_LIMIT'",
    )
    authorized_by: str = Field(default="USER_EXPLICIT_CONFIRMATION", description="Audited identity of confirming party")


class GrowwOrderExecutionResponse(BaseModel):
    """Response model for real order execution workflow with safety assertions."""

    success: bool
    status: str  # e.g., EXECUTION_BLOCKED_SAFETY_LOCK, INTENT_NOT_FOUND, DUPLICATE_BLOCKED, ORDER_PLACED, UNCERTAIN_TIMEOUT
    order_reference_id: str
    broker_order_id: Optional[str] = None
    broker_order_status: Optional[str] = None
    trading_symbol: Optional[str] = None
    quantity: Optional[int] = None
    limit_price: Optional[float] = None
    estimated_total_debit: Optional[float] = None
    safety_lock_active: bool = True
    live_trading_enabled: bool = False
    reconciliation_required: bool = False
    reconciliation_state: str = "NONE"
    message: str
    timestamp_utc: str


class GrowwOrderReconciliationRequest(BaseModel):
    """Request model to query and reconcile an order reference with Groww broker."""

    order_reference_id: str = Field(..., description="Unique client order reference ID to reconcile")


class GrowwOrderReconciliationResponse(BaseModel):
    """Response model for reconciled order reference status."""

    order_reference_id: str
    status: str
    reconciliation_state: str
    broker_order_id: Optional[str] = None
    broker_status: Optional[str] = None
    details: Dict[str, Any] = Field(default_factory=dict)
    notes: str = ""
    checked_at_utc: str

