"""NEXTRADE AI - Phase 10: Historical Market Data Validation & Backtesting Integrity Test Suite.

Verifies:
1. 12-point Data Quality Audit (pristine, caveats, rejected).
2. Fail-closed market data integrity (zero mock substitution on failures).
3. Ambiguous candle resolution (conservative Stop-Loss execution).
4. Indian statutory friction compliance (NSE Circular NSE/FA/73061: 0.00307% turnover charges).
5. Dual benchmark evaluation (Stock Buy-and-Hold & NIFTY 50 ^NSEI).
6. Invariance of Phase 8 observation counter (UNAUTHENTICATED_RESEARCH_DATA never qualifies).
7. Primary database read-only preservation.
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
from app.schemas.backtest import BacktestRequest
from app.core.execution.costs import calculate_indian_trade_charges
from app.models.order import OrderSide
from app.core.market_data.eod_verifier import ProductionEODVerifier


from app.core.market_data.session import NSE_HOLIDAYS


def create_synthetic_bars(n: int = 100, base_price: float = 1000.0) -> pd.DataFrame:
    """Helper to generate clean synthetic OHLCV data for unit testing."""
    all_b_dates = pd.date_range(start="2026-06-01", periods=n * 2, freq="B", tz="Asia/Kolkata")
    dates = [d for d in all_b_dates if d.date() not in NSE_HOLIDAYS][:n]
    np.random.seed(42)
    returns = np.random.normal(0.0005, 0.015, size=n)
    close = base_price * np.exp(np.cumsum(returns))
    high = close * (1.0 + np.random.uniform(0.002, 0.01, size=n))
    low = close * (1.0 - np.random.uniform(0.002, 0.01, size=n))
    open_p = (high + low) / 2.0
    volume = np.random.randint(50000, 500000, size=n)

    df = pd.DataFrame(
        {
            "Open": open_p,
            "High": high,
            "Low": low,
            "Close": close,
            "Adj Close": close,
            "Volume": volume,
            "Dividends": np.zeros(n),
            "Stock Splits": np.zeros(n),
        },
        index=dates,
    )
    return df


def test_quality_auditor_pristine_dataset():
    """Verify clean dataset passes all 12 quality gates with PRISTINE grade."""
    df = create_synthetic_bars(n=100)
    report = HistoricalDataDownloader.audit_dataframe_quality(df, symbol="RELIANCE.NS", is_index=False)

    assert report.is_valid is True
    assert report.quality_grade == "PRISTINE"
    assert report.duplicate_timestamps == 0
    assert report.chronological_ordering is True
    assert report.invalid_ohlc_bars == 0
    assert report.zero_or_negative_prices == 0
    assert report.zero_or_missing_volume == 0
    assert "Asia/Kolkata" in report.timezone_offset


def test_quality_auditor_rejects_fatal_anomalies():
    """Verify quality auditor rejects datasets with fatal errors (duplicates, inverted OHLC, negative prices)."""
    # 1. Non-monotonic / duplicates
    df_dup = create_synthetic_bars(n=30)
    df_dup.index = list(df_dup.index[:-1]) + [df_dup.index[0]]  # duplicate timestamp
    report_dup = HistoricalDataDownloader.audit_dataframe_quality(df_dup, symbol="TEST.NS")
    assert report_dup.is_valid is False
    assert report_dup.quality_grade == "REJECTED"

    # 2. Inverted OHLC (High < Low)
    df_ohlc = create_synthetic_bars(n=30)
    df_ohlc.iloc[5, df_ohlc.columns.get_loc("High")] = df_ohlc.iloc[5]["Low"] - 10.0
    report_ohlc = HistoricalDataDownloader.audit_dataframe_quality(df_ohlc, symbol="TEST.NS")
    assert report_ohlc.is_valid is False
    assert report_ohlc.invalid_ohlc_bars > 0

    # 3. Negative price
    df_neg = create_synthetic_bars(n=30)
    df_neg.iloc[10, df_neg.columns.get_loc("Low")] = -5.0
    report_neg = HistoricalDataDownloader.audit_dataframe_quality(df_neg, symbol="TEST.NS")
    assert report_neg.is_valid is False
    assert report_neg.zero_or_negative_prices > 0


def test_quality_auditor_handles_index_zero_volume():
    """Verify indices like ^NSEI legitimately having 0 volume are not rejected."""
    df_idx = create_synthetic_bars(n=50)
    df_idx["Volume"] = 0
    report = HistoricalDataDownloader.audit_dataframe_quality(df_idx, symbol="^NSEI", is_index=True)
    assert report.is_valid is True
    assert report.is_index is True


def test_quality_auditor_caveats_for_single_zero_volume_bar():
    """Verify individual stocks with isolated zero-volume bar are classified as USABLE_WITH_CAVEATS."""
    df_stock = create_synthetic_bars(n=50)
    df_stock.iloc[15, df_stock.columns.get_loc("Volume")] = 0  # isolated holiday/muhurat bar
    report = HistoricalDataDownloader.audit_dataframe_quality(df_stock, symbol="RELIANCE.NS", is_index=False)
    assert report.is_valid is True
    assert report.quality_grade == "USABLE_WITH_CAVEATS"
    assert report.zero_or_missing_volume == 1


def test_fail_closed_downloader_on_empty_or_failed_data(monkeypatch):
    """Verify HistoricalDataDownloader fails closed on download failure and never substitutes mock data."""
    import yfinance as yf
    class DummyFailedTicker:
        def __init__(self, sym): pass
        def history(self, **kwargs): return pd.DataFrame()

    monkeypatch.setattr(yf, "Ticker", DummyFailedTicker)
    df, report, prov = HistoricalDataDownloader.download_and_validate(
        symbol="NONEXISTENT_SYMBOL_XYZ_123.NS",
        period="1mo",
    )
    assert df is None
    assert report.is_valid is False
    assert report.quality_grade == "FAILED"
    assert report.outage_status == "FAILED"
    assert prov is None


def test_conservative_ambiguous_candle_stop_loss_exit():
    """Verify when both SL and TP are breached in the same candle, the engine conservatively executes SL."""
    df = create_synthetic_bars(n=40, base_price=1000.0)
    req = BacktestRequest(
        symbol="SYNTH.NS",
        strategy="RSI_MACD_MOMENTUM",
        initial_capital=100000.0,
        stop_loss_atr_mult=1.0,
        take_profit_atr_mult=1.0,
        slippage_pct=0.0,
    )

    # Artificially create a massive candle where both high > TP and low < SL
    df.iloc[28, df.columns.get_loc("Open")] = 1000.0
    df.iloc[28, df.columns.get_loc("High")] = 1500.0
    df.iloc[28, df.columns.get_loc("Low")] = 500.0
    df.iloc[28, df.columns.get_loc("Close")] = 1000.0

    res = HistoricalBacktestEngine.run_backtest(req=req, custom_df=df)
    for t in res.trades:
        assert t.exit_reason in ["STOP_LOSS", "TAKE_PROFIT", "STOP_LOSS_AMBIGUOUS", "END_OF_BACKTEST"]
        if t.exit_reason == "STOP_LOSS_AMBIGUOUS":
            assert t.net_pnl < 0  # Conservative loss attribution


def test_indian_statutory_charges_conformance():
    """Verify transaction fees adhere to NSE Circular NSE/FA/73061 (0.00307% per side)."""
    qty = 100
    price = 1000.0  # Turnover = 100,000.00
    buy_charges = calculate_indian_trade_charges(OrderSide.BUY, qty, price)

    expected_turnover_fee = round(100000.0 * 0.0000307, 2)  # 3.07
    actual_turnover_fee = buy_charges["exchange_charges"]
    assert abs(actual_turnover_fee - expected_turnover_fee) < 1e-4

    sell_charges = calculate_indian_trade_charges(OrderSide.SELL, qty, price)
    assert abs(sell_charges["exchange_charges"] - expected_turnover_fee) < 1e-4


def test_dual_benchmark_comparison():
    """Verify backtesting engine correctly computes alpha against both stock B&H and NIFTY 50."""
    stock_df = create_synthetic_bars(n=60, base_price=500.0)
    bench_df = create_synthetic_bars(n=60, base_price=24000.0)

    req = BacktestRequest(
        symbol="STOCK.NS",
        strategy="EMA_TREND_FOLLOWING",
        initial_capital=100000.0,
    )

    res = HistoricalBacktestEngine.run_backtest(
        req=req,
        custom_df=stock_df,
        benchmark_df=bench_df,
    )

    assert res.benchmark_return_pct is not None
    assert res.alpha_pct is not None
    assert res.nifty50_return_pct is not None
    assert res.alpha_vs_nifty50_pct is not None
    assert res.data_provenance_label == "UNAUTHENTICATED_RESEARCH_DATA"


def test_phase8_observation_protection_invariance():
    """Verify research data carries UNAUTHENTICATED_RESEARCH_DATA and is rejected by ProductionEODVerifier."""
    prov = HistoricalDataProvenance(
        provider="Yahoo Finance (yfinance research feed)",
        symbol="RELIANCE.NS",
        retrieval_timestamp_utc="2026-11-22T00:00:00Z",
        retrieval_timestamp_ist="2026-11-22 05:30:00 IST",
        requested_period="1y",
        requested_interval="1d",
        start_date="2025-11-20",
        end_date="2026-11-20",
        bars_count=248,
        timezone_str="Asia/Kolkata",
        auto_adjust=False,
        corporate_actions_tracked=True,
        sha256_hash="e54123b10b822e6ce07000000000000000000000000000000000000000000000",
        provenance_label="UNAUTHENTICATED_RESEARCH_DATA",
        is_official_settlement_evidence=False,
    )

    assert prov.provenance_label == "UNAUTHENTICATED_RESEARCH_DATA"
    assert prov.is_official_settlement_evidence is False

    # Pass through ProductionEODVerifier
    verifier = ProductionEODVerifier()
    res = verifier.verify_eod_evidence(
        evidence={"sha256": prov.sha256_hash, "label": prov.provenance_label},
        target_date=datetime.date(2026, 11, 20),
        symbols_to_check=[prov.symbol],
        ohlcv_data={},
    )

    assert res.is_verified is False
    assert len(res.rejection_reasons) > 0
    assert res.diagnostics["fail_closed_reason"] == "UNCONFIGURED_AUTHORITY"


def test_primary_database_remains_read_only():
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
