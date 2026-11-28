"""NEXTRADE AI - Schemas Package."""

from app.schemas.health import HealthResponse
from app.schemas.portfolio import (
    PositionSchema,
    PortfolioSummary,
    PortfolioDetail,
    PortfolioCreate,
)
from app.schemas.order import OrderCreate, OrderResponse
from app.schemas.trade import TradeResponse
from app.schemas.stock import StockInfo, StockUniverseResponse
from app.schemas.indicators import IndicatorData, Candle, StockHistoryResponse
from app.schemas.prediction import (
    PredictionRequest,
    PredictionResponse,
    TradingSignal,
    FeatureImportance,
)
from app.schemas.risk import (
    RiskSettingsSchema,
    RiskSettingsUpdate,
    EmergencyStopToggle,
)

__all__ = [
    "HealthResponse",
    "PositionSchema",
    "PortfolioSummary",
    "PortfolioDetail",
    "PortfolioCreate",
    "OrderCreate",
    "OrderResponse",
    "TradeResponse",
    "StockInfo",
    "StockUniverseResponse",
    "IndicatorData",
    "Candle",
    "StockHistoryResponse",
    "PredictionRequest",
    "PredictionResponse",
    "TradingSignal",
    "FeatureImportance",
    "RiskSettingsSchema",
    "RiskSettingsUpdate",
    "EmergencyStopToggle",
]
