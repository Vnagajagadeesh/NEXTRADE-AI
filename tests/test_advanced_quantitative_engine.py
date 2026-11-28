"""NEXTRADE AI - Phase 13 Advanced Quantitative Strategy & Profitability Engine Test Suite.

Verifies:
1. Advanced Indicators: ADX/DMI, Supertrend, Donchian Channels, Keltner/Squeeze, VWAP, EMA alignment.
2. Strategy Families: Trend Following, Mean Reversion, Momentum, and Market Regime Classifier.
3. Regime Routing Vetoes: Mean reversion suppressed in bear trends; breakout suppressed in low-vol ranges.
4. AI Multi-Model Ensemble: XGBoost, Random Forest, Gradient Boosting, Logistic Regression, calibrated probabilities.
5. Strategy Ensemble Controller: Net expectancy after -0.45% round-trip friction, model uncertainty penalty.
6. Walk-Forward Out-Of-Sample Backtesting: Comparison against Buy-and-Hold, EMA, RSI, and No-Trade.
7. Safety Invariance: LIVE_TRADING_ENABLED=False, zero real orders, paper-trading DB unmodified.
"""

import pytest
import numpy as np
import pandas as pd
from datetime import datetime, timedelta

from app.config import settings
from app.core.indicators.advanced_indicators import AdvancedIndicators
from app.core.strategy.advanced_strategies import (
    MarketRegime,
    MarketRegimeClassifier,
    TrendFollowingStrategy,
    MeanReversionStrategy,
    MomentumStrategy,
)
from app.core.prediction.advanced_ensemble import AdvancedAIEnsemble
from app.core.strategy.ensemble_controller import StrategyEnsembleController
from app.core.backtest.walk_forward_engine import (
    WalkForwardEngine,
    calculate_trade_friction,
)
from app.database import SessionLocal
from app.models.portfolio import Portfolio, Position
from app.models.order import Order
from app.models.trade import Trade


@pytest.fixture
def synthetic_ohlcv_data():
    """Generate 120 bars of synthetic OHLCV data with realistic trending and ranging behavior."""
    np.random.seed(42)
    n_bars = 120
    dates = pd.date_range(start="2026-01-01", periods=n_bars, freq="B")

    # Upward drift with noise
    drift = np.linspace(100.0, 160.0, n_bars)
    noise = np.random.normal(0, 2.0, n_bars).cumsum()
    close_prices = drift + noise
    close_prices = np.maximum(close_prices, 10.0)

    high_prices = close_prices + np.random.uniform(0.5, 3.0, n_bars)
    low_prices = close_prices - np.random.uniform(0.5, 3.0, n_bars)
    open_prices = low_prices + (high_prices - low_prices) * np.random.uniform(0.2, 0.8, n_bars)
    volumes = np.random.randint(100000, 2000000, n_bars)

    df = pd.DataFrame(
        {
            "Open": open_prices,
            "High": high_prices,
            "Low": low_prices,
            "Close": close_prices,
            "Volume": volumes,
        },
        index=dates,
    )
    return df


@pytest.fixture
def synthetic_benchmark_data(synthetic_ohlcv_data):
    """Generate synthetic NIFTY 50 benchmark data matching dates."""
    n_bars = len(synthetic_ohlcv_data)
    dates = synthetic_ohlcv_data.index
    np.random.seed(101)
    bench_close = np.linspace(22000.0, 24500.0, n_bars) + np.random.normal(0, 50.0, n_bars).cumsum()

    df = pd.DataFrame(
        {
            "Open": bench_close - 20.0,
            "High": bench_close + 50.0,
            "Low": bench_close - 50.0,
            "Close": bench_close,
            "Volume": np.random.randint(10000000, 50000000, n_bars),
        },
        index=dates,
    )
    return df


# =========================================================================
# 1. Advanced Technical Indicators Tests
# =========================================================================

def test_advanced_indicators_adx(synthetic_ohlcv_data):
    """Verify ADX, +DI, and -DI calculations."""
    adx_dict = AdvancedIndicators.calculate_adx(synthetic_ohlcv_data, 14)
    adx = adx_dict["adx"]
    plus_di = adx_dict["plus_di"]
    minus_di = adx_dict["minus_di"]

    assert len(adx) == len(synthetic_ohlcv_data)
    assert not adx.isna().any()
    assert (adx >= 0.0).all() and (adx <= 100.0).all()
    assert (plus_di >= 0.0).all() and (minus_di >= 0.0).all()


def test_advanced_indicators_supertrend(synthetic_ohlcv_data):
    """Verify Supertrend indicator values and direction flips."""
    st_dict = AdvancedIndicators.calculate_supertrend(synthetic_ohlcv_data, 10, 3.0)
    st = st_dict["supertrend"]
    direction = st_dict["direction"]

    assert len(st) == len(synthetic_ohlcv_data)
    assert set(direction.unique()).issubset({1, -1})
    assert (st > 0.0).all()


