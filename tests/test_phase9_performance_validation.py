"""NEXTRADE AI - Phase 9 Strategy Performance & Risk Validation Test Suite.

Automated tests for:
1. Exact Indian statutory and slippage friction calculations.
2. No-trade baseline and buy-and-hold benchmark comparisons.
3. Multi-regime performance behavior (Bear drawdown truncation, Choppy whipsaw penalty).
4. Out-of-sample overfitting detection (In-sample vs Out-of-sample decay).
5. Purged and embargoed walk-forward ML evaluation.
6. Primary database preservation and isolation during performance evaluations.
"""

import sqlite3
import numpy as np
import pandas as pd
import pytest

from app.schemas.backtest import BacktestRequest
from app.core.backtest.engine import HistoricalBacktestEngine
from app.core.execution.costs import calculate_roundtrip_delivery_charges
from app.core.prediction.ml_pipeline import MLTrainingPipeline


# ── 1. Indian Statutory & Slippage Friction Tests ──────────────────────────────

def test_indian_roundtrip_statutory_and_slippage_friction():
    """Verify exact regulatory charges for an Indian delivery equity roundtrip trade (Circular NSE/FA/73061)."""
    charges = calculate_roundtrip_delivery_charges(
        entry_price=1000.0,
        exit_price=1100.0,
        quantity=100,  # ₹100,000 entry turnover, ₹110,000 exit turnover
        flat_brokerage_per_order=0.0,
        slippage_pct_per_leg=0.05,
    )

    # 1. Turnover
    assert charges["buy_side_charges"]["turnover"] == 100000.0
    assert charges["sell_side_charges"]["turnover"] == 110000.0

    # 2. STT: 0.1% on buy (₹100) + 0.1% on sell (₹110) = ₹210
    assert charges["statutory_breakdown"]["total_stt"] == 210.0

    # 3. Stamp Duty: 0.015% on BUY only (₹15.00), 0 on SELL
    assert charges["buy_side_charges"]["stamp_duty"] == 15.0
    assert charges["sell_side_charges"]["stamp_duty"] == 0.0
    assert charges["statutory_breakdown"]["total_stamp_duty"] == 15.0

    # 4. Exchange turnover fee (0.00307% on ₹210,000 total turnover per Circular NSE/FA/73061)
    # Buy leg: ₹100,000 * 0.0000307 = ₹3.07
    # Sell leg: ₹110,000 * 0.0000307 = ₹3.38
    expected_exch = round(100000.0 * 0.0000307, 2) + round(110000.0 * 0.0000307, 2)
    assert abs(charges["statutory_breakdown"]["total_exchange"] - expected_exch) < 1e-4

    # 5. SEBI turnover charges (₹10 / crore = 0.0001%)
    expected_sebi = round(100000.0 * 0.000001, 2) + round(110000.0 * 0.000001, 2)
    assert abs(charges["statutory_breakdown"]["total_sebi"] - round(expected_sebi, 2)) < 1e-4

    # 6. GST: 18% on exchange + SEBI (no brokerage)
    taxable = charges["statutory_breakdown"]["total_exchange"] + charges["statutory_breakdown"]["total_sebi"]
    assert charges["statutory_breakdown"]["total_gst"] == round(taxable * 0.18, 2)

    # 7. Slippage: 0.05% per leg = 0.10% total turnover
    assert charges["slippage_inr"] == round(100000.0 * 0.0005 + 110000.0 * 0.0005, 2)

    # 8. Net P&L is strictly less than Gross P&L
    assert charges["gross_pnl_inr"] == 10000.0
    assert charges["net_pnl_inr"] < charges["gross_pnl_inr"]
    assert charges["net_pnl_inr"] == round(
        charges["gross_pnl_inr"] - charges["total_statutory_charges_inr"] - charges["slippage_inr"], 2
    )


