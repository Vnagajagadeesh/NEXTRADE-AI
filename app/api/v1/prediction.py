"""NEXTRADE AI - AI Prediction API Endpoint."""

import json
from pathlib import Path
from typing import Dict, Any, List
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.core.market_data import get_market_data_provider
from app.core.prediction.baseline_model import BaselineAIModel
from app.core.prediction.ml_pipeline import MLTrainingPipeline
from app.schemas.prediction import PredictionRequest, PredictionResponse

router = APIRouter(tags=["AI Predictions"])
ai_model_instance = BaselineAIModel()


class TrainModelRequest(BaseModel):
    symbol: str = Field(default="RELIANCE.NS", description="NSE Stock Symbol")
    model_type: str = Field(default="random_forest", description="logistic_regression, random_forest, or xgboost")
    horizon_days: int = Field(default=5, ge=1, le=30)
    period: str = Field(default="1y", description="Historical training period e.g. 6mo, 1y")


@router.post("/predictions/predict", response_model=PredictionResponse)
def get_prediction(req: PredictionRequest):
    """Generate probabilistic directional forecast with transparent feature importance and backtest evidence."""
    provider = get_market_data_provider()
    try:
        hist = provider.get_historical_data(req.symbol, period="6mo", interval="1d")
        if hist.empty or len(hist) < 25:
            raise HTTPException(
                status_code=400,
                detail=f"Insufficient historical bars ({len(hist)}) for ML model. Minimum 25 required.",
            )

        res = ai_model_instance.predict_direction(
            symbol=req.symbol,
            df=hist,
            horizon_days=req.horizon_days,
        )
        return PredictionResponse(**res)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Prediction error: {str(e)}")


@router.post("/predictions/train-model")
def train_model(req: TrainModelRequest) -> Dict[str, Any]:
    """Train a reproducible ML directional model with chronological splits and probability calibration."""
    provider = get_market_data_provider()
    try:
        df = provider.get_historical_data(req.symbol, period=req.period, interval="1d")
        if df.empty or len(df) < 30:
            raise HTTPException(
                status_code=400,
                detail=f"Insufficient historical data ({len(df)} bars) for training. Minimum 30 required.",
            )

        result = MLTrainingPipeline.train_and_evaluate_model(
            symbol=req.symbol,
            df=df,
            model_type=req.model_type,
            horizon_days=req.horizon_days,
        )
        return result
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Model training error: {str(e)}")


@router.get("/predictions/models")
def list_trained_models() -> List[Dict[str, Any]]:
    """List versioned models and their validation metadata."""
    models_dir = Path("data/models")
    if not models_dir.exists():
        return []

    results = []
    for f in models_dir.glob("*_metadata.json"):
        try:
            with open(f, "r", encoding="utf-8") as meta_f:
                results.append(json.load(meta_f))
        except Exception:
            continue
    return results


class AdvancedOpportunityRequest(BaseModel):
    symbol: str = Field(default="TATASTEEL", description="NSE Stock Symbol")
    period: str = Field(default="6mo", description="Historical lookback period")
    run_ml_ensemble: bool = Field(default=True, description="Whether to invoke multi-model AI ensemble")


@router.post("/predictions/advanced-opportunity")
def get_advanced_opportunity(req: AdvancedOpportunityRequest) -> Dict[str, Any]:
    """Execute Strategy Ensemble Controller: regime, strategy consensus, calibrated AI models, and net expectancy."""
    from app.core.strategy.ensemble_controller import StrategyEnsembleController

    provider = get_market_data_provider()
    try:
        symbol = req.symbol.strip().upper()
        if not symbol.endswith(".NS") and not symbol.startswith("^"):
            symbol = f"{symbol}.NS"
        df = provider.get_historical_data(symbol, period=req.period, interval="1d")
        if df.empty or len(df) < 35:
            raise HTTPException(
                status_code=400,
                detail=f"Insufficient historical data ({len(df)} bars) for {symbol}. Minimum 35 required.",
            )
        benchmark_df = provider.get_historical_data("^NSEI", period=req.period, interval="1d")
        result = StrategyEnsembleController.evaluate_opportunity(
            symbol=req.symbol,
            df=df,
            benchmark_df=benchmark_df,
            run_ml_ensemble=req.run_ml_ensemble,
        )
        return result
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Advanced opportunity evaluation error: {str(e)}")

