"""NEXTRADE AI - Trading Signals API Endpoint."""

from typing import List, Optional
from fastapi import APIRouter, HTTPException, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.core.signals.generator import SignalGenerator
from app.schemas.prediction import TradingSignal
from app.schemas.signal_record import SignalRecordResponse, SignalOutcomeEvaluationResponse
from app.models.signal import SignalRecord

router = APIRouter(tags=["Trading Signals"])
signal_generator = SignalGenerator()


@router.get("/signals/history", response_model=List[SignalRecordResponse])
def get_signal_history(
    symbol: Optional[str] = Query(None, description="Filter by symbol"),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    """Retrieve persisted signal history with execution status and outcome tracking."""
    query = db.query(SignalRecord).order_by(SignalRecord.generated_at.desc())
    if symbol:
        sym = symbol.strip().upper()
        if not sym.endswith(".NS") and not sym.endswith(".BO"):
            sym = f"{sym}.NS"
        query = query.filter(SignalRecord.symbol == sym)
    return query.limit(limit).all()


@router.post("/signals/evaluate-outcomes", response_model=SignalOutcomeEvaluationResponse)
def evaluate_signal_outcomes(db: Session = Depends(get_db)):
    """Evaluate pending signal outcomes against current market prices."""
    res = SignalGenerator.evaluate_signal_outcomes(db)
    return res


@router.get("/signals/{symbol}", response_model=TradingSignal)
def get_trading_signal(
    symbol: str,
    strategy: str = Query("COMBINED_AI", description="Strategy: COMBINED_AI, TECHNICAL_MOMENTUM, ML_DIRECTIONAL"),
):
    """Generate quantitative buy/sell signal with target entry, stop loss, and risk-reward ratio."""
    try:
        signal = signal_generator.generate_signal(symbol, strategy=strategy)
        return signal
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Signal generation error: {str(e)}")
