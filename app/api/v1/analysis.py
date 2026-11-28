"""NEXTRADE AI - Technical Analysis API Endpoint."""

from fastapi import APIRouter, HTTPException
from app.core.market_data import get_market_data_provider
from app.core.indicators.technical import TechnicalIndicators
from app.schemas.indicators import IndicatorData

router = APIRouter(tags=["Technical Analysis"])


@router.get("/analysis/{symbol}", response_model=IndicatorData)
def get_technical_analysis(symbol: str):
    """Calculate comprehensive technical indicators (SMA, EMA, RSI, MACD, BB, ATR, VWAP)."""
    provider = get_market_data_provider()
    try:
        hist = provider.get_historical_data(symbol, period="3mo", interval="1d")
        if hist.empty or len(hist) < 5:
            raise HTTPException(status_code=404, detail=f"Insufficient history to compute indicators for {symbol}")

        indicators = TechnicalIndicators.compute_all_indicators(hist, symbol=symbol)
        return IndicatorData(**indicators)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Technical indicator error: {str(e)}")
