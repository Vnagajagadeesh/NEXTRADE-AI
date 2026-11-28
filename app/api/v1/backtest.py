"""NEXTRADE AI - Historical Backtest API Endpoints."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from app.schemas.backtest import BacktestRequest, BacktestResponse
from app.core.backtest.engine import HistoricalBacktestEngine
from app.core.backtest.walk_forward_engine import WalkForwardEngine
from app.core.market_data import get_market_data_provider

router = APIRouter(tags=["Historical Backtesting"])


class WalkForwardRequest(BaseModel):
    symbol: str = Field(default="TATASTEEL", description="NSE stock symbol")
    period: str = Field(default="1y", description="Historical period e.g. 6mo, 1y, 2y")
    train_window: int = Field(default=60, ge=30, le=250)
    test_window: int = Field(default=20, ge=10, le=100)


@router.post("/backtest/run", response_model=BacktestResponse)
def run_strategy_backtest(req: BacktestRequest):
    """Execute historical strategy backtest with slippage and Indian statutory charges."""
    try:
        response = HistoricalBacktestEngine.run_backtest(req)
        return response
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Backtesting engine error: {str(e)}")


@router.post("/backtest/walk-forward")
def run_walk_forward_evaluation(req: WalkForwardRequest):
    """Execute rigorous rolling walk-forward out-of-sample profitability validation."""
    provider = get_market_data_provider()
    try:
        symbol = req.symbol.strip().upper()
        if not symbol.endswith(".NS") and not symbol.startswith("^"):
            symbol = f"{symbol}.NS"
        df = provider.get_historical_data(symbol, period=req.period, interval="1d")
        if df.empty or len(df) < (req.train_window + req.test_window):
            raise HTTPException(
                status_code=400,
                detail=f"Insufficient history ({len(df)} bars) for walk-forward evaluation. Minimum {req.train_window + req.test_window} required.",
            )
        benchmark_df = provider.get_historical_data("^NSEI", period=req.period, interval="1d")
        res = WalkForwardEngine.evaluate_walk_forward(
            symbol=req.symbol,
            df=df,
            benchmark_df=benchmark_df,
            train_window=req.train_window,
            test_window=req.test_window,
        )
        return res
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Walk-forward engine error: {str(e)}")

