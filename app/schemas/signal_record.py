"""NEXTRADE AI - Signal Tracking Schemas."""

from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, Field


class SignalRecordResponse(BaseModel):
    """Pydantic model for persisted signal records."""

    id: int
    signal_id: str
    symbol: str
    generated_at: datetime
    strategy_name: str
    model_version: str
    signal_direction: str
    signal_strength: float
    entry_reference_price: float
    suggested_stop_loss: float
    suggested_take_profit: float
    risk_reward_ratio: float
    confidence_score: Optional[float] = None
    technical_triggers: Optional[str] = None
    executed: bool
    is_dry_run: bool = True
    data_source: Optional[str] = None
    market_session_status: Optional[str] = None
    execution_order_id: Optional[str] = None
    rejection_or_skip_reason: Optional[str] = None
    outcome_status: str
    outcome_pnl_percent: Optional[float] = None
    evaluated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class SignalOutcomeEvaluationResponse(BaseModel):
    """Response after evaluating pending signal outcomes."""

    evaluated_signals_count: int
    targets_reached_count: int
    stop_losses_hit_count: int
    still_pending_count: int
    message: str
