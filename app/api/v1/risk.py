"""NEXTRADE AI - Risk Management API Endpoints."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.risk import RiskSettingsSchema, RiskSettingsUpdate, EmergencyStopToggle
from app.core.risk.manager import RiskManager

router = APIRouter(tags=["Risk Management"])


@router.get("/risk/settings", response_model=RiskSettingsSchema)
def get_risk_settings(db: Session = Depends(get_db)):
    """Get active risk management settings and safety status."""
    settings = RiskManager.get_or_create_settings(db)
    return settings


@router.put("/risk/settings", response_model=RiskSettingsSchema)
def update_risk_settings(payload: RiskSettingsUpdate, db: Session = Depends(get_db)):
    """Update risk limits (max allocation per trade, drawdown limit, daily loss limit)."""
    settings = RiskManager.get_or_create_settings(db)
    settings.max_capital_per_trade_percent = payload.max_capital_per_trade_percent
    settings.max_portfolio_drawdown_percent = payload.max_portfolio_drawdown_percent
    settings.daily_loss_limit_inr = payload.daily_loss_limit_inr
    db.commit()
    db.refresh(settings)
    return settings


@router.post("/risk/emergency-stop", response_model=RiskSettingsSchema)
def toggle_emergency_stop(toggle: EmergencyStopToggle, db: Session = Depends(get_db)):
    """Emergency halt switch. When active, all simulated paper order execution is blocked immediately."""
    settings = RiskManager.get_or_create_settings(db)
    settings.emergency_stop_active = toggle.active
    db.commit()
    db.refresh(settings)
    return settings
