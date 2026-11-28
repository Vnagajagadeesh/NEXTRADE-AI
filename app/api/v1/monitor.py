"""NEXTRADE AI - Live Market Signal Monitor API Router (Phase 11.5).

Exposes secure, read-only endpoints to inspect multi-strategy signals,
strategy agreement consensus, and data freshness metrics for NSE stocks.
"""

from typing import Optional, List
from fastapi import APIRouter, Query

from app.core.signals.monitor import market_signal_monitor
from app.schemas.market_monitor import MarketMonitorResponse

router = APIRouter(prefix="/monitor", tags=["Market Signal Monitor (Read-Only)"])


@router.get(
    "/signals",
    response_model=MarketMonitorResponse,
    summary="Get multi-strategy market signals",
    description="Evaluates canonical EMA, RSI+MACD, and AI strategies across watched NSE symbols.",
)
def get_market_signals(
    symbols: Optional[List[str]] = Query(
        default=None,
        description="Optional list of NSE stock symbols. If omitted, default liquid watchlist is evaluated.",
    )
):
    """Retrieve live/delayed market signal snapshots and agreement metrics."""
    return market_signal_monitor.evaluate_watchlist(symbols=symbols)


@router.get(
    "/history",
    summary="Get monitored signal history",
    description="Returns recent evaluated signal history for audit and verification.",
)
def get_signal_history(
    limit: int = Query(default=50, ge=1, le=200, description="Max history records to return")
):
    """Retrieve rolling history of evaluated signals."""
    return market_signal_monitor.get_history(limit=limit)


@router.get(
    "/status",
    summary="Get monitor connection and provider status",
    description="Returns provider name, error counters, and execution status.",
)
def get_monitor_status():
    """Retrieve monitor engine operational health."""
    return market_signal_monitor.get_status()


@router.get(
    "/overview",
    summary="Get market overview and session status",
    description="Returns NIFTY 50 index performance and current market session status.",
)
def get_market_overview():
    """Retrieve benchmark performance and market session timing."""
    return market_signal_monitor.get_market_overview()

