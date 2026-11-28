"""NEXTRADE AI - Portfolio Schemas."""

from datetime import datetime, timezone
from typing import List, Optional
from pydantic import BaseModel, Field, ConfigDict


class PositionSchema(BaseModel):
    """Stock position schema."""

    id: int
    symbol: str
    exchange: str
    quantity: int
    average_price: float
    current_price: float
    unrealized_pnl: float
    realized_pnl: float
    market_value: float
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PortfolioSummary(BaseModel):
    """Real Groww broker portfolio valuation and summary."""

    id: int = 1
    name: str = "Groww Live Demat Portfolio"
    currency: str = "INR"
    initial_capital: float = 0.0
    cash_balance: Optional[float] = None
    funds_status: str = "UNKNOWN"
    funds_retrieved_at: Optional[str] = None
    broker_status: Optional[str] = None
    invested_capital: float = 0.0
    current_portfolio_value: float = 0.0
    total_unrealized_pnl: float = 0.0
    total_realized_pnl: float = 0.0
    total_pnl: float = 0.0
    total_return_percent: float = 0.0
    positions_count: int = 0
    is_paper: bool = False
    is_live: bool = True
    broker: str = "GROWW"
    error: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class PortfolioDetail(PortfolioSummary):
    """Detailed portfolio representation including positions."""

    positions: List[PositionSchema] = []


class PortfolioCreate(BaseModel):
    """Create a new paper trading portfolio."""

    name: str = Field(default="Paper Portfolio", max_length=100)
    initial_capital: float = Field(default=1000.0, ge=100.0, le=10000000.0)
