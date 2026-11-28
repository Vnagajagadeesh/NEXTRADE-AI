"""NEXTRADE AI - Risk Management Schemas."""

from datetime import datetime
from pydantic import BaseModel, Field, ConfigDict


class RiskSettingsSchema(BaseModel):
    """Risk configuration rules."""

    id: int = 1
    max_capital_per_trade_percent: float = Field(25.0, ge=1.0, le=100.0)
    max_portfolio_drawdown_percent: float = Field(10.0, ge=1.0, le=50.0)
    daily_loss_limit_inr: float = Field(200.0, ge=10.0, le=1000000.0)
    emergency_stop_active: bool = False
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class RiskSettingsUpdate(BaseModel):
    """Update risk limits."""

    max_capital_per_trade_percent: float = Field(..., ge=1.0, le=100.0)
    max_portfolio_drawdown_percent: float = Field(..., ge=1.0, le=50.0)
    daily_loss_limit_inr: float = Field(..., ge=10.0, le=1000000.0)


class EmergencyStopToggle(BaseModel):
    """Toggle switch for emergency stop."""

    active: bool = Field(..., description="True to halt simulated order execution")
    reason: str = Field(default="Manual emergency intervention", max_length=200)
