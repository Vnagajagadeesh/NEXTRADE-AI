"""NEXTRADE AI - Market Data API Endpoints."""

from typing import Dict, Any
from fastapi import APIRouter, HTTPException, Query

from app.core.market_data import get_market_data_provider
from app.core.market_data.session import MarketSessionManager
from app.schemas.indicators import StockHistoryResponse, Candle

router = APIRouter(tags=["Market Data"])


@router.get("/market-data/quote/{symbol}")
def get_quote(symbol: str) -> Dict[str, Any]:
    """Retrieve current market quote with safety label and disclaimer."""
    provider = get_market_data_provider()
    try:
        quote = provider.get_market_quote(symbol)
        return quote
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to fetch market quote: {str(e)}")


@router.get("/market-data/history/{symbol}", response_model=StockHistoryResponse)
def get_historical_candles(
    symbol: str,
    period: str = Query("1mo", description="Historical duration e.g. 1mo, 3mo, 1y"),
    interval: str = Query("1d", description="Bar interval e.g. 1d, 1h"),
):
    """Retrieve OHLCV candlestick series for charts and analysis."""
    provider = get_market_data_provider()
    try:
        df = provider.get_historical_data(symbol, period=period, interval=interval)
        if df.empty:
            raise HTTPException(status_code=404, detail=f"No historical data found for {symbol}")

        candles = []
        for idx, row in df.iterrows():
            candles.append(
                Candle(
                    timestamp=str(idx),
                    open=round(float(row["Open"]), 2),
                    high=round(float(row["High"]), 2),
                    low=round(float(row["Low"]), 2),
                    close=round(float(row["Close"]), 2),
                    volume=int(row["Volume"]),
                )
            )

        is_mock = getattr(provider, "_seed", None) is not None
        disclaimer = (
            "Simulated offline data"
            if is_mock
            else "Delayed market data (15 min) for educational paper trading."
        )

        return StockHistoryResponse(
            symbol=symbol,
            period=period,
            interval=interval,
            source=type(provider).__name__,
            is_simulated=is_mock,
            disclaimer=disclaimer,
            candles=candles,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to retrieve history: {str(e)}")


@router.get("/market-data/session")
def get_market_session() -> Dict[str, Any]:
    """Check current NSE market trading session status, hours, and timezone."""
    return MarketSessionManager.get_market_session_status()


@router.get("/market-data/feed-health")
def get_market_feed_health() -> Dict[str, Any]:
    """Retrieve operational diagnostics and transparent feed provenance."""
    provider = get_market_data_provider()
    return provider.get_feed_health()

