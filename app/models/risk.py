"""NEXTRADE AI - Risk Management Models."""

import datetime
from sqlalchemy import Column, Integer, Float, Boolean, DateTime

from app.database import Base


class RiskSetting(Base):
    """Risk configuration rules and safety switches."""

    __tablename__ = "risk_settings"

    id = Column(Integer, primary_key=True, index=True)
    max_capital_per_trade_percent = Column(Float, default=25.0, nullable=False)
    max_portfolio_drawdown_percent = Column(Float, default=10.0, nullable=False)
    daily_loss_limit_inr = Column(Float, default=200.0, nullable=False)
    emergency_stop_active = Column(Boolean, default=False, nullable=False)

    updated_at = Column(
        DateTime,
        default=datetime.datetime.utcnow,
        onupdate=datetime.datetime.utcnow,
        nullable=False,
    )
