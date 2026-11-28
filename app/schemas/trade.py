"""NEXTRADE AI - Trade Schemas."""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict
from app.models.order import OrderSide


class TradeResponse(BaseModel):
    """Executed trade response schema."""

    id: int = 1
    trade_id: str
    order_id: Optional[str] = None
    portfolio_id: int = 1
    symbol: str
    side: str
    quantity: int
    price: float
    gross_amount: float
    brokerage: float = 0.0
    stt: float = 0.0
    exchange_charges: float = 0.0
    gst: float = 0.0
    stamp_duty: float = 0.0
    sebi_charges: float = 0.0
    total_charges: float = 0.0
    net_amount: float
    realized_pnl: float = 0.0
    is_paper: bool = False
    source: str = "GROWW_BROKER"
    broker_order_id: Optional[str] = None
    broker_status: Optional[str] = None
    executed_at: datetime

    model_config = ConfigDict(from_attributes=True)
