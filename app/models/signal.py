"""NEXTRADE AI - Signal Tracking Database Model.

Persists every generated trading signal, model metadata, execution status,
and forward outcome evaluations.
"""

from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime, Text, Index
from app.database import Base


class SignalRecord(Base):
    """Database model for recorded trading signals."""

    __tablename__ = "signal_records"

    id = Column(Integer, primary_key=True, index=True)
    signal_id = Column(String(50), unique=True, index=True, nullable=False)
    symbol = Column(String(20), index=True, nullable=False)
    generated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    strategy_name = Column(String(50), nullable=False, default="COMBINED_AI")
    model_version = Column(String(50), nullable=False, default="baseline_v1")
    signal_direction = Column(String(20), nullable=False)  # BUY, STRONG_BUY, SELL, STRONG_SELL, HOLD
    signal_strength = Column(Float, nullable=False, default=50.0)
    entry_reference_price = Column(Float, nullable=False)
    suggested_stop_loss = Column(Float, nullable=False)
    suggested_take_profit = Column(Float, nullable=False)
    risk_reward_ratio = Column(Float, nullable=False, default=2.0)
    confidence_score = Column(Float, nullable=True)
    technical_triggers = Column(Text, nullable=True)  # JSON or comma-separated string
    
    # Execution & Observation tracking
    executed = Column(Boolean, default=False, nullable=False)
    is_dry_run = Column(Boolean, default=True, nullable=False)
    data_source = Column(String(50), nullable=True, default="SYNTHETIC_MOCK")
    source_timestamp = Column(String(50), nullable=True)
    market_session_status = Column(String(50), nullable=True, default="REGULAR_OPEN")
    execution_order_id = Column(String(50), nullable=True)
    rejection_or_skip_reason = Column(String(255), nullable=True)

    # Subsequent outcome tracking
    outcome_status = Column(String(30), default="PENDING", nullable=False)  # PENDING, TARGET_REACHED, STOP_LOSS_HIT, AMBIGUOUS, EXPIRED, SKIPPED
    outcome_pnl_percent = Column(Float, nullable=True)
    slippage_and_fees_pct = Column(Float, default=0.15, nullable=False)  # Default 0.05% slippage + Indian statutory charges
    net_outcome_pnl_percent = Column(Float, nullable=True)
    is_ambiguous = Column(Boolean, default=False, nullable=False)
    bars_to_outcome = Column(Integer, nullable=True)
    evaluated_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("idx_signal_symbol_time", "symbol", "generated_at"),
        Index("idx_signal_strategy", "strategy_name"),
    )
