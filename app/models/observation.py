"""NEXTRADE AI - 20-Trading-Day Observation Database Models.

Stores daily operational snapshots and forward-observation telemetry for the
controlled 20-trading-day strategy validation framework.
"""

from datetime import datetime, date, timezone
from sqlalchemy import Column, Integer, String, Float, Boolean, Date, DateTime, Text, Index
from app.database import Base


class DailyObservationSnapshot(Base):
    """Daily audit record for 20-trading-day observation tracking."""

    __tablename__ = "daily_observation_snapshots"

    id = Column(Integer, primary_key=True, index=True)
    snapshot_date = Column(Date, unique=True, index=True, nullable=False)
    trading_day_number = Column(Integer, nullable=False, default=1)  # 1 to 20+
    is_valid_trading_day = Column(Boolean, default=True, nullable=False)  # False if weekend, holiday, or synthetic
    session_status = Column(String(50), nullable=False, default="REGULAR_OPEN")
    feed_provider = Column(String(50), nullable=False, default="YFinanceAdapter")
    is_synthetic = Column(Boolean, default=False, nullable=False)
    
    # Signal and order activity
    signals_generated_count = Column(Integer, default=0, nullable=False)
    dry_run_count = Column(Integer, default=0, nullable=False)
    executed_orders_count = Column(Integer, default=0, nullable=False)
    outcomes_resolved_count = Column(Integer, default=0, nullable=False)
    targets_hit_count = Column(Integer, default=0, nullable=False)
    stops_hit_count = Column(Integer, default=0, nullable=False)
    ambiguous_count = Column(Integer, default=0, nullable=False)
    
    # Financial metrics for the day
    daily_gross_pnl = Column(Float, default=0.0, nullable=False)
    daily_fees = Column(Float, default=0.0, nullable=False)
    daily_net_pnl = Column(Float, default=0.0, nullable=False)
    
    # Diagnostics & Warnings
    outage_warning = Column(String(255), nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    __table_args__ = (
        Index("idx_snapshot_date", "snapshot_date"),
        Index("idx_snapshot_trading_day", "trading_day_number"),
    )