def test_advanced_indicators_donchian_and_keltner(synthetic_ohlcv_data):
    """Verify Donchian and Keltner channels."""
    don = AdvancedIndicators.calculate_donchian_channels(synthetic_ohlcv_data, 20)
    assert (don["upper"] >= don["middle"]).all()
    assert (don["middle"] >= don["lower"]).all()

    kc = AdvancedIndicators.calculate_keltner_channels(synthetic_ohlcv_data, 20, 10, 1.5)
    assert (kc["upper"] >= kc["middle"]).all()
    assert (kc["middle"] >= kc["lower"]).all()

    squeeze = AdvancedIndicators.calculate_squeeze(synthetic_ohlcv_data)
    assert isinstance(squeeze, pd.Series)
    assert squeeze.dtype == bool


def test_advanced_indicators_vwap_and_ema_alignment(synthetic_ohlcv_data, synthetic_benchmark_data):
    """Verify VWAP Z-Score, EMA alignment score, and Relative Strength."""
    vwap_res = AdvancedIndicators.calculate_vwap_and_deviation(synthetic_ohlcv_data, 20)
    assert "vwap" in vwap_res and "vwap_deviation_zscore" in vwap_res
    assert (vwap_res["vwap_deviation_zscore"].abs() <= 4.0).all()

    align = AdvancedIndicators.calculate_ema_alignment_score(synthetic_ohlcv_data["Close"])
    assert (align >= -1.0).all() and (align <= 1.0).all()

    rs = AdvancedIndicators.calculate_relative_strength(
        synthetic_ohlcv_data["Close"],
        synthetic_benchmark_data["Close"],
        20,
    )
    assert len(rs) == len(synthetic_ohlcv_data)
    assert not rs.isna().any()


# =========================================================================
# 2. Strategy Families & Market Regime Classifier Tests
# =========================================================================

def test_market_regime_classifier(synthetic_ohlcv_data, synthetic_benchmark_data):
    """Verify Market Regime Classifier produces structured valid regimes."""
    res = MarketRegimeClassifier.classify_regime(synthetic_ohlcv_data, synthetic_benchmark_data)
    assert res["regime"] in [r.value for r in MarketRegime]
    assert 0.0 <= res["confidence"] <= 1.0
    assert res["adx"] >= 0.0
    assert res["atr_pct"] >= 0.0


def test_trend_following_strategy_evaluation(synthetic_ohlcv_data):
    """Verify Trend Following strategy outputs valid signal and score."""
    res = TrendFollowingStrategy.evaluate(synthetic_ohlcv_data)
    assert res["family"] == "TREND_FOLLOWING"
    assert res["signal"] in ("BUY", "SELL", "HOLD")
    assert 0.0 <= res["score"] <= 100.0
    assert len(res["reasons"]) > 0


def test_mean_reversion_strategy_regime_veto(synthetic_ohlcv_data):
    """Verify Mean Reversion BUY signals are strictly vetoed in TRENDING_BEARISH regime."""
    # Under normal regime
    res_normal = MeanReversionStrategy.evaluate(synthetic_ohlcv_data, regime="RANGING_LOW_VOLATILITY")
    assert res_normal["signal"] in ("BUY", "SELL", "HOLD")

    # Under TRENDING_BEARISH: Must strictly be HOLD with veto reason
    res_bear = MeanReversionStrategy.evaluate(synthetic_ohlcv_data, regime=MarketRegime.TRENDING_BEARISH.value)
    assert res_bear["signal"] == "HOLD"
    assert any("Prohibited during TRENDING_BEARISH" in r for r in res_bear["reasons"])


def test_momentum_strategy_regime_veto(synthetic_ohlcv_data, synthetic_benchmark_data):
    """Verify Momentum breakouts are suppressed in RANGING_LOW_VOLATILITY regime."""
    res_range = MomentumStrategy.evaluate(
        synthetic_ohlcv_data,
        benchmark_df=synthetic_benchmark_data,
        regime=MarketRegime.RANGING_LOW_VOLATILITY.value,
    )
    assert res_range["signal"] == "HOLD"
    assert any("Unsuitable low-volume ranging regime" in r for r in res_range["reasons"])


# =========================================================================
# 3. AI Multi-Model Ensemble Tests
# =========================================================================

