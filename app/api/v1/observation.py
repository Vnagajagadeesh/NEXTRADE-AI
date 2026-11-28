"""NEXTRADE AI - 20-Trading-Day Strategy Validation API Endpoints.

Provides endpoints for tracking, snapshots, and conservative forward-observation
evaluation of the 20-trading-day observation period.
"""

from typing import List, Optional
from datetime import date
from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.observation import DailyObservationSnapshot
from app.schemas.observation import (
    DailyObservationSnapshotResponse,
    ObservationProgressResponse,
)
from app.core.analytics.observation_framework import ObservationFramework
from app.core.signals.generator import SignalGenerator

router = APIRouter(prefix="/observation", tags=["Phase 7 Observation Framework"])


@router.get("/progress", response_model=ObservationProgressResponse)
def get_observation_progress(db: Session = Depends(get_db)):
    """Retrieve official 20-trading-day validation progress, expectancy, and telemetry."""
    return ObservationFramework.get_progress_summary(db)


@router.get("/snapshots", response_model=List[DailyObservationSnapshotResponse])
def get_daily_snapshots(
    limit: int = Query(30, ge=1, le=100, description="Max snapshots to return"),
    db: Session = Depends(get_db),
):
    """Retrieve historical daily observation snapshots."""
    snapshots = (
        db.query(DailyObservationSnapshot)
        .order_by(DailyObservationSnapshot.snapshot_date.desc())
        .limit(limit)
        .all()
    )
    return snapshots


@router.post("/snapshot-today", response_model=DailyObservationSnapshotResponse)
def record_snapshot_today(
    notes: Optional[str] = Query(None, description="Optional operational notes"),
    db: Session = Depends(get_db),
):
    """Capture or update today's daily observation snapshot."""
    return ObservationFramework.record_daily_snapshot(db, notes=notes)


@router.post("/evaluate-outcomes")
def evaluate_pending_outcomes(
    symbol: Optional[str] = Query(None, description="Optional symbol filter"),
    db: Session = Depends(get_db),
):
    """Run conservative outcome evaluation across active signals."""
    return SignalGenerator.evaluate_signal_outcomes(db, symbol=symbol)