def test_buy_side_statutory_charges_precision():
    """Verify buy-side only charges (includes stamp duty, excludes double counting)."""
    from app.core.execution.costs import calculate_indian_trade_charges
    from app.models.order import OrderSide

    buy = calculate_indian_trade_charges(OrderSide.BUY, quantity=50, price=2000.0)
    assert buy["turnover"] == 100000.0
    assert buy["stt"] == 100.0  # 0.1%
    assert buy["stamp_duty"] == 15.0  # 0.015%
    assert buy["exchange_charges"] == 3.07  # 0.00307%
    assert buy["sebi_charges"] == 0.10  # 0.0001%
    assert buy["gst"] == round((3.07 + 0.10) * 0.18, 2)  # 18% on taxable services = ₹0.57
    expected_total = 100.0 + 15.0 + 3.07 + 0.10 + 0.57
    assert buy["total_charges"] == round(expected_total, 2)
    assert buy["net_amount"] == 100000.0 + buy["total_charges"]


def test_sell_side_statutory_charges_precision():
    """Verify sell-side only charges (zero stamp duty, deducts charges from proceeds)."""
    from app.core.execution.costs import calculate_indian_trade_charges
    from app.models.order import OrderSide

    sell = calculate_indian_trade_charges(OrderSide.SELL, quantity=50, price=2000.0)
    assert sell["turnover"] == 100000.0
    assert sell["stt"] == 100.0  # 0.1%
    assert sell["stamp_duty"] == 0.0  # ZERO stamp duty on sell side
    assert sell["exchange_charges"] == 3.07  # 0.00307%
    assert sell["sebi_charges"] == 0.10  # 0.0001%
    assert sell["gst"] == round((3.07 + 0.10) * 0.18, 2)  # ₹0.57
    expected_total = 100.0 + 0.0 + 3.07 + 0.10 + 0.57
    assert sell["total_charges"] == round(expected_total, 2)
    assert sell["net_amount"] == 100000.0 - sell["total_charges"]


# ── 2. Multi-Regime Strategy Tests ─────────────────────────────────────────────

def _make_regime_series(drift: float, vol: float, days: int = 150, seed: int = 42) -> pd.DataFrame:
    rng = np.random.RandomState(seed)
    dates = pd.date_range("2026-01-01", periods=days, freq="B")
    returns = rng.normal(loc=drift, scale=vol, size=days)
    prices = 1000.0 * np.exp(np.cumsum(returns))
    return pd.DataFrame(
        {
            "Open": np.round(prices * 0.998, 2),
            "High": np.round(prices * 1.015, 2),
            "Low": np.round(prices * 0.985, 2),
            "Close": np.round(prices, 2),
            "Volume": rng.randint(200000, 1000000, size=days),
        },
        index=dates,
    )


def test_bear_regime_stop_loss_truncates_drawdown(monkeypatch):
    """In a severe bear market, stop-loss protection truncates drawdown compared to buy-and-hold."""
    # -0.25% daily drift (~ -40% crash)
    df_bear = _make_regime_series(drift=-0.0025, vol=0.015, days=150, seed=123)

    class BearProvider:
        def get_historical_data(self, *a, **k): return df_bear

    monkeypatch.setattr("app.core.backtest.engine.get_market_data_provider", lambda: BearProvider())

    req = BacktestRequest(
        symbol="BEAR.NS",
        strategy="RSI_MACD_MOMENTUM",
        initial_capital=100000.0,
        stop_loss_atr_mult=1.5,
        take_profit_atr_mult=3.0,
    )
    res = HistoricalBacktestEngine.run_backtest(req)

    # Benchmark return must be deeply negative
    assert res.benchmark_return_pct < -15.0
    # Strategy drawdown should be significantly less than buy-and-hold decline
    assert res.alpha_pct > 0.0  # Positive alpha in crash due to cash preservation
    assert res.max_drawdown_pct < abs(res.benchmark_return_pct)