def test_ai_multi_model_ensemble_training_and_prediction(synthetic_ohlcv_data):
    """Verify multi-model ML ensemble evaluates XGBoost, RF, GB, LR with probability calibration."""
    res = AdvancedAIEnsemble.train_and_predict_ensemble(
        synthetic_ohlcv_data,
        horizon_days=5,
        train_ratio=0.70,
        val_ratio=0.15,
    )

    assert 0.0 <= res["prob_positive_return"] <= 1.0
    assert isinstance(res["expected_forward_return_pct"], float)
    assert res["expected_volatility_pct"] > 0.0
    assert 0.0 <= res["prob_adverse_movement"] <= 1.0
    assert res["model_uncertainty"] >= 0.0
    assert len(res["models_evaluated"]) >= 3  # At least RF, GB, LR (and XGBoost if installed)
    assert "random_forest" in res["models_evaluated"]
    assert "gradient_boosting" in res["models_evaluated"]
    assert "logistic_regression" in res["models_evaluated"]


# =========================================================================
# 4. Strategy Ensemble Controller & Cost-Aware Expectancy Tests
# =========================================================================

def test_strategy_ensemble_controller_net_expectancy(synthetic_ohlcv_data, synthetic_benchmark_data):
    """Verify Strategy Ensemble Controller deducts Indian statutory friction and calculates net expectancy."""
    opp = StrategyEnsembleController.evaluate_opportunity(
        symbol="TATASTEEL",
        df=synthetic_ohlcv_data,
        benchmark_df=synthetic_benchmark_data,
        run_ml_ensemble=True,
    )

    assert opp["symbol"] == "TATASTEEL.NS"
    assert opp["final_recommendation"] in ("BUY", "SELL", "HOLD")
    assert opp["market_regime"] in [r.value for r in MarketRegime]
    assert "trend_following" in opp["strategy_signals"]
    assert "mean_reversion" in opp["strategy_signals"]
    assert "momentum" in opp["strategy_signals"]

    ai_p = opp["ai_prediction"]
    assert ai_p["expected_roundtrip_cost_pct"] == 0.45  # ~0.45% statutory friction
    assert ai_p["net_expectancy_pct"] <= ai_p["expected_gross_return_pct"]  # Friction deducted!

    # Risk Targets
    rp = opp["risk_parameters"]
    assert rp["stop_loss_price"] < opp["latest_close"]
    assert rp["take_profit_price"] > opp["latest_close"]
    assert rp["risk_reward_ratio"] == 2.0  # 1:2 R:R minimum


def test_statutory_trade_friction_engine():
    """Verify exact Indian equity delivery fee calculation matching Phase 12.2 schedule."""
    # Buy 1 share of ₹145.00
    fee_buy_145 = calculate_trade_friction(145.00, is_buy=True, slippage_pct=0.0005)
    # Statutory fees (~₹4.45) + slippage (₹0.07) ≈ ₹4.52
    assert 4.40 <= fee_buy_145 <= 4.60

    # Sell 1 share of ₹145.00 (Stamp duty is 0 on SELL)
    fee_sell_145 = calculate_trade_friction(145.00, is_buy=False, slippage_pct=0.0005)
    assert fee_sell_145 < fee_buy_145


# =========================================================================
# 5. Out-Of-Sample Walk-Forward Backtesting Tests
# =========================================================================

def test_walk_forward_engine_simulation_and_5_baselines(synthetic_ohlcv_data, synthetic_benchmark_data):
    """Verify walk-forward engine runs strictly out-of-sample and audits against 5 baselines."""
    res = WalkForwardEngine.evaluate_walk_forward(
        symbol="TATASTEEL",
        df=synthetic_ohlcv_data,
        benchmark_df=synthetic_benchmark_data,
        train_window=60,
        test_window=20,
    )

    assert res["symbol"] == "TATASTEEL"
    assert res["out_of_sample_bars"] == len(synthetic_ohlcv_data) - 60
    assert res["verdict"] in ("VALIDATED_POSITIVE_EDGE", "PROMISING_UNPROVEN", "NO_EDGE_FOUND")
    assert len(res["summary_statement"]) > 10

    # Baselines Present
    baselines = res["baselines"]
    assert "buy_and_hold_net_return_pct" in baselines
    assert "buy_and_hold_gross_return_pct" in baselines
    assert "nifty_benchmark_return_pct" in baselines
    assert "ema_crossover_strategy" in baselines
    assert "rsi_strategy" in baselines
    assert "no_trade_baseline" in baselines
    assert baselines["no_trade_baseline"]["net_return_pct"] == 0.0

    # Strategy Metrics
    strat = res["strategy_ensemble"]
    assert "net_return_pct" in strat
    assert "net_expectancy_per_trade" in strat
    assert "total_fees_paid" in strat
    assert "sharpe_ratio" in strat
    assert "max_drawdown_pct" in strat


