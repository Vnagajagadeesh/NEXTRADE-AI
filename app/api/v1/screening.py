"""NEXTRADE AI - Stock Screener API Endpoint."""

from typing import List, Dict, Any, Optional
from fastapi import APIRouter, Query
from app.core.screening.screener import StockScreener

router = APIRouter(tags=["Stock Screener"])


@router.get("/screening/screen")
def screen_stocks(
    universe: str = Query("ALL", description="NIFTY50, SMALLCAP, or ALL"),
    min_rsi: Optional[float] = Query(None, ge=0, le=100),
    max_rsi: Optional[float] = Query(None, ge=0, le=100),
    above_sma20: Optional[bool] = Query(None),
    above_sma50: Optional[bool] = Query(None),
    bullish_macd: Optional[bool] = Query(None),
    sector: Optional[str] = Query(None),
    limit: int = Query(20, ge=1, le=50),
) -> List[Dict[str, Any]]:
    """Screen stocks based on multi-factor quantitative filters."""
    return StockScreener.screen_stocks(
        universe=universe,
        min_rsi=min_rsi,
        max_rsi=max_rsi,
        above_sma20=above_sma20,
        above_sma50=above_sma50,
        bullish_macd=bullish_macd,
        sector=sector,
        limit=limit,
    )
