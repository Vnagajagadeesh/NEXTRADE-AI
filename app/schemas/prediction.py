"""NEXTRADE AI - AI Prediction & Signal Schemas."""

from datetime import datetime
from typing import Dict, Any, List, Optional
from pydantic import BaseModel, Field


class PredictionRequest(BaseModel):
    """Request for stock directional prediction."""

    symbol: str = Field(..., description="Stock symbol e.g., 'TCS.NS'")
    horizon_days: int = Field(5, ge=1, le=30, description="Prediction horizon in trading days")


class FeatureImportance(BaseModel):
    """Feature weight or importance metric."""

    feature_name: str
    importance: float


class PredictionResponse(BaseModel):
    """Machine learning prediction output with clear empirical caveats."""

    symbol: str
    horizon_days: int
    predicted_direction: str = Field(..., description="UP, DOWN, or SIDEWAYS")
    confidence_score: float = Field(..., ge=0.0, le=1.0, description="Calibrated confidence")
    expected_change_percent: float = Field(..., description="Estimated percentage price change")
    model_name: str = Field("XGBoost Baseline Ensemble", description="Model architecture")
    training_sample_count: int
    features_used: List[str]
    feature_importance: List[FeatureImportance]
    evidence_statement: str = Field(
        ...,
        description="Measured backtest context - no claims of guaranteed profitability.",
    )
    is_paper_only: bool = True
    generated_at: datetime = Field(default_factory=datetime.utcnow)


class TradingSignal(BaseModel):
    """Quantitative trading signal."""

    symbol: str
    signal_type: str = Field(..., description="STRONG_BUY, BUY, HOLD, SELL, STRONG_SELL")
    signal_strength: float = Field(..., ge=0.0, le=100.0)
    suggested_entry_price: float
    suggested_stop_loss: float
    suggested_take_profit: float
    risk_reward_ratio: float
    technical_triggers: List[str]
    ai_confidence: float
    rationale: str
    timestamp: datetime = Field(default_factory=datetime.utcnow)
