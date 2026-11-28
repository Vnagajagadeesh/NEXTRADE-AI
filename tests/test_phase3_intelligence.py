"""NEXTRADE AI - Phase 3 Market Intelligence & AI Model Validation Test Suite.

Automated tests for:
1. Indian Market Session & Timezone Management.
2. Market Data Validation & Anomaly Cleaning.
3. Extended Institutional Technical Indicators (EMAs, Volume Analysis, Pivots).
4. Configurable Stock Screener with Qualifying Reasons.
5. ML Model Pipeline with Chronological Splits and Calibration.
6. Historical Backtesting Engine with Slippage, Statutory Fees, and Sharpe Ratio.
"""

import datetime
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd
import pytest

from app.core.market_data.session import MarketSessionManager
from app.core.market_data.validator import MarketDataValidator
from app.core.indicators.technical import TechnicalIndicators
from app.core.screening.screener import StockScreener
from app.core.prediction.ml_pipeline import MLTrainingPipeline
from app.core.backtest.engine import HistoricalBacktestEngine
from app.schemas.backtest import BacktestRequest


IST_TZ = ZoneInfo("Asia/Kolkata")


# ── 1. Market Session & Timezone Tests ─────────────────────────────────────────

def test_market_session_regular_hours():
    """Wednesday at 11:30 AM IST must report REGULAR_OPEN."""
    dt_wed_noon = datetime.datetime(2026, 11, 18, 11, 30, tzinfo=IST_TZ)
    status = MarketSessionManager.get_market_session_status(dt_wed_noon)
    assert status["is_open"] is True
    assert status["status"] == "REGULAR_OPEN"
    assert status["exchange"] == "NSE"


def test_market_session_weekend_closed():
    """Saturday at 12:00 PM IST must report CLOSED."""
    dt_sat = datetime.datetime(2026, 11, 21, 12, 0, tzinfo=IST_TZ)
    status = MarketSessionManager.get_market_session_status(dt_sat)
    assert status["is_open"] is False
    assert status["status"] == "CLOSED"
    assert "WEEKEND" in status["reason"]


def test_market_session_pre_market():
    """Weekday at 09:05 AM IST must report PRE_MARKET."""
    dt_pre = datetime.datetime(2026, 11, 19, 9, 5, tzinfo=IST_TZ)
    status = MarketSessionManager.get_market_session_status(dt_pre)
    assert status["is_open"] is False
    assert status["status"] == "PRE_MARKET"


def test_market_session_night_closed_calculates_next_open():
    """Weekday at 22:00 IST is CLOSED, and next open is next business day 09:15 IST."""
    dt_night = datetime.datetime(2026, 11, 18, 22, 0, tzinfo=IST_TZ)
    status = MarketSessionManager.get_market_session_status(dt_night)
    assert status["is_open"] is False
    assert "09:15:00 IST" in status["next_market_open_ist"]


# ── 2. Market Data Validation & Cleaning Tests ────────────────────────────────

def test_validator_removes_duplicate_candles():
    """Duplicate timestamps are dropped keeping the latest candle."""
    dates = pd.to_datetime(["2026-01-01", "2026-01-02", "2026-01-02", "2026-01-03"])
    df = pd.DataFrame(
        {
            "Open": [100, 102, 103, 105],
            "High": [105, 107, 108, 110],
            "Low": [98, 101, 102, 104],
            "Close": [102, 103, 106, 108],
            "Volume": [1000, 1200, 1300, 1500],
        },
        index=dates,
    )
    clean_df, audit = MarketDataValidator.clean_and_validate_ohlcv(df, symbol="TEST")
    assert audit["duplicates_removed"] == 1
    assert len(clean_df) == 3
    assert clean_df.loc["2026-01-02", "Close"] == 106  # Kept last duplicate


def test_validator_corrects_high_low_anomalies():
    """Corrects anomalies where High < max(Open, Close) or Low > min(Open, Close)."""
    dates = pd.to_datetime(["2026-01-01"])
    # Open=100, Close=110, but High=105 (anomaly!)
    df = pd.DataFrame(
        {
            "Open": [100.0],
            "High": [105.0],
            "Low": [98.0],
            "Close": [110.0],
            "Volume": [1000],
        },
        index=dates,
    )
    clean_df, audit = MarketDataValidator.clean_and_validate_ohlcv(df, symbol="ANOMALY")
    assert audit["anomalies_corrected"] > 0
    assert clean_df.iloc[0]["High"] >= clean_df.iloc[0]["Close"]


def test_validator_handles_missing_nans_with_ffill():
    """NaNs in price series are imputed via forward fill."""
    dates = pd.date_range("2026-01-01", periods=4, freq="D")
    df = pd.DataFrame(
        {
            "Open": [100.0, np.nan, 104.0, 106.0],
            "High": [105.0, np.nan, 107.0, 109.0],
            "Low": [98.0, np.nan, 102.0, 105.0],
            "Close": [102.0, np.nan, 105.0, 107.0],
            "Volume": [1000, np.nan, 1100, 1200],
        },
        index=dates,
    )
    clean_df, audit = MarketDataValidator.clean_and_validate_ohlcv(df, symbol="NAN_TEST")
    assert audit["missing_values_imputed"] > 0
    assert not clean_df.isna().any().any()


