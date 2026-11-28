"""NEXTRADE AI - Technical Indicators & Analysis Schemas."""

from typing import Dict, Any, List, Optional
from pydantic import BaseModel, Field


class IndicatorData(BaseModel):
    """Calculated technical indicator values."""

    symbol: str
    timestamp: str
    latest_close: float
    sma_20: Optional[float] = None
    sma_50: Optional[float] = None
    sma_200: Optional[float] = None
    ema_12: Optional[float] = None
    ema_26: Optional[float] = None
    rsi_14: Optional[float] = None
    macd: Optional[float] = None
    macd_signal: Optional[float] = None
    macd_histogram: Optional[float] = None
    bollinger_upper: Optional[float] = None
    bollinger_middle: Optional[float] = None
    bollinger_lower: Optional[float] = None
    atr_14: Optional[float] = None
    vwap: Optional[float] = None
    trend_sentiment: str = Field("NEUTRAL", description="BULLISH, BEARISH, or NEUTRAL")


class Candle(BaseModel):
    """OHLCV candlestick data point."""

    timestamp: str
    open: float
    high: float
    low: float
    close: float
    volume: int


class StockHistoryResponse(BaseModel):
    """Historical market data response."""

    symbol: str
    period: str
    interval: str
    source: str
    is_simulated: bool = False
    disclaimer: str
    candles: List[Candle]
