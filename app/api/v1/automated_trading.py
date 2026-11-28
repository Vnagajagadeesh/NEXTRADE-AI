"""NEXTRADE AI - Automated Trading Guard API Endpoints.

Automated/unattended trading is strictly disabled in Real Money mode.
All real-money orders require explicit manual confirmation.
"""

from typing import Optional, List
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter(prefix="/automated-trading", tags=["Automated Trading Guard"])


class AutomatedTradingToggleRequest(BaseModel):
    enabled: bool
    dry_run: Optional[bool] = None


class RunCycleRequest(BaseModel):
    symbols: Optional[List[str]] = None
    force_run: bool = False


@router.get("/status")
def get_automated_trading_status():
    """Operational status confirming automated trading is strictly prohibited."""
    return {
        "automated_mode_enabled": False,
        "dry_run_mode": False,
        "is_cycle_running": False,
        "active_strategy": "MANUAL_CONFIRMED_CNC",
        "safety_mode": "REAL_TRADING_MANUAL_CONFIRMATION_ONLY",
        "message": "Automated and unattended live trading is permanently disabled. Manual confirmation required for every trade.",
    }


@router.post("/toggle")
def toggle_automated_trading(req: AutomatedTradingToggleRequest):
    """Attempting to enable unattended automated trading is rejected."""
    if req.enabled:
        raise HTTPException(
            status_code=400,
            detail="Automated/unattended live execution is strictly prohibited. Every real Groww order requires explicit manual confirmation.",
        )
    return get_automated_trading_status()


@router.post("/run-cycle")
def trigger_automated_cycle(req: RunCycleRequest):
    """Automated cycle trigger is rejected."""
    raise HTTPException(
        status_code=400,
        detail="Automated execution cycles are disabled. Use the official Groww Order Preview and Manual Execution workflow.",
    )