# ── 3. Extended Technical Indicators Tests ────────────────────────────────────

def test_volume_analysis_and_obv():
    """Calculates Volume SMA-20, Volume Ratio, Surge flag, and OBV."""
    np.random.seed(42)
    dates = pd.date_range("2026-01-01", periods=25, freq="B")
    close_vals = np.linspace(100, 150, 25)
    vol_vals = [1000] * 24 + [3000]  # Surge on last day

    df = pd.DataFrame(
        {
            "Open": close_vals - 1,
            "High": close_vals + 2,
            "Low": close_vals - 2,
            "Close": close_vals,
            "Volume": vol_vals,
        },
        index=dates,
    )
    vol_metrics = TechnicalIndicators.calculate_volume_analysis(df, period=20)
    assert vol_metrics["latest_volume"] == 3000
    assert vol_metrics["volume_ratio"] > 1.5
    assert vol_metrics["is_volume_surge"] is True
    assert vol_metrics["obv"] > 0


def test_support_and_resistance_levels():
    """Computes classic pivot points (P, R1, S1, R2, S2) and 20-day swing levels."""
    dates = pd.date_range("2026-01-01", periods=22, freq="B")
    df = pd.DataFrame(
        {
            "Open": [100.0] * 22,
            "High": [110.0] * 22,
            "Low": [90.0] * 22,
            "Close": [105.0] * 22,
            "Volume": [10000] * 22,
        },
        index=dates,
    )
    sr = TechnicalIndicators.calculate_support_resistance(df, period=20)
    # H=110, L=90, C=105 -> P = (110 + 90 + 105)/3 = 305/3 = 101.67
    assert sr["pivot"] == pytest.approx(101.67, 0.05)
    assert sr["resistance_1"] > sr["pivot"]
    assert sr["support_1"] < sr["pivot"]
    assert sr["swing_high_20d"] == 110.0
    assert sr["swing_low_20d"] == 90.0


def test_ema_20_50_200_calculation():
    """Computes EMA 20, 50, and 200 without look-ahead bias."""
    dates = pd.date_range("2025-01-01", periods=210, freq="B")
    prices = pd.Series(np.linspace(100, 300, 210), index=dates)

    ema20 = TechnicalIndicators.calculate_ema(prices, 20)
    ema50 = TechnicalIndicators.calculate_ema(prices, 50)
    ema200 = TechnicalIndicators.calculate_ema(prices, 200)

    # In a rising trend: Price > EMA20 > EMA50 > EMA200
    assert prices.iloc[-1] > ema20.iloc[-1] > ema50.iloc[-1] > ema200.iloc[-1]


# ── 4. Stock Screener with Qualifying Reasons ─────────────────────────────────

def test_screener_volume_ratio_and_qualifying_reasons(mock_market_provider):
    """Screener returns qualifying reasons explaining why stocks passed."""
    results = StockScreener.screen_stocks(universe="NIFTY50", min_rsi=30, max_rsi=75, limit=5)
    assert len(results) > 0
    first = results[0]
    assert "qualifying_reasons" in first
    assert len(first["qualifying_reasons"]) > 0
    assert any("RSI" in r for r in first["qualifying_reasons"])


# ── 5. Machine Learning Pipeline Tests ────────────────────────────────────────

def test_ml_pipeline_chronological_splits_and_calibration():
    """Trains ML model with chronological split (no shuffling) and calibration."""
    np.random.seed(42)
    days = 120
    dates = pd.date_range("2026-01-01", periods=days, freq="B")
    prices = 100.0 * np.exp(np.cumsum(np.random.normal(0.001, 0.015, days)))

    df = pd.DataFrame(
        {
            "Open": prices * 0.99,
            "High": prices * 1.02,
            "Low": prices * 0.98,
            "Close": prices,
            "Volume": np.random.randint(100000, 1000000, days),
        },
        index=dates,
    )

    res = MLTrainingPipeline.train_and_evaluate_model(
        symbol="TEST.NS",
        df=df,
        model_type="random_forest",
        horizon_days=5,
    )

    assert res["split_chronological"] is True
    assert "metrics" in res
    assert 0.0 <= res["metrics"]["test_accuracy"] <= 1.0
    assert 0.0 <= res["latest_inference"]["confidence_score"] <= 1.0
    assert res["latest_inference"]["predicted_direction"] in ["UP", "DOWN"]
    assert "feature_importances" in res
    assert len(res["feature_importances"]) > 0


