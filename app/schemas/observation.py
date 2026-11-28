"""NEXTRADE AI - 20-Trading-Day Observation Pydantic Schemas."""

from datetime import date, datetime
from typing import Optional, Dict, Any, List
from pydantic import BaseModel, Field


class DailyObservationSnapshotResponse(BaseModel):
    id: int
    snapshot_date: date
    trading_day_number: int
    is_valid_trading_day: bool
    session_status: str
    feed_provider: str
    is_synthetic: bool
    signals_generated_count: int
    dry_run_count: int
    executed_orders_count: int
    outcomes_resolved_count: int
    targets_hit_count: int
    stops_hit_count: int
    ambiguous_count: int
    daily_gross_pnl: float
    daily_fees: float
    daily_net_pnl: float
    outage_warning: Optional[str] = None
    notes: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


class ObservationProgressResponse(BaseModel):
    target_trading_days: int = 20
    trading_days_completed: int
    progress_percent: float
    is_completed: bool
    valid_observation_days: int
    synthetic_or_invalid_days: int
    observation_start_date: str
    current_date: str
    feed_provenance: Dict[str, Any]
    signal_statistics: Dict[str, Any]
    expectancy_metrics: Dict[str, Any]
    compliance_and_safety: Dict[str, Any]
    disclaimer: str
