"""NEXTRADE AI - Performance Analytics & Reporting API Endpoints."""

from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.core.analytics.performance import PerformanceAnalyticsCalculator
from app.core.analytics.strategy_comparator import StrategyComparator
from app.core.analytics.daily_report import DailyReportGenerator
from app.core.analytics.observation_manager import ObservationManager

router = APIRouter(prefix="/performance", tags=["Performance & Monitoring"])


@router.get("/extended")
def get_extended_performance(db: Session = Depends(get_db)):
    """Retrieve institutional risk-adjusted performance metrics."""
    return PerformanceAnalyticsCalculator.calculate_extended_metrics(db)


@router.get("/strategy-comparison")
def get_strategy_comparison(
    symbol: str = Query("RELIANCE.NS", description="Symbol to benchmark"),
    period: str = Query("1y", description="Historical period for benchmark"),
):
    """Run standardized 4-way strategy comparison against Buy-and-Hold."""
    return StrategyComparator.compare_strategies(symbol=symbol, period=period)


@router.get("/daily-report")
def get_daily_monitoring_report(db: Session = Depends(get_db)):
    """Retrieve daily paper trading audit and monitoring report."""
    return DailyReportGenerator.generate_daily_report(db)


@router.get("/observation-status")
def get_observation_status(db: Session = Depends(get_db)):
    """Retrieve real-market paper-trading observation telemetry."""
    return ObservationManager.get_observation_summary(db)

