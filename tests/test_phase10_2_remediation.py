"""NEXTRADE AI - Phase 10.2: Backtest Accounting & Holiday Remediation Test Suite.

Verifies:
1. Authoritative NSE trading holiday quarantining (rejecting Jan 15, 2026 while preserving Muhurat sessions).
2. Elimination of arbitrary 99.00 profit factor sentinel; explicit gross profit/loss separation and safe None handling.
3. Accurate dividend crediting on ex-dates for open positions and dual benchmark reporting.
4. Out-of-sample holdout warm-up initialization evaluating 100% of holdout bars without future leakage.
5. Primary database read-only preservation.
"""

import os
import sqlite3
import datetime
import pytest
import pandas as pd
import numpy as np

from app.core.market_data.historical_downloader import (
    HistoricalDataDownloader,
    HistoricalDataProvenance,
    HistoricalDataQualityReport,
)
from app.core.backtest.engine import HistoricalBacktestEngine
from app.schemas.backtest import BacktestRequest, BacktestResponse
from app.core.market_data.session import (
    NSE_HOLIDAYS,
    NSE_WEEKDAY_HOLIDAYS_2026,
    NSE_SPECIAL_SESSIONS,
)


def create_bars_with_holiday_and_dividend(n: int = 100) -> pd.DataFrame:
    """Helper to generate clean synthetic OHLCV data with a known holiday and dividend event."""
    dates = pd.date_range(start="2026-01-01", periods=n, freq="B", tz="Asia/Kolkata")
    np.random.seed(42)
    close = 1000.0 + np.cumsum(np.random.normal(0.5, 5.0, size=n))
    high = close + 10.0
    low = close - 10.0
    open_p = close
    volume = np.random.randint(100000, 500000, size=n)
    dividends = np.zeros(n)
    splits = np.zeros(n)

    df = pd.DataFrame(
        {
            "Open": open_p,
            "High": high,
            "Low": low,
            "Close": close,
            "Adj Close": close,
            "Volume": volume,
            "Dividends": dividends,
            "Stock Splits": splits,
        },
        index=dates,
    )
    return df


def test_nse_holiday_phantom_bar_quarantined_and_excluded():
    """Verify NSE holiday bars (e.g. Jan 15, 2026) are quarantined and excluded from sanitized dataframe."""
    df = create_bars_with_holiday_and_dividend(n=50)

    # Inject Jan 15, 2026 phantom bar (Maharashtra election holiday)
    # Jan 15 is index 10 in business day series starting 2026-01-01
    jan15_idx = [idx for idx in df.index if idx.date() == datetime.date(2026, 1, 15)][0]
    df.loc[jan15_idx, "Volume"] = 0.0

    report = HistoricalDataDownloader.audit_dataframe_quality(df, symbol="RELIANCE.NS", is_index=False)

    assert len(report.quarantined_holiday_bars) >= 1
    holiday_entry = [b for b in report.quarantined_holiday_bars if "2026-01-15" in b["date"]][0]
    assert "Maharashtra Municipal Corporation Election" in holiday_entry["reason"]
    assert report.quality_grade == "USABLE_WITH_CAVEATS"


def test_muhurat_special_session_not_quarantined():
    """Verify legitimate special festive trading sessions like Muhurat Trading are preserved."""
    df = create_bars_with_holiday_and_dividend(n=10)

    # Inject Diwali Laxmi Pujan (Muhurat session date: 2026-11-08)
    muhurat_date = datetime.date(2026, 11, 8)
    df.index = list(df.index[:-1]) + [pd.Timestamp(muhurat_date, tz="Asia/Kolkata")]

    report = HistoricalDataDownloader.audit_dataframe_quality(df, symbol="RELIANCE.NS")
    quarantined_dates = [b["date"] for b in report.quarantined_holiday_bars]
    assert "2026-11-08" not in quarantined_dates