def test_ml_pipeline_logistic_regression():
    """Trains Logistic Regression pipeline with StandardScaler."""
    np.random.seed(123)
    days = 100
    dates = pd.date_range("2026-01-01", periods=days, freq="B")
    prices = 200.0 * np.exp(np.cumsum(np.random.normal(0.0005, 0.012, days)))

    df = pd.DataFrame(
        {
            "Open": prices * 0.995,
            "High": prices * 1.015,
            "Low": prices * 0.985,
            "Close": prices,
            "Volume": np.random.randint(50000, 500000, days),
        },
        index=dates,
    )

    res = MLTrainingPipeline.train_and_evaluate_model(
        symbol="LR_TEST.NS",
        df=df,
        model_type="logistic_regression",
        horizon_days=3,
    )
    assert res["model_type"] == "logistic_regression"
    assert "brier_score" in res["metrics"]


# ── 6. Historical Backtesting Engine Tests ─────────────────────────────────────

def test_backtesting_engine_rsi_macd_momentum(mock_market_provider):
    """Executes historical backtest including slippage, statutory fees, and Sharpe ratio."""
    req = BacktestRequest(
        symbol="RELIANCE.NS",
        strategy="RSI_MACD_MOMENTUM",
        initial_capital=100000.0,
        stop_loss_atr_mult=1.5,
        take_profit_atr_mult=3.0,
        slippage_pct=0.0005,
        max_capital_per_trade_pct=25.0,
        period="1y",
    )

    res = HistoricalBacktestEngine.run_backtest(req)

    assert res.symbol == "RELIANCE.NS"
    assert res.initial_capital == 100000.0
    assert res.final_equity > 0
    assert isinstance(res.total_return_pct, float)
    assert isinstance(res.benchmark_return_pct, float)
    assert isinstance(res.alpha_pct, float)
    assert res.profit_factor >= 0.0
    assert 0.0 <= res.max_drawdown_pct <= 100.0
    assert isinstance(res.sharpe_ratio, float)
    assert len(res.equity_curve) > 0
    assert len(res.limitations) > 0
    assert any("Survivorship Bias" in lim for lim in res.limitations)


def test_backtesting_engine_ema_trend_following(mock_market_provider):
    """Executes EMA Trend Following strategy backtest."""
    req = BacktestRequest(
        symbol="TCS.NS",
        strategy="EMA_TREND_FOLLOWING",
        initial_capital=50000.0,
        stop_loss_atr_mult=2.0,
        take_profit_atr_mult=4.0,
        period="1y",
    )

    res = HistoricalBacktestEngine.run_backtest(req)
    assert res.strategy == "EMA_TREND_FOLLOWING"
    assert len(res.equity_curve) > 0


# ── 7. Walk-Forward ML Validation Tests ────────────────────────────────────────

def test_ml_walk_forward_validation_purged_embargoed():
    """Validates purged and embargoed rolling-window walk-forward ML evaluation."""
    np.random.seed(42)
    days = 150
    dates = pd.date_range("2026-01-01", periods=days, freq="B")
    prices = 100.0 * np.exp(np.cumsum(np.random.normal(0.001, 0.015, days)))

    df = pd.DataFrame(
        {
            "Open": prices * 0.99,
            "High": prices * 1.02,
            "Low": prices * 0.98,
            "Close": prices,
            "Volume": np.random.randint(100000, 1000000, days),
        },
        index=dates,
    )

    wf = MLTrainingPipeline.run_walk_forward_validation(
        symbol="RELIANCE.NS",
        df=df,
        model_type="random_forest",
        horizon_days=5,
        train_window=60,
        test_window=20,
        purge_window=5,
        embargo_window=2,
    )

    assert wf["status"] == "SUCCESS"
    assert wf["total_folds"] >= 2
    first_fold = wf["folds"][0]
    # Train samples must reflect purged window: train_window - purge_window = 60 - 5 = 55
    assert first_fold["train_samples"] == 55
    assert "accuracy" in first_fold
    assert "baseline_majority_accuracy" in first_fold
    assert "brier_score" in first_fold
    assert "safety_disclaimer" in wf
    assert "Probabilistic research model" in wf["safety_disclaimer"]


def test_ml_walk_forward_insufficient_data():
    """Handles insufficient data gracefully without exceptions."""
    df_short = pd.DataFrame(
        {
            "Open": [100.0] * 20,
            "High": [105.0] * 20,
            "Low": [95.0] * 20,
            "Close": [102.0] * 20,
            "Volume": [1000] * 20,
        },
        index=pd.date_range("2026-01-01", periods=20, freq="B"),
    )

    wf = MLTrainingPipeline.run_walk_forward_validation(
        symbol="SHORT.NS",
        df=df_short,
        train_window=60,
        test_window=20,
        purge_window=5,
    )

    assert wf["status"] == "INSUFFICIENT_DATA"
    assert wf["total_folds"] == 0
    assert "Minimum" in wf["reason"]


def test_ml_multi_asset_walk_forward(mock_market_provider):
    """Executes multi-asset walk-forward evaluation across stock basket."""
    symbols = ["RELIANCE.NS", "TCS.NS"]
    res = MLTrainingPipeline.run_multi_asset_walk_forward(
        symbols=symbols,
        model_type="random_forest",
        train_window=60,
        test_window=20,
    )

    assert "multi_asset_aggregate" in res
    assert "per_asset_results" in res
    assert len(res["per_asset_results"]) == 2
    assert "safety_disclaimer" in res

