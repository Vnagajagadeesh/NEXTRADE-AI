"""NEXTRADE AI - Stock and Universe Schemas."""

from typing import List, Optional
from pydantic import BaseModel, Field


class StockInfo(BaseModel):
    """Individual stock metadata."""

    symbol: str = Field(..., description="Yahoo/NSE symbol e.g., RELIANCE.NS")
    ticker: str = Field(..., description="Clean ticker e.g., RELIANCE")
    name: str = Field(..., description="Company name")
    sector: str = Field(..., description="Industry sector")
    category: str = Field("NIFTY50", description="Category: NIFTY50, SMALLCAP, WATCHLIST")
    exchange: str = Field("NSE", description="Stock exchange")
    market_cap_category: str = Field("Large Cap", description="Large Cap, Mid Cap, Small Cap")


class StockUniverseResponse(BaseModel):
    """Response containing universe listing."""

    total: int
    category: str
    stocks: List[StockInfo]