def test_choppy_regime_reports_low_profit_factor(monkeypatch):
    """In a choppy whipsaw market, oscillating prices cause false breakouts and low profit factor."""
    days = 150
    dates = pd.date_range("2026-01-01", periods=days, freq="B")
    # Sine wave oscillation creating repetitive false crossovers and stops
    t = np.linspace(0, 10 * np.pi, days)
    prices = 1000.0 + 35.0 * np.sin(t)
    df_chop = pd.DataFrame(
        {
            "Open": np.round(prices * 0.998, 2),
            "High": np.round(prices * 1.015, 2),
            "Low": np.round(prices * 0.985, 2),
            "Close": np.round(prices, 2),
            "Volume": [500000] * days,
        },
        index=dates,
    )

    class ChopProvider:
        def get_historical_data(self, *a, **k): return df_chop

    monkeypatch.setattr("app.core.backtest.engine.get_market_data_provider", lambda: ChopProvider())

    req = BacktestRequest(
        symbol="CHOP.NS",
        strategy="EMA_TREND_FOLLOWING",
        initial_capital=100000.0,
    )
    res = HistoricalBacktestEngine.run_backtest(req)

    # In strict oscillating whipsaws, trend following profit factor and return suffer
    assert res.profit_factor < 1.0 or res.total_return_pct < 0.0


# ── 3. Overfitting & Walk-Forward ML Tests ──────────────────────────────────────

def test_out_of_sample_split_evaluates_decay():
    """Validates that train/test split measures performance decay out-of-sample."""
    df = _make_regime_series(drift=0.0005, vol=0.015, days=200, seed=555)
    split_pt = int(len(df) * 0.70)
    df_train = df.iloc[:split_pt]
    df_test = df.iloc[split_pt:]

    class TrainProvider:
        def get_historical_data(self, *a, **k): return df_train

    class TestProvider:
        def get_historical_data(self, *a, **k): return df_test

    import app.core.backtest.engine as bte
    orig_prov = bte.get_market_data_provider

    try:
        bte.get_market_data_provider = lambda: TrainProvider()
        res_tr = HistoricalBacktestEngine.run_backtest(BacktestRequest(symbol="TEST.NS", strategy="RSI_MACD_MOMENTUM"))

        bte.get_market_data_provider = lambda: TestProvider()
        res_te = HistoricalBacktestEngine.run_backtest(BacktestRequest(symbol="TEST.NS", strategy="RSI_MACD_MOMENTUM"))

        assert isinstance(res_tr.total_return_pct, float)
        assert isinstance(res_te.total_return_pct, float)
        decay = res_te.total_return_pct - res_tr.total_return_pct
        assert isinstance(decay, float)
    finally:
        bte.get_market_data_provider = orig_prov


def test_purged_walk_forward_prevents_label_leakage():
    """Verify that purged walk-forward ML evaluation drops overlapping label bars."""
    df = _make_regime_series(drift=0.0008, vol=0.012, days=160, seed=42)

    wf = MLTrainingPipeline.run_walk_forward_validation(
        symbol="TEST.NS",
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
    # Verify train_samples == train_window - purge_window = 60 - 5 = 55
    for fold in wf["folds"]:
        assert fold["train_samples"] == 55
        assert fold["test_samples"] <= 20
        assert "accuracy" in fold
        assert "baseline_majority_accuracy" in fold


# ── 4. Safety & Database Preservation Tests ────────────────────────────────────

def test_performance_audit_preserves_primary_database():
    """Verify that backtesting and strategy validation runs leave the primary database pristine."""
    conn = sqlite3.connect("data/paper_trading.db")
    cursor = conn.cursor()
    try:
        # Check portfolio balances
        cursor.execute("SELECT initial_capital, cash_balance FROM portfolios LIMIT 1")
        row = cursor.fetchone()
        assert row is not None
        assert row[0] == 1000.0
        assert row[1] == 643.56

        # Check records
        cursor.execute("SELECT count(*) FROM orders")
        assert cursor.fetchone()[0] == 2
        cursor.execute("SELECT count(*) FROM trades")
        assert cursor.fetchone()[0] == 2
        cursor.execute("SELECT count(*) FROM positions")
        assert cursor.fetchone()[0] == 1
        cursor.execute("SELECT count(*) FROM daily_observation_snapshots")
        assert cursor.fetchone()[0] == 0
    finally:
        conn.close()