def test_multi_regime_evaluator_signals_and_simulation(synthetic_ohlcv_data, synthetic_benchmark_data):
    """Verify MultiRegimeEvaluator generates signals and simulates 10 strategies with fee deduction."""
    from app.core.backtest.multi_regime_evaluator import MultiRegimeEvaluator

    signals_dict = MultiRegimeEvaluator.generate_strategy_signals(synthetic_ohlcv_data, synthetic_benchmark_data)
    assert len(signals_dict) >= 8
    assert "ema_crossover" in signals_dict
    assert "rsi_extreme" in signals_dict
    assert "supertrend" in signals_dict
    assert "donchian_breakout" in signals_dict
    assert "momentum" in signals_dict
    assert "mean_reversion" in signals_dict
    assert "regime_aware_ensemble" in signals_dict

    regimes_df = MultiRegimeEvaluator.classify_market_regimes(synthetic_benchmark_data)
    assert "trend_regime" in regimes_df.columns
    assert "vol_regime" in regimes_df.columns

    res = MultiRegimeEvaluator.simulate_strategy(
        df=synthetic_ohlcv_data,
        signals=signals_dict["regime_aware_ensemble"],
        initial_capital=10000.0,
        regimes_df=regimes_df,
    )
    assert "net_return_pct" in res
    assert "gross_return_pct" in res
    assert "total_fees_paid" in res
    assert "regime_breakdown" in res


# =========================================================================
# 6. Safety & Database Invariance Guarantees
# =========================================================================

def test_phase13_safety_flags_and_database_invariance(db):
    """Ensure Phase 13 strategy engine never mutates paper trading database or live trading state."""
    assert settings.LIVE_TRADING_ENABLED is False

    db_session = SessionLocal()
    try:
        portfolio = db_session.query(Portfolio).first()
        assert portfolio.initial_capital == 1000.0
        assert portfolio.cash_balance == 643.56

        assert db_session.query(Order).count() == 2
        assert db_session.query(Trade).count() == 2
        assert db_session.query(Position).count() == 1
    finally:
        db_session.close()


def test_causality_future_benchmark_cannot_alter_past_regimes(synthetic_benchmark_data):
    """Regression test proving future benchmark data cannot leak or alter past regime labels."""
    from app.core.backtest.multi_regime_evaluator import MultiRegimeEvaluator

    bench = synthetic_benchmark_data.copy()
    cutoff = 40
    assert len(bench) > cutoff + 10

    # 1. Classify regimes on past data up to cutoff
    past_bench = bench.iloc[:cutoff].copy()
    past_regimes = MultiRegimeEvaluator.classify_market_regimes(past_bench)

    # 2. Introduce extreme future shocks after cutoff (e.g. 50% crash or 100% rally)
    future_shocked_bench = bench.copy()
    future_shocked_bench.iloc[cutoff:, future_shocked_bench.columns.get_loc("Close")] *= 0.50
    future_shocked_bench.iloc[cutoff:, future_shocked_bench.columns.get_loc("High")] *= 0.50
    future_shocked_bench.iloc[cutoff:, future_shocked_bench.columns.get_loc("Low")] *= 0.40

    # 3. Classify regimes on the future-shocked series
    full_regimes_shocked = MultiRegimeEvaluator.classify_market_regimes(future_shocked_bench)

    # 4. Assert that past classifications up to cutoff are 100% IDENTICAL
    for i in range(cutoff):
        date = past_regimes.index[i]
        assert past_regimes.loc[date, "trend_regime"] == full_regimes_shocked.loc[date, "trend_regime"], (
            f"Leakage detected on {date}: past was {past_regimes.loc[date, 'trend_regime']} "
            f"but future shock changed it to {full_regimes_shocked.loc[date, 'trend_regime']}"
        )
        assert past_regimes.loc[date, "vol_regime"] == full_regimes_shocked.loc[date, "vol_regime"], (
            f"Vol leakage detected on {date}: past was {past_regimes.loc[date, 'vol_regime']} "
            f"but future shock changed it to {full_regimes_shocked.loc[date, 'vol_regime']}"
        )

    # 5. Verify reindexing forward-fill behavior (NO bfill, unobserved initial dates = UNKNOWN)
    stock_dates = pd.date_range("2024-01-01", periods=10, freq="D")
    short_bench = pd.DataFrame(
        {"trend_regime": ["BULL_MARKET", "BULL_MARKET"]},
        index=stock_dates[3:5],  # Benchmark starts only on bar 3
    )
    aligned = short_bench.reindex(stock_dates).ffill().fillna("UNKNOWN")
    # Bars 0, 1, 2 must be UNKNOWN (no future leakage backward)
    assert list(aligned.iloc[:3]["trend_regime"]) == ["UNKNOWN", "UNKNOWN", "UNKNOWN"]
    # Bars 3, 4 must be BULL_MARKET
    assert list(aligned.iloc[3:5]["trend_regime"]) == ["BULL_MARKET", "BULL_MARKET"]
    # Bars 5..9 must forward fill BULL_MARKET
    assert list(aligned.iloc[5:]["trend_regime"]) == ["BULL_MARKET"] * 5
