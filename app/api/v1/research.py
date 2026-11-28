"""NEXTRADE AI - Autonomous Research & Decision Intelligence API Endpoints.

Provides RESTful access to:
1. Live Market Intelligence & Regime classification.
2. Comprehensive multi-disciplinary stock research (Fundamentals, Technicals, News).
3. Opportunity discovery scanning across eligible NSE universe.
4. Autonomous BUY / SELL / HOLD / WAIT decision engine.
5. Profit, statutory charges, and position sizing calculator.
6. Immutable recommendation audit history.
"""

from typing import Optional, List, Dict, Any
from fastapi import APIRouter, Query, HTTPException
from pydantic import BaseModel, Field

from app.core.research.market_intelligence import market_intelligence_engine
from app.core.research.stock_research import stock_research_engine
from app.core.research.decision_engine import decision_engine
from app.core.research.position_calculator import position_sizing_engine
from app.core.research.recommendation_store import recommendation_store

router = APIRouter(prefix="/research", tags=["AI Market Intelligence & Stock Research"])


class TradePlanRequest(BaseModel):
    """Request payload for calculating position sizing and statutory charges."""

    symbol: str
    entry_price: float = Field(gt=0)
    stop_loss: float = Field(gt=0)
    target_1: float = Field(gt=0)
    target_2: float = Field(gt=0)
    available_cash: Optional[float] = None
    force_quantity: Optional[int] = None


@router.get("/market-intelligence", summary="Get live NSE market regime and intelligence")
def get_market_intelligence():
    """Retrieve NIFTY 50 regime (BULLISH/BEARISH/SIDEWAYS/HIGH VOLATILITY/UNCERTAIN), sector rankings, and breadth."""
    return market_intelligence_engine.get_market_intelligence()


@router.get("/stock/{symbol}", summary="Get comprehensive research report for an NSE stock")
def get_stock_research(symbol: str):
    """Retrieve full fundamental, technical, and news analysis for an NSE equity."""
    res = stock_research_engine.research_stock(symbol)
    if res.get("status") == "INSUFFICIENT_DATA":
        raise HTTPException(status_code=404, detail=res.get("error", "Stock data not found"))
    return res


@router.get("/scan", summary="Scan NSE universe for AI opportunities")
def scan_opportunities(max_candidates: int = Query(default=15, ge=1, le=50)):
    """Run opportunity scanner across eligible universe and rank by evidence quality."""
    return decision_engine.scan_opportunities(max_candidates=max_candidates)


@router.get("/decision/{symbol}", summary="Generate BUY / SELL / HOLD / WAIT decision for a stock")
def get_stock_decision(
    symbol: str,
    record: bool = Query(default=True, description="Record in audit database"),
    existing_holding_qty: int = Query(default=0, ge=0),
):
    """Generate structured decision with entry, stop-loss, targets, and multi-factor reasoning."""
    decision = decision_engine.evaluate_stock(symbol, existing_holding_qty=existing_holding_qty)
    if record and decision.get("decision") in ("BUY", "SELL", "HOLD"):
        rec_id = recommendation_store.record_recommendation(decision)
        decision["recommendation_id"] = rec_id
    return decision


@router.post("/calculate-plan", summary="Calculate position sizing, statutory charges, and net returns")
def calculate_trade_plan(req: TradePlanRequest):
    """Calculate maximum affordable quantity under ₹500 cap, Indian regulatory charges, and net returns."""
    return position_sizing_engine.calculate_trade_plan(
        symbol=req.symbol,
        entry_price=req.entry_price,
        stop_loss=req.stop_loss,
        target_1=req.target_1,
        target_2=req.target_2,
        available_cash=req.available_cash,
        force_quantity=req.force_quantity,
    )


@router.get("/history", summary="Get auditable recommendation history")
def get_recommendation_history(
    limit: int = Query(default=50, ge=1, le=200),
    symbol: Optional[str] = None,
):
    """Retrieve immutable audit log of past recommendations."""
    return recommendation_store.get_history(limit=limit, symbol=symbol)