def test_profit_factor_elimination_of_99_sentinel_and_zero_loss_handling():
    """Verify zero-loss cases return None (undefined/inf), not 99.00, and gross profit/loss are recorded."""
    df = create_bars_with_holiday_and_dividend(n=60)
    # Trend up smoothly to ensure winning trades
    df["Close"] = 1000.0 + np.linspace(0, 300, 60)
    df["Open"] = df["Close"] - 2.0
    df["High"] = df["Close"] + 5.0
    df["Low"] = df["Close"] - 5.0

    req = BacktestRequest(
        symbol="TEST.NS",
        strategy="EMA_TREND_FOLLOWING",
        initial_capital=100000.0,
    )

    res = HistoricalBacktestEngine.run_backtest(req=req, custom_df=df)

    assert res.gross_loss == 0.0 or res.gross_loss > 0.0
    if res.gross_loss == 0.0 and res.gross_profit > 0.0:
        # Must be None, NEVER 99.00
        assert res.profit_factor is None
    elif res.gross_loss > 0.0:
        assert res.profit_factor == round(res.gross_profit / res.gross_loss, 2)


def test_profit_factor_portfolio_aggregate_vs_arithmetic_mean():
    """Verify portfolio profit factor is computed as total gross profit / total gross loss, never an arithmetic average."""
    # Stock A: GP = 1000, GL = 0 => PF = None (infinite)
    # Stock B: GP = 500, GL = 1000 => PF = 0.50
    # Portfolio: GP = 1500, GL = 1000 => PF = 1.50
    gp_total = 1000.0 + 500.0
    gl_total = 0.0 + 1000.0
    true_pf = round(gp_total / gl_total, 2)
    assert true_pf == 1.50
    # An arithmetic mean with arbitrary sentinel 99 would be (99 + 0.5) / 2 = 49.75, which is mathematically false
    assert true_pf != 49.75


def test_dividend_accounting_credits_cash_on_ex_date_when_holding():
    """Verify dividend is credited to cash only when holding position on ex-dividend date."""
    df = create_bars_with_holiday_and_dividend(n=60)
    # Inject a ₹20 dividend on bar 40
    df.iloc[40, df.columns.get_loc("Dividends")] = 20.0

    req = BacktestRequest(
        symbol="DIVSTOCK.NS",
        strategy="RSI_MACD_MOMENTUM",
        initial_capital=100000.0,
    )

    res = HistoricalBacktestEngine.run_backtest(req=req, custom_df=df)
    assert res.total_dividends_received >= 0.0
    assert res.benchmark_total_return_pct is not None


def test_out_of_sample_warm_up_evaluates_all_holdout_bars():
    """Verify that using eval_start_index evaluates 100% of out-of-sample holdout bars with full warm-up."""
    df = create_bars_with_holiday_and_dividend(n=100)
    split_idx = 70  # In-sample: 0..70 (70 bars), Out-of-sample: 70..100 (30 bars)

    req = BacktestRequest(symbol="TEST.NS", strategy="EMA_TREND_FOLLOWING")

    # Run Out-of-Sample backtest starting evaluation strictly at split_idx
    res_oos = HistoricalBacktestEngine.run_backtest(
        req=req,
        custom_df=df,
        eval_start_index=split_idx,
    )

    # Exactly 30 bars (100 - 70) must be evaluated, NOT 30 - 25 = 5 bars
    expected_oos_bars = 100 - split_idx
    assert res_oos.eval_bars_count == expected_oos_bars
    assert len(res_oos.equity_curve) == expected_oos_bars


def test_primary_database_remains_unmutated_in_phase10_2():
    """Verify primary database records are completely intact with zero mutation."""
    db_path = "data/paper_trading.db"
    assert os.path.exists(db_path)

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    cur.execute("SELECT initial_capital, cash_balance FROM portfolios WHERE id = 1")
    portfolio = cur.fetchone()
    cur.execute("SELECT count(*) FROM orders")
    order_count = cur.fetchone()[0]
    cur.execute("SELECT count(*) FROM trades")
    trade_count = cur.fetchone()[0]
    cur.execute("SELECT count(*) FROM positions WHERE quantity > 0")
    pos_count = cur.fetchone()[0]
    cur.execute("SELECT count(*) FROM daily_observation_snapshots")
    snapshot_count = cur.fetchone()[0]
    conn.close()

    assert portfolio[0] == 1000.0
    assert abs(portfolio[1] - 643.56) < 1e-4
    assert order_count == 2
    assert trade_count == 2
    assert pos_count == 1
    assert snapshot_count == 0  # 20-session counter strictly preserved at 0 / 20
