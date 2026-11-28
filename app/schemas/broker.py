"""NEXTRADE AI - Broker Integration Schemas (Phase 11.1.1 - READ-ONLY).
"""

from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field


class GrowwUserProfile(BaseModel):
    """Official Groww user profile payload attributes."""

    vendor_user_id: Optional[str] = None
    ucc: Optional[str] = None
    nse_enabled: Optional[bool] = None
    bse_enabled: Optional[bool] = None
    ddpi_enabled: Optional[bool] = None
    active_segments: List[str] = Field(default_factory=list)


class GrowwConnectionStatusResponse(BaseModel):
    """Safe status of Groww broker integration with zero credential exposure."""

    broker: str = "GROWW"
    integration_mode: str = "READ_ONLY"
    sdk_available: bool
    is_configured: bool
    api_key_configured: bool
    api_secret_configured: bool
    masked_api_key: Optional[str] = None
    is_authenticated: bool
    token_status: str
    token_created_at: Optional[str] = None
    token_expires_at: Optional[str] = None
    last_successful_auth: Optional[str] = None
    last_successful_portfolio_read: Optional[str] = None
    last_error: Optional[str] = None
    read_only_enforced: bool = True
    order_placement_supported: bool = False
    live_trading_active: bool = False


class GrowwConnectionTestResponse(BaseModel):
    """Result of active connection test against Groww Trading API."""

    connected: bool
    status: str
    broker: str = "GROWW"
    read_only: bool = True
    user_name: Optional[str] = None
    user_profile: Optional[GrowwUserProfile] = None
    message: str
    token_created_at: Optional[str] = None
    token_expires_at: Optional[str] = None
    tested_at_utc: str


class GrowwProfileResponse(BaseModel):
    """User profile data retrieved from Groww."""

    success: bool
    status: str
    source: str = "GROWW_BROKER_API"
    is_live: bool
    retrieved_at_utc: Optional[str] = None
    message: Optional[str] = None
    data: Optional[GrowwUserProfile] = None


class GrowwHoldingsResponse(BaseModel):
    """Demat holdings retrieved from Groww."""

    success: bool
    status: str
    source: str = "GROWW_BROKER_API"
    is_live: bool
    retrieved_at_utc: Optional[str] = None
    count: int = 0
    message: Optional[str] = None
    holdings: List[Dict[str, Any]] = Field(default_factory=list)


class GrowwPositionsResponse(BaseModel):
    """Trading positions retrieved from Groww."""

    success: bool
    status: str
    source: str = "GROWW_BROKER_API"
    is_live: bool
    retrieved_at_utc: Optional[str] = None
    count: int = 0
    message: Optional[str] = None
    positions: List[Dict[str, Any]] = Field(default_factory=list)


class GrowwMarginResponse(BaseModel):
    """Available margin details from Groww."""

    success: bool
    status: str
    clear_cash: Optional[float] = None
    raw_margin_details: Optional[Dict[str, Any]] = None
    retrieved_at_utc: Optional[str] = None
    message: Optional[str] = None


class GrowwQuoteData(BaseModel):
    """Normalized live market quote data from Groww."""

    last_price: Optional[float] = None
    previous_close: Optional[float] = None
    day_open: Optional[float] = None
    day_high: Optional[float] = None
    day_low: Optional[float] = None
    volume: Optional[int] = None
    day_change: Optional[float] = None
    day_change_perc: Optional[float] = None
    raw: Dict[str, Any] = Field(default_factory=dict)


class GrowwQuoteResponse(BaseModel):
    """Response model for live market quote query."""

    success: bool
    status: str
    access_category: str
    market_session: Optional[str] = None
    source: str = "GROWW_BROKER_API"
    is_live: bool
    trading_symbol: str
    exchange: str = "NSE"
    segment: str = "CASH"
    latency_ms: Optional[float] = None
    retrieved_at_utc: Optional[str] = None
    quote_timestamp: Optional[str] = None
    message: Optional[str] = None
    data: Optional[GrowwQuoteData] = None
