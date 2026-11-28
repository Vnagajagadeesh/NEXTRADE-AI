"""NEXTRADE AI - Order Schemas."""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field, ConfigDict
from app.models.order import OrderSide, OrderType, OrderStatus


class OrderCreate(BaseModel):
    """Request model for submitting a simulated paper order."""

    portfolio_id: Optional[int] = Field(default=None, description="Target portfolio ID (uses primary if None)")
    symbol: str = Field(..., min_length=2, max_length=20, description="NSE ticker symbol e.g., 'RELIANCE.NS' or 'RELIANCE'")
    side: OrderSide = Field(..., description="BUY or SELL")
    order_type: OrderType = Field(default=OrderType.MARKET, description="MARKET or LIMIT")
    quantity: int = Field(..., gt=0, description="Number of shares to trade")
    price: Optional[float] = Field(default=None, gt=0, description="Limit price, or market price preview")
    client_order_id: Optional[str] = Field(default=None, max_length=64, description="Unique client token for idempotency")


class OrderResponse(BaseModel):
    """Response model for broker orders."""

    id: int = 1
    order_id: str
    portfolio_id: int = 1
    symbol: str
    side: str
    order_type: str
    quantity: int
    price: float
    execution_price: float = 0.0
    status: str
    rejection_reason: Optional[str] = None
    is_paper: bool = False
    source: str = "GROWW_BROKER"
    client_order_id: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
