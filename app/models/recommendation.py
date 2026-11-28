"""NEXTRADE AI - Recommendation Audit Log Model.

Maintains an immutable, auditable history of all AI recommendations.
Never rewrites past entries with future data.
"""

from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, Float, DateTime, Text, Boolean
from app.database import Base


class RecommendationRecord(Base):
    """Database model for an auditable trading recommendation."""

    __tablename__ = "recommendation_audit_records"

    id = Column(Integer, primary_key=True, index=True)
    recommendation_id = Column(String(64), unique=True, index=True, nullable=False)
    symbol = Column(String(32), index=True, nullable=False)
    company_name = Column(String(128), nullable=False)
    decision = Column(String(16), nullable=False)  # BUY, SELL, HOLD, WAIT
    composite_score = Column(Float, nullable=False)
    market_regime = Column(String(32), nullable=False)
    market_price = Column(Float, nullable=True)
    entry_price = Column(Float, nullable=True)
    stop_loss = Column(Float, nullable=True)
    target_1 = Column(Float, nullable=True)
    target_2 = Column(Float, nullable=True)
    risk_reward_ratio = Column(Float, nullable=True)
    decision_reason = Column(Text, nullable=False)
    technical_reasoning = Column(Text, nullable=True)
    fundamental_reasoning = Column(Text, nullable=True)
    invalidating_conditions = Column(Text, nullable=True)
    recommendation_expiry_date = Column(String(32), nullable=True)
    price_source = Column(String(64), nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
