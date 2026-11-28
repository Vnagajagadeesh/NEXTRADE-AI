"""NEXTRADE AI — Phase 8 Data Quality & Timestamp Provenance Unit Tests.

Comprehensive validation of:
1. Missing Yahoo Finance source timestamp -> UNVERIFIED_SOURCE, is_stale=True, is_eligible=False.
2. Valid exchange timestamp (regularMarketTime) -> EXCHANGE_QUOTE, is_eligible=True during market open.
3. Valid completed intraday bar timestamp (fetch_epoch >= bar_epoch + 60) -> INTRADAY_BAR, is_bar_complete=True, is_eligible=True.
4. Incomplete intraday bar (fetch_epoch < bar_epoch + 60) -> INTRADAY_BAR, is_bar_complete=False, is_stale=True, is_eligible=False.
5. Missing consecutive candles (>= 3 gaps) -> has_material_gaps=True, is_observation_eligible=False.
6. Duplicate and out-of-order candles -> out_of_order_count > 0, duplicates_removed > 0, sorted chronologically.
7. Invalid OHLC relationships (High < Open or Low > Close) -> anomalies_corrected > 0, recorded in audit.
8. Cached quote age recalculation -> age increases dynamically on cache read while preserving source timestamp.
9. Stale cached quote rejection -> cached quote older than 1800s during open market is marked stale and ineligible.
10. Synthetic fallback remaining ineligible -> is_simulated=True, classification="SYNTHETIC_FALLBACK", is_eligible=False.

Strict zero-network unit tests using isolated mocks.
"""

import datetime
import time
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest

from app.core.market_data.session import IST_TZ
from app.core.market_data.validator import MarketDataValidator
from app.core.market_data.yfinance_adapter import YFinanceAdapter
from app.core.market_data.eod_verifier import ConfiguredTestVerifier, ProductionEODVerifier, EODEvidenceArtifact
from typing import List, Dict, Any, Optional
import hashlib


class DummyFastInfo:
    """Explicit container to avoid MagicMock auto-attribute creation."""
    def __init__(self, last_price=2500.0, prev_close=2490.0, regular_market_time=None):
        self.last_price = last_price
        self.previous_close = prev_close
        self.day_high = last_price * 1.01
        self.day_low = last_price * 0.99
        self.three_month_average_volume = 500000
        if regular_market_time is not None:
            self.regular_market_time = regular_market_time


# ─────────────────────────────────────────────────────────────────────────────
# Test 1: Missing Yahoo Finance source timestamp
# ─────────────────────────────────────────────────────────────────────────────
def test_scenario_1_missing_source_timestamp():
    adapter = YFinanceAdapter(cache_ttl=10)

    # FastInfo without regular_market_time, info without regularMarketTime, empty 1m history
    mock_fast_info = DummyFastInfo(last_price=2450.0, prev_close=2440.0)

    mock_ticker = MagicMock()
    mock_ticker.fast_info = mock_fast_info
    mock_ticker.info = {}  # No regularMarketTime
    mock_ticker.history.return_value = pd.DataFrame()  # No 1m history

    with patch("yfinance.Ticker", return_value=mock_ticker):
        with patch(
            "app.core.market_data.session.MarketSessionManager.get_market_session_status",
            return_value={"is_open": True, "status": "REGULAR_OPEN"},
        ):
            quote = adapter.get_market_quote("INFY.NS")

    assert quote["timestamp_type"] == "UNVERIFIED_SOURCE"
    assert quote["source_timestamp_utc"] is None
    assert quote["source_timestamp_ist"] is None
    assert quote["data_age_seconds"] == -1.0
    assert quote["is_stale"] is True
    assert quote["is_eligible_for_observation"] is False
    assert "Trustworthy source timestamp evidence unavailable" in quote["staleness_reason"]


# ─────────────────────────────────────────────────────────────────────────────
# Test 2: Valid exchange quote timestamp (regularMarketTime)
# ─────────────────────────────────────────────────────────────────────────────
def test_scenario_2_valid_exchange_quote_timestamp():
    adapter = YFinanceAdapter(cache_ttl=10)

    now_epoch = time.time()
    trade_epoch = now_epoch - 300  # 5 minutes old

    mock_fast_info = DummyFastInfo(last_price=2450.0, prev_close=2440.0)

    mock_ticker = MagicMock()
    mock_ticker.fast_info = mock_fast_info
    mock_ticker.info = {"regularMarketTime": trade_epoch}

    with patch("yfinance.Ticker", return_value=mock_ticker):
        with patch(
            "app.core.market_data.session.MarketSessionManager.get_market_session_status",
            return_value={"is_open": True, "status": "REGULAR_OPEN"},
        ):
            quote = adapter.get_market_quote("TCS.NS")

    assert quote["timestamp_type"] == "EXCHANGE_QUOTE"
    assert quote["is_bar_complete"] is True
    assert quote["is_stale"] is False
    assert quote["is_eligible_for_observation"] is True
    assert quote["feed_status"] == "ONLINE_EXTERNAL_DELAYED"
    assert quote["data_age_seconds"] == pytest.approx(300, abs=5)
    assert quote["source_timestamp_utc"] is not None
    assert quote["source_timestamp_ist"] is not None


# ─────────────────────────────────────────────────────────────────────────────
# Test 3: Valid completed intraday bar timestamp (fetch_epoch >= bar_epoch + 60)
# ─────────────────────────────────────────────────────────────────────────────
def test_scenario_3_completed_intraday_bar_timestamp():
    adapter = YFinanceAdapter(cache_ttl=10)

    fetch_epoch = time.time()
    bar_epoch = fetch_epoch - 120  # Bar started 2 minutes ago (now fully formed)
    bar_ts = pd.Timestamp.fromtimestamp(bar_epoch, tz=IST_TZ)

    mock_fast_info = DummyFastInfo(last_price=1500.0, prev_close=1490.0)

    df_1m = pd.DataFrame(
        {"Close": [1500.0], "Open": [1495.0], "High": [1505.0], "Low": [1490.0], "Volume": [1000]},
        index=[bar_ts],
    )

    mock_ticker = MagicMock()
    mock_ticker.fast_info = mock_fast_info
    mock_ticker.info = {}
    mock_ticker.history.return_value = df_1m

    with patch("yfinance.Ticker", return_value=mock_ticker):
        with patch(
            "app.core.market_data.session.MarketSessionManager.get_market_session_status",
            return_value={"is_open": True, "status": "REGULAR_OPEN"},
        ):
            quote = adapter.get_market_quote("HDFCBANK.NS")

    assert quote["timestamp_type"] == "INTRADAY_BAR"
    assert quote["bar_interval_seconds"] == 60
    assert quote["is_bar_complete"] is True
    assert quote["is_stale"] is False
    assert quote["is_eligible_for_observation"] is True
    assert quote["data_age_seconds"] == pytest.approx(120, abs=5)


# ─────────────────────────────────────────────────────────────────────────────
# Test 4: Incomplete intraday bar (fetch_epoch < bar_epoch + 60)
# ─────────────────────────────────────────────────────────────────────────────
def test_scenario_4_incomplete_intraday_bar_rejected():
    adapter = YFinanceAdapter(cache_ttl=10)

    fetch_epoch = time.time()
    bar_epoch = fetch_epoch - 15  # Bar started only 15 seconds ago (forming)
    bar_ts = pd.Timestamp.fromtimestamp(bar_epoch, tz=IST_TZ)

    mock_fast_info = DummyFastInfo(last_price=1500.0, prev_close=1490.0)

    df_1m = pd.DataFrame(
        {"Close": [1500.0], "Open": [1495.0], "High": [1505.0], "Low": [1490.0], "Volume": [500]},
        index=[bar_ts],
    )

    mock_ticker = MagicMock()
    mock_ticker.fast_info = mock_fast_info
    mock_ticker.info = {}
    mock_ticker.history.return_value = df_1m

    with patch("yfinance.Ticker", return_value=mock_ticker):
        with patch(
            "app.core.market_data.session.MarketSessionManager.get_market_session_status",
            return_value={"is_open": True, "status": "REGULAR_OPEN"},
        ):
            quote = adapter.get_market_quote("HDFCBANK.NS")

    assert quote["timestamp_type"] == "INTRADAY_BAR"
    assert quote["is_bar_complete"] is False
    assert quote["is_stale"] is True
    assert quote["is_eligible_for_observation"] is False
    assert "Incomplete/forming intraday candle bar" in quote["staleness_reason"]


# ─────────────────────────────────────────────────────────────────────────────
# Test 5: Material data gap detection (>= 3 missing candles) in validator
# ─────────────────────────────────────────────────────────────────────────────
def test_scenario_5_material_gaps_in_validator():
    base_ts = pd.Timestamp("2026-11-20 10:00:00", tz="Asia/Kolkata")
    idx = [
        base_ts,
        base_ts + pd.Timedelta(minutes=1),
        base_ts + pd.Timedelta(minutes=2),
        base_ts + pd.Timedelta(minutes=3),
        # Gap of 5 minutes (missing 10:04, 10:05, 10:06, 10:07)
        base_ts + pd.Timedelta(minutes=8),
        base_ts + pd.Timedelta(minutes=9),
        base_ts + pd.Timedelta(minutes=10),
    ]
    df = pd.DataFrame(
        {
            "Open": [100.0] * len(idx),
            "High": [105.0] * len(idx),
            "Low": [95.0] * len(idx),
            "Close": [102.0] * len(idx),
            "Volume": [1000] * len(idx),
        },
        index=idx,
    )

    clean_df, audit = MarketDataValidator.clean_and_validate_ohlcv(df, symbol="TEST.NS")

    assert audit["has_material_gaps"] is True
    assert audit["max_consecutive_missing"] >= 3
    assert audit["is_observation_eligible"] is False
    assert audit["data_quality_grade"] == "REJECTED_FOR_OBSERVATION"
    assert any("Material data gap" in r for r in audit["degradation_reasons"])


# ─────────────────────────────────────────────────────────────────────────────
# Test 6: Duplicate and out-of-order candles in validator
# ─────────────────────────────────────────────────────────────────────────────
def test_scenario_6_duplicate_and_out_of_order_candles():
    base_ts = pd.Timestamp("2026-11-20 10:00:00", tz="Asia/Kolkata")
    t0 = base_ts
    t1 = base_ts + pd.Timedelta(minutes=1)
    t2 = base_ts + pd.Timedelta(minutes=2)

    # Scrambled order with duplicate t1
    idx = [t1, t0, t2, t1]
    df = pd.DataFrame(
        {
            "Open": [101.0, 100.0, 102.0, 101.5],
            "High": [106.0, 105.0, 107.0, 106.5],
            "Low": [96.0, 95.0, 97.0, 96.5],
            "Close": [103.0, 102.0, 104.0, 103.5],
            "Volume": [1000, 1000, 1000, 1000],
        },
        index=idx,
    )

    clean_df, audit = MarketDataValidator.clean_and_validate_ohlcv(df, symbol="TEST.NS")

    assert audit["out_of_order_count"] >= 1
    assert audit["duplicates_removed"] == 1
    assert clean_df.index.is_monotonic_increasing is True
    assert len(clean_df) == 3


# ─────────────────────────────────────────────────────────────────────────────
# Test 7: Invalid OHLC relationships (High < Open or Low > Close)
# ─────────────────────────────────────────────────────────────────────────────
def test_scenario_7_invalid_ohlc_relationships():
    base_ts = pd.Timestamp("2026-11-20 10:00:00", tz="Asia/Kolkata")
    idx = [base_ts + pd.Timedelta(minutes=i) for i in range(5)]
    df = pd.DataFrame(
        {
            "Open": [100.0, 100.0, 100.0, 100.0, 100.0],
            "High": [90.0, 110.0, 110.0, 110.0, 110.0],   # Row 0: High (90) < Open (100) -> invalid
            "Low": [95.0, 105.0, 95.0, 95.0, 95.0],      # Row 1: Low (105) > Open/Close (100) -> invalid
            "Close": [100.0, 100.0, 100.0, 100.0, 100.0],
            "Volume": [1000, 1000, 1000, 1000, 1000],
        },
        index=idx,
    )

    clean_df, audit = MarketDataValidator.clean_and_validate_ohlcv(df, symbol="TEST.NS")

    assert audit["invalid_high_count"] >= 1
    assert audit["invalid_low_count"] >= 1
    assert audit["anomalies_corrected"] >= 2
    # Ensure all Highs in cleaned data are >= max(Open, Close)
    assert (clean_df["High"] >= clean_df[["Open", "Close"]].max(axis=1)).all()
    # Ensure all Lows in cleaned data are <= min(Open, Close)
    assert (clean_df["Low"] <= clean_df[["Open", "Close"]].min(axis=1)).all()


# ─────────────────────────────────────────────────────────────────────────────
# Test 8: Cached quote age dynamically recalculates while preserving source_timestamp
# ─────────────────────────────────────────────────────────────────────────────
def test_scenario_8_cached_quote_age_recalculation():
    adapter = YFinanceAdapter(cache_ttl=60)

    t0 = 1763700000.0  # arbitrary fixed epoch
    source_epoch = t0 - 200.0  # source was 200 seconds before t0

    mock_fast_info = DummyFastInfo(last_price=2500.0, prev_close=2490.0)

    mock_ticker = MagicMock()
    mock_ticker.fast_info = mock_fast_info
    mock_ticker.info = {"regularMarketTime": source_epoch}

    # Fetch 1 at time t0
    with patch("time.time", return_value=t0):
        with patch("yfinance.Ticker", return_value=mock_ticker):
            with patch(
                "app.core.market_data.session.MarketSessionManager.get_market_session_status",
                return_value={"is_open": True, "status": "REGULAR_OPEN"},
            ):
                quote1 = adapter.get_market_quote("RELIANCE.NS")

    assert quote1["is_from_cache"] is False
    assert quote1["data_age_seconds"] == pytest.approx(200.0, abs=1)
    original_source_utc = quote1["source_timestamp_utc"]

    # Fetch 2 at time t0 + 40 (within 60s cache TTL)
    t1 = t0 + 40.0
    with patch("time.time", return_value=t1):
        with patch(
            "app.core.market_data.session.MarketSessionManager.get_market_session_status",
            return_value={"is_open": True, "status": "REGULAR_OPEN"},
        ):
            quote2 = adapter.get_market_quote("RELIANCE.NS")

    assert quote2["is_from_cache"] is True
    # Source timestamp unchanged
    assert quote2["source_timestamp_utc"] == original_source_utc
    # Data age dynamically increased by 40s (now 240s)
    assert quote2["data_age_seconds"] == pytest.approx(240.0, abs=1)


# ─────────────────────────────────────────────────────────────────────────────
# Test 9: Stale cached quote rejection (> 1800s during open market)
# ─────────────────────────────────────────────────────────────────────────────
def test_scenario_9_stale_cached_quote_rejection():
    adapter = YFinanceAdapter(cache_ttl=3600)  # long TTL to test freshness threshold

    t0 = 1763700000.0
    source_epoch = t0 - 100.0

    mock_fast_info = DummyFastInfo(last_price=2500.0, prev_close=2490.0)

    mock_ticker = MagicMock()
    mock_ticker.fast_info = mock_fast_info
    mock_ticker.info = {"regularMarketTime": source_epoch}

    # Fetch 1 at time t0
    with patch("time.time", return_value=t0):
        with patch("yfinance.Ticker", return_value=mock_ticker):
            with patch(
                "app.core.market_data.session.MarketSessionManager.get_market_session_status",
                return_value={"is_open": True, "status": "REGULAR_OPEN"},
            ):
                quote1 = adapter.get_market_quote("RELIANCE.NS")

    assert quote1["is_eligible_for_observation"] is True

    # Read from cache 2000 seconds later (source age = 2100s > 1800s)
    t2 = t0 + 2000.0
    with patch("time.time", return_value=t2):
        with patch(
            "app.core.market_data.session.MarketSessionManager.get_market_session_status",
            return_value={"is_open": True, "status": "REGULAR_OPEN"},
        ):
            quote2 = adapter.get_market_quote("RELIANCE.NS")

    assert quote2["is_from_cache"] is True
    assert quote2["data_age_seconds"] == pytest.approx(2100.0, abs=1)
    assert quote2["is_stale"] is True
    assert quote2["is_eligible_for_observation"] is False
    assert quote2["feed_status"] == "STALE_DATA_DETECTED"
    assert "exceeded 30-minute freshness threshold" in quote2["staleness_reason"]


# ─────────────────────────────────────────────────────────────────────────────
# Test 10: Synthetic fallback remains strictly ineligible
# ─────────────────────────────────────────────────────────────────────────────
def test_scenario_10_synthetic_fallback_remains_ineligible():
    adapter = YFinanceAdapter(cache_ttl=10)

    # Force yfinance failure
    with patch("yfinance.Ticker", side_effect=RuntimeError("DNS network timeout")):
        quote = adapter.get_market_quote("SBIN.NS")

    assert quote["source"] == "SYNTHETIC_FALLBACK"
    assert quote["classification"] == "SYNTHETIC_FALLBACK"
    assert quote["is_simulated"] is True
    assert quote["is_eligible_for_observation"] is False
    assert quote["timestamp_type"] == "SYNTHETIC_FALLBACK"
    assert quote["feed_status"] == "OUTAGE_FALLBACK_ACTIVE"
    assert "DNS network timeout" in quote["fallback_reason"]


# ─────────────────────────────────────────────────────────────────────────────
# Phase 8 Task 4: Future Timestamp Protection Tests (1s, 30s, 61s, Current, Cached)
# ─────────────────────────────────────────────────────────────────────────────

def test_future_timestamp_1s_rejected():
    """A timestamp 1 second in the future must be rejected as future-dated and ineligible."""
    adapter = YFinanceAdapter(cache_ttl=10, clock_skew_tolerance=0.0)
    now_epoch = time.time()
    future_epoch = now_epoch + 1.0

    mock_fast_info = DummyFastInfo(last_price=2500.0, prev_close=2490.0)
    mock_ticker = MagicMock()
    mock_ticker.fast_info = mock_fast_info
    mock_ticker.info = {"regularMarketTime": future_epoch}

    with patch("yfinance.Ticker", return_value=mock_ticker):
        with patch(
            "app.core.market_data.session.MarketSessionManager.get_market_session_status",
            return_value={"is_open": True, "status": "REGULAR_OPEN"},
        ):
            quote = adapter.get_market_quote("RELIANCE.NS")

    assert quote["is_stale"] is True
    assert quote["is_eligible_for_observation"] is False
    assert quote["data_age_seconds"] < 0
    assert "Future-dated source timestamp detected" in quote["staleness_reason"]


def test_future_timestamp_30s_rejected():
    """A timestamp 30 seconds in the future must be rejected instead of clamping to zero."""
    adapter = YFinanceAdapter(cache_ttl=10, clock_skew_tolerance=0.0)
    now_epoch = time.time()
    future_epoch = now_epoch + 30.0

    mock_fast_info = DummyFastInfo(last_price=2500.0, prev_close=2490.0)
    mock_ticker = MagicMock()
    mock_ticker.fast_info = mock_fast_info
    mock_ticker.info = {"regularMarketTime": future_epoch}

    with patch("yfinance.Ticker", return_value=mock_ticker):
        with patch(
            "app.core.market_data.session.MarketSessionManager.get_market_session_status",
            return_value={"is_open": True, "status": "REGULAR_OPEN"},
        ):
            quote = adapter.get_market_quote("RELIANCE.NS")

    assert quote["is_stale"] is True
    assert quote["is_eligible_for_observation"] is False
    assert quote["data_age_seconds"] == pytest.approx(-30.0, abs=1)
    assert "Future-dated source timestamp detected" in quote["staleness_reason"]


def test_future_timestamp_61s_rejected():
    """A timestamp 61 seconds in the future must be rejected."""
    adapter = YFinanceAdapter(cache_ttl=10, clock_skew_tolerance=0.0)
    now_epoch = time.time()
    future_epoch = now_epoch + 61.0

    mock_fast_info = DummyFastInfo(last_price=2500.0, prev_close=2490.0)
    mock_ticker = MagicMock()
    mock_ticker.fast_info = mock_fast_info
    mock_ticker.info = {"regularMarketTime": future_epoch}

    with patch("yfinance.Ticker", return_value=mock_ticker):
        with patch(
            "app.core.market_data.session.MarketSessionManager.get_market_session_status",
            return_value={"is_open": True, "status": "REGULAR_OPEN"},
        ):
            quote = adapter.get_market_quote("RELIANCE.NS")

    assert quote["is_stale"] is True
    assert quote["is_eligible_for_observation"] is False
    assert quote["data_age_seconds"] == pytest.approx(-61.0, abs=1)
    assert "Future-dated source timestamp detected" in quote["staleness_reason"]


def test_valid_current_timestamp_eligible():
    """A current timestamp in the past (e.g. 60 seconds old) during regular market hours qualifies."""
    adapter = YFinanceAdapter(cache_ttl=10, clock_skew_tolerance=0.0)
    now_epoch = time.time()
    valid_past_epoch = now_epoch - 60.0

    mock_fast_info = DummyFastInfo(last_price=2500.0, prev_close=2490.0)
    mock_ticker = MagicMock()
    mock_ticker.fast_info = mock_fast_info
    mock_ticker.info = {"regularMarketTime": valid_past_epoch}

    with patch("yfinance.Ticker", return_value=mock_ticker):
        with patch(
            "app.core.market_data.session.MarketSessionManager.get_market_session_status",
            return_value={"is_open": True, "status": "REGULAR_OPEN"},
        ):
            quote = adapter.get_market_quote("RELIANCE.NS")

    assert quote["is_stale"] is False
    assert quote["is_eligible_for_observation"] is True
    assert quote["data_age_seconds"] == pytest.approx(60.0, abs=2)
    assert quote["timestamp_type"] == "EXCHANGE_QUOTE"


def test_cached_future_timestamp_rejected():
    """Cached quote with future source timestamp must be rejected on cache read."""
    adapter = YFinanceAdapter(cache_ttl=60, clock_skew_tolerance=0.0)
    t0 = 1763700000.0
    # Provider supplied timestamp 15s in the future at t0
    future_epoch = t0 + 15.0

    mock_fast_info = DummyFastInfo(last_price=2500.0, prev_close=2490.0)
    mock_ticker = MagicMock()
    mock_ticker.fast_info = mock_fast_info
    mock_ticker.info = {"regularMarketTime": future_epoch}

    with patch("time.time", return_value=t0):
        with patch("yfinance.Ticker", return_value=mock_ticker):
            with patch(
                "app.core.market_data.session.MarketSessionManager.get_market_session_status",
                return_value={"is_open": True, "status": "REGULAR_OPEN"},
            ):
                quote1 = adapter.get_market_quote("RELIANCE.NS")

    assert quote1["is_eligible_for_observation"] is False

    # Read from cache 5 seconds later (time = t0 + 5, but source is still t0 + 15, so 10s in future)
    t1 = t0 + 5.0
    with patch("time.time", return_value=t1):
        with patch(
            "app.core.market_data.session.MarketSessionManager.get_market_session_status",
            return_value={"is_open": True, "status": "REGULAR_OPEN"},
        ):
            quote2 = adapter.get_market_quote("RELIANCE.NS")

    assert quote2["is_from_cache"] is True
    assert quote2["is_stale"] is True
    assert quote2["is_eligible_for_observation"] is False
    assert "Future-dated cached source timestamp detected" in quote2["staleness_reason"]


# ─────────────────────────────────────────────────────────────────────────────
# Phase 8 Task 4: Snapshot OHLCV Quality & EOD Qualification Tests
# ─────────────────────────────────────────────────────────────────────────────

from datetime import date
from sqlalchemy.orm import Session
from app.core.analytics.observation_framework import ObservationFramework


def _make_daily_ohlcv(target_date: date, quality: str = "PRISTINE") -> pd.DataFrame:
    """Generate deterministic 5-day daily OHLCV series for testing EOD validation."""
    base_ts = pd.Timestamp(target_date) - pd.Timedelta(days=4)
    dates = [base_ts + pd.Timedelta(days=i) for i in range(5)]
    # Ensure final candle date exactly matches target_date
    dates[-1] = pd.Timestamp(target_date)

    if quality == "PRISTINE":
        df = pd.DataFrame(
            {
                "Open": [100.0, 102.0, 101.0, 103.0, 104.0],
                "High": [105.0, 106.0, 105.0, 107.0, 108.0],
                "Low": [98.0, 99.0, 100.0, 101.0, 102.0],
                "Close": [102.0, 101.0, 103.0, 104.0, 106.0],
                "Volume": [10000, 12000, 11000, 13000, 15000],
            },
            index=dates,
        )
    elif quality == "DEGRADED":
        # Minor anomaly in row 0: High < Open (1-2 anomalies corrected, rate <= 5%)
        df = pd.DataFrame(
            {
                "Open": [100.0, 102.0, 101.0, 103.0, 104.0],
                "High": [95.0, 106.0, 105.0, 107.0, 108.0],  # row 0 High invalid
                "Low": [98.0, 99.0, 100.0, 101.0, 102.0],
                "Close": [102.0, 101.0, 103.0, 104.0, 106.0],
                "Volume": [10000, 12000, 11000, 13000, 15000],
            },
            index=dates,
        )
    elif quality == "REJECTED":
        # Material gap / 3+ missing candles
        jump_dates = [
            dates[0],
            dates[0] + pd.Timedelta(days=1),
            dates[0] + pd.Timedelta(days=20),  # Material gap > 4 days
            dates[0] + pd.Timedelta(days=21),
            pd.Timestamp(target_date),
        ]
        df = pd.DataFrame(
            {
                "Open": [100.0] * 5,
                "High": [105.0] * 5,
                "Low": [95.0] * 5,
                "Close": [102.0] * 5,
                "Volume": [10000] * 5,
            },
            index=jump_dates,
        )
    return df


class MockExternalProviderWithOHLCV:
    """Mock external provider for deterministic snapshot testing."""
    def __init__(
        self,
        quality: str = "PRISTINE",
        is_external: bool = True,
        feed_type: str = "EXTERNAL_DELAYED_15MIN",
        is_eod_finalized: bool = True,
        has_finalization_evidence: bool = True,
    ):
        self.quality = quality
        self.is_external = is_external
        self.feed_type = feed_type
        self.is_eod_finalized = is_eod_finalized
        self.has_finalization_evidence = has_finalization_evidence

    def get_feed_health(self):
        return {
            "provider_name": "MockExternalProvider",
            "is_external": self.is_external,
            "feed_type": self.feed_type,
            "status": "HEALTHY_EXTERNAL" if self.is_external else "DEGRADED_USING_FALLBACK",
            "is_connected": True,
            "total_outages_detected": 0,
        }

    def get_historical_data(self, symbol: str, period: str = "5d", interval: str = "1d"):
        # Target date Wednesday 2026-11-25
        return _make_daily_ohlcv(date(2026, 11, 25), quality=self.quality)

    def get_eod_finalization_evidence(self, target_date=None, symbols=None):
        t_date = target_date or date(2026, 11, 25)
        sym_list = symbols or ["RELIANCE.NS", "TCS.NS", "HDFCBANK.NS"]
        is_valid = bool(self.is_eod_finalized and self.has_finalization_evidence)
        artifact_raw = f"NSE_OFFICIAL_SETTLEMENT_{t_date.isoformat()}".encode("utf-8")
        sha = hashlib.sha256(artifact_raw).hexdigest()

        settlement_data = {}
        for sym in sym_list:
            if is_valid:
                settlement_data[sym] = {
                    "series": "EQ",
                    "official_close_price": 106.0,
                    "last_traded_price": 106.0,
                    "is_adjusted": False,
                    "corporate_action_factor": 1.0,
                }
            else:
                settlement_data[sym] = False

        return {
            "exchange": "NSE",
            "target_date": t_date,
            "record_id": f"NSE_CM_BHAV_{t_date.strftime('%Y%m%d')}.csv",
            "source_identity": "NSE_BHAVCOPY_REGULATORY_CLEARING",
            "authentication_method": "DIGITAL_SIGNATURE",
            "authenticity_signature": "TEST_VALID_AUTH_SECRET_2026",
            "raw_artifact_bytes": artifact_raw,
            "artifact_hash_sha256": sha,
            "published_at_utc": datetime.datetime(t_date.year, t_date.month, t_date.day, 11, 0, 0, tzinfo=datetime.timezone.utc),
            "status": "FINALIZED" if is_valid else "UNFINALIZED",
            "symbols_settlement_data": settlement_data,
            "is_finalized": self.is_eod_finalized,
            "has_evidence": self.has_finalization_evidence,
            "rejection_reason": None if is_valid else "Provider finalization evidence indicates unverified status.",
        }


def test_pristine_external_data_snapshot_qualifies(db: Session, monkeypatch):
    """PRISTINE external OHLCV on an ordinary trading day qualifies under configured verifier."""
    test_date = date(2026, 11, 25)  # Wednesday
    provider = MockExternalProviderWithOHLCV(quality="PRISTINE")

    monkeypatch.setattr(
        "app.core.analytics.observation_framework.get_market_data_provider",
        lambda: provider,
    )

    snapshot = ObservationFramework.record_daily_snapshot(db, snapshot_date=test_date, verifier=ConfiguredTestVerifier())
    assert snapshot.is_valid_trading_day is True
    assert snapshot.is_synthetic is False
    assert snapshot.trading_day_number >= 1


def test_degraded_external_data_snapshot_cannot_qualify(db: Session, monkeypatch):
    """DEGRADED data cannot qualify for verified observation or increment the counter."""
    test_date = date(2026, 11, 25)
    provider = MockExternalProviderWithOHLCV(quality="DEGRADED")

    monkeypatch.setattr(
        "app.core.analytics.observation_framework.get_market_data_provider",
        lambda: provider,
    )

    snapshot = ObservationFramework.record_daily_snapshot(db, snapshot_date=test_date)
    assert snapshot.is_valid_trading_day is False
    assert "Data quality validation failed" in (snapshot.outage_warning or "")
    assert "DEGRADED" in (snapshot.notes or "")


def test_rejected_for_observation_data_snapshot_cannot_qualify(db: Session, monkeypatch):
    """REJECTED_FOR_OBSERVATION data cannot qualify or increment the counter."""
    test_date = date(2026, 11, 25)
    provider = MockExternalProviderWithOHLCV(quality="REJECTED")

    monkeypatch.setattr(
        "app.core.analytics.observation_framework.get_market_data_provider",
        lambda: provider,
    )

    snapshot = ObservationFramework.record_daily_snapshot(db, snapshot_date=test_date)
    assert snapshot.is_valid_trading_day is False
    assert "Data quality validation failed" in (snapshot.outage_warning or "")


def test_synthetic_fallback_snapshot_cannot_qualify(db: Session, monkeypatch):
    """Synthetic fallback feed is strictly rejected from qualifying."""
    test_date = date(2026, 11, 25)
    provider = MockExternalProviderWithOHLCV(quality="PRISTINE", is_external=False, feed_type="SYNTHETIC_MOCK")

    monkeypatch.setattr(
        "app.core.analytics.observation_framework.get_market_data_provider",
        lambda: provider,
    )

    snapshot = ObservationFramework.record_daily_snapshot(db, snapshot_date=test_date)
    assert snapshot.is_valid_trading_day is False
    assert snapshot.is_synthetic is True
    assert "Synthetic fallback or mock feed active" in (snapshot.outage_warning or "")


def test_missing_timestamp_snapshot_cannot_qualify(db: Session, monkeypatch):
    """Provider returning empty/missing historical data cannot qualify."""
    test_date = date(2026, 11, 25)

    class EmptyProvider:
        def get_feed_health(self):
            return {"provider_name": "YFinanceAdapter", "is_external": True, "feed_type": "EXTERNAL", "status": "HEALTHY"}

        def get_historical_data(self, sym, period="5d", interval="1d"):
            return pd.DataFrame()  # Missing/empty series

    monkeypatch.setattr(
        "app.core.analytics.observation_framework.get_market_data_provider",
        lambda: EmptyProvider(),
    )

    snapshot = ObservationFramework.record_daily_snapshot(db, snapshot_date=test_date)
    assert snapshot.is_valid_trading_day is False
    assert "Data quality validation failed" in (snapshot.outage_warning or "")


def test_duplicate_snapshots_same_date_cannot_increment_twice(db: Session, monkeypatch):
    """Recording snapshot multiple times on the same date updates in-place and cannot increment count twice."""
    test_date = date(2026, 11, 25)
    provider = MockExternalProviderWithOHLCV(quality="PRISTINE")

    monkeypatch.setattr(
        "app.core.analytics.observation_framework.get_market_data_provider",
        lambda: provider,
    )

    # First record
    snap1 = ObservationFramework.record_daily_snapshot(db, snapshot_date=test_date, notes="First record", verifier=ConfiguredTestVerifier())
    num1 = snap1.trading_day_number

    # Second record on same date
    snap2 = ObservationFramework.record_daily_snapshot(db, snapshot_date=test_date, notes="Second record", verifier=ConfiguredTestVerifier())
    num2 = snap2.trading_day_number

    # Verify ID is the same (updated in-place) and trading day number didn't inflate
    assert snap1.id == snap2.id
    assert num1 == num2
    progress = ObservationFramework.get_progress_summary(db)
    assert progress["valid_observation_days"] == 1


# ─────────────────────────────────────────────────────────────────────────────
# Phase 8 Task 6: EOD Finalization, Timezone Boundary, and Multi-Symbol Tests
# ─────────────────────────────────────────────────────────────────────────────

def test_previous_day_candle_rejected(db: Session, monkeypatch):
    """When provider has not yet published today's candle (latest is yesterday), snapshot is rejected."""
    test_date = date(2026, 11, 25)

    class PreviousDayProvider:
        def get_feed_health(self):
            return {"provider_name": "YFinanceAdapter", "is_external": True, "feed_type": "EXTERNAL", "status": "HEALTHY"}

        def get_historical_data(self, sym, period="5d", interval="1d"):
            # Latest candle is yesterday (2026-11-24)
            return _make_daily_ohlcv(date(2026, 11, 24), quality="PRISTINE")

    monkeypatch.setattr(
        "app.core.analytics.observation_framework.get_market_data_provider",
        lambda: PreviousDayProvider(),
    )

    snapshot = ObservationFramework.record_daily_snapshot(db, snapshot_date=test_date)
    assert snapshot.is_valid_trading_day is False
    assert "not yet available" in (snapshot.notes or "")


def test_today_candle_incomplete_status_rejected(db: Session, monkeypatch):
    """When provider explicitly reports EOD daily candle is incomplete or forming, snapshot is rejected."""
    test_date = date(2026, 11, 25)

    class IncompleteProvider(MockExternalProviderWithOHLCV):
        def __init__(self):
            super().__init__(quality="PRISTINE")
            self.is_eod_finalized = False  # Incomplete/forming session

    monkeypatch.setattr(
        "app.core.analytics.observation_framework.get_market_data_provider",
        lambda: IncompleteProvider(),
    )

    snapshot = ObservationFramework.record_daily_snapshot(db, snapshot_date=test_date)
    assert snapshot.is_valid_trading_day is False
    assert "incomplete or unfinalized" in (snapshot.notes or "")


def test_today_complete_looking_candle_without_finalization_evidence_rejected(db: Session, monkeypatch):
    """When provider lacks exchange finalization evidence, snapshot is rejected from incrementing counter."""
    test_date = date(2026, 11, 25)

    class UnfinalizedProvider(MockExternalProviderWithOHLCV):
        def __init__(self):
            super().__init__(quality="PRISTINE")
            self.has_finalization_evidence = False  # Missing Bhavcopy finalization proof

    monkeypatch.setattr(
        "app.core.analytics.observation_framework.get_market_data_provider",
        lambda: UnfinalizedProvider(),
    )

    snapshot = ObservationFramework.record_daily_snapshot(db, snapshot_date=test_date)
    assert snapshot.is_valid_trading_day is False
    assert "lacks exchange finalization evidence" in (snapshot.notes or "")


def test_future_dated_daily_candle_rejected(db: Session, monkeypatch):
    """When provider returns a future-dated daily candle, snapshot is rejected."""
    test_date = date(2026, 11, 25)

    class FutureDateProvider:
        def get_feed_health(self):
            return {"provider_name": "YFinanceAdapter", "is_external": True, "feed_type": "EXTERNAL", "status": "HEALTHY"}

        def get_historical_data(self, sym, period="5d", interval="1d"):
            # Latest candle is tomorrow (2026-11-26)
            return _make_daily_ohlcv(date(2026, 11, 26), quality="PRISTINE")

    monkeypatch.setattr(
        "app.core.analytics.observation_framework.get_market_data_provider",
        lambda: FutureDateProvider(),
    )

    snapshot = ObservationFramework.record_daily_snapshot(db, snapshot_date=test_date)
    assert snapshot.is_valid_trading_day is False
    assert "Future-dated daily candle detected" in (snapshot.notes or "")


def test_timezone_date_boundary_handling(db: Session, monkeypatch):
    """Candle timestamp with UTC offset (18:30 UTC = 00:00 IST next day) maps to correct Indian session date."""
    test_date = date(2026, 11, 25)

    class TimezoneBoundaryProvider:
        is_eod_finalized = True
        has_finalization_evidence = True

        def get_feed_health(self):
            return {"provider_name": "VerifiedExternalProvider", "is_external": True, "feed_type": "EXTERNAL", "status": "HEALTHY"}

        def get_historical_data(self, sym, period="5d", interval="1d"):
            # UTC timestamp at 18:30 on Nov 24 == Nov 25 00:00 IST
            ts_utc = pd.Timestamp("2026-11-24 18:30:00", tz="UTC")
            dates = [
                ts_utc - pd.Timedelta(days=4),
                ts_utc - pd.Timedelta(days=3),
                ts_utc - pd.Timedelta(days=2),
                ts_utc - pd.Timedelta(days=1),
                ts_utc,
            ]
            return pd.DataFrame(
                {
                    "Open": [100.0, 101.0, 102.0, 103.0, 104.0],
                    "High": [105.0, 106.0, 107.0, 108.0, 109.0],
                    "Low": [98.0, 99.0, 100.0, 101.0, 102.0],
                    "Close": [103.0, 104.0, 105.0, 106.0, 107.0],
                    "Volume": [10000, 10000, 10000, 10000, 10000],
                },
                index=dates,
            )

        def get_eod_finalization_evidence(self, target_date=None, symbols=None):
            t_date = target_date or date(2026, 11, 25)
            sym_list = symbols or ["RELIANCE.NS", "TCS.NS", "HDFCBANK.NS"]
            raw_bytes = f"NSE_CLEARING_{t_date.isoformat()}".encode("utf-8")
            sha = hashlib.sha256(raw_bytes).hexdigest()
            return {
                "exchange": "NSE",
                "target_date": t_date,
                "record_id": f"NSE_CM_BHAV_{t_date.strftime('%Y%m%d')}.csv",
                "source_identity": "NSE_BHAVCOPY_REGULATORY_CLEARING",
                "authentication_method": "DIGITAL_SIGNATURE",
                "authenticity_signature": "TEST_VALID_AUTH_SECRET_2026",
                "raw_artifact_bytes": raw_bytes,
                "artifact_hash_sha256": sha,
                "published_at_utc": datetime.datetime(t_date.year, t_date.month, t_date.day, 11, 0, 0, tzinfo=datetime.timezone.utc),
                "status": "FINALIZED",
                "symbols_settlement_data": {
                    sym: {
                        "series": "EQ",
                        "official_close_price": 107.0,
                        "last_traded_price": 107.0,
                        "is_adjusted": False,
                        "corporate_action_factor": 1.0,
                    }
                    for sym in sym_list
                },
                "is_finalized": True,
                "has_evidence": True,
            }

    monkeypatch.setattr(
        "app.core.analytics.observation_framework.get_market_data_provider",
        lambda: TimezoneBoundaryProvider(),
    )

    snapshot = ObservationFramework.record_daily_snapshot(db, snapshot_date=test_date, verifier=ConfiguredTestVerifier())
    # Correctly parsed in IST timezone to 2026-11-25
    assert snapshot.is_valid_trading_day is True


def test_one_failing_symbol_among_several_rejects_snapshot(db: Session, monkeypatch):
    """If one symbol in the checked set fails validation, the entire snapshot is rejected."""
    test_date = date(2026, 11, 25)

    class MixedQualityProvider:
        is_eod_finalized = True
        has_finalization_evidence = True

        def get_feed_health(self):
            return {"provider_name": "VerifiedExternalProvider", "is_external": True, "feed_type": "EXTERNAL", "status": "HEALTHY"}

        def get_historical_data(self, sym, period="5d", interval="1d"):
            if "RELIANCE" in sym:
                return _make_daily_ohlcv(test_date, quality="PRISTINE")
            elif "TCS" in sym:
                # TCS has zero volume on final candle -> rejected
                df = _make_daily_ohlcv(test_date, quality="PRISTINE")
                df.loc[df.index[-1], "Volume"] = 0
                return df
            return _make_daily_ohlcv(test_date, quality="PRISTINE")

        def get_eod_finalization_evidence(self, target_date=None, symbols=None):
            sym_list = symbols or ["RELIANCE.NS", "TCS.NS", "HDFCBANK.NS"]
            return {
                "target_date": target_date or test_date,
                "is_finalized": True,
                "has_evidence": True,
                "evidence_source": "VerifiedExchangeBhavcopyMock",
                "symbols_evidence": {sym: True for sym in sym_list},
            }

    monkeypatch.setattr(
        "app.core.analytics.observation_framework.get_market_data_provider",
        lambda: MixedQualityProvider(),
    )

    snapshot = ObservationFramework.record_daily_snapshot(db, snapshot_date=test_date)
    assert snapshot.is_valid_trading_day is False
    assert "TCS.NS: Final daily candle has zero or missing volume" in (snapshot.notes or "")


# ─────────────────────────────────────────────────────────────────────────────
# Phase 8 Task 8: Strict Fail-Closed EOD Finalization Evidence Policy Tests
# ─────────────────────────────────────────────────────────────────────────────

def test_task8_both_evidence_attributes_missing_rejected():
    """1. Missing is_eod_finalized and has_finalization_evidence must reject."""
    test_date = date(2026, 11, 20)  # Past regular NSE trading day

    class MissingBothProvider:
        def get_feed_health(self):
            return {"provider_name": "MissingBoth", "is_external": True, "feed_type": "EXTERNAL", "status": "HEALTHY"}

        def get_historical_data(self, sym, period="5d", interval="1d"):
            return _make_daily_ohlcv(test_date, quality="PRISTINE")

    res = ObservationFramework.validate_eod_observation_eligibility(
        provider=MissingBothProvider(),
        target_date=test_date,
        symbols_to_check=["RELIANCE.NS"],
    )
    assert res["is_eligible"] is False
    assert res["data_quality_grade"] == "REJECTED_FOR_OBSERVATION"
    assert any("missing required 'is_eod_finalized'" in r for r in res["rejection_reasons"])
    assert any("missing required 'has_finalization_evidence'" in r for r in res["rejection_reasons"])


def test_task8_both_attributes_false_rejected():
    """2. Both attributes False must reject."""
    test_date = date(2026, 11, 20)

    class FalseBothProvider:
        is_eod_finalized = False
        has_finalization_evidence = False

        def get_feed_health(self):
            return {"provider_name": "FalseBoth", "is_external": True, "feed_type": "EXTERNAL", "status": "HEALTHY"}

        def get_historical_data(self, sym, period="5d", interval="1d"):
            return _make_daily_ohlcv(test_date, quality="PRISTINE")

        def get_eod_finalization_evidence(self, target_date=None, symbols=None):
            return {
                "target_date": target_date,
                "is_finalized": False,
                "has_evidence": False,
                "symbols_evidence": {"RELIANCE.NS": False},
            }

    res = ObservationFramework.validate_eod_observation_eligibility(
        provider=FalseBothProvider(),
        target_date=test_date,
        symbols_to_check=["RELIANCE.NS"],
    )
    assert res["is_eligible"] is False
    assert res["data_quality_grade"] == "REJECTED_FOR_OBSERVATION"
    assert any("incomplete or unfinalized" in r for r in res["rejection_reasons"])
    assert any("lacks exchange finalization evidence" in r for r in res["rejection_reasons"])


def test_task8_both_attributes_none_rejected():
    """3. Both attributes None must reject (fail-closed against non-booleans)."""
    test_date = date(2026, 11, 20)

    class NoneBothProvider:
        is_eod_finalized = None
        has_finalization_evidence = None

        def get_feed_health(self):
            return {"provider_name": "NoneBoth", "is_external": True, "feed_type": "EXTERNAL", "status": "HEALTHY"}

        def get_historical_data(self, sym, period="5d", interval="1d"):
            return _make_daily_ohlcv(test_date, quality="PRISTINE")

    res = ObservationFramework.validate_eod_observation_eligibility(
        provider=NoneBothProvider(),
        target_date=test_date,
        symbols_to_check=["RELIANCE.NS"],
    )
    assert res["is_eligible"] is False
    assert res["data_quality_grade"] == "REJECTED_FOR_OBSERVATION"
    assert any("is_eod_finalized" in r for r in res["rejection_reasons"])
    assert any("has_finalization_evidence" in r for r in res["rejection_reasons"])


def test_task8_only_one_attribute_present_rejected():
    """4. Only one attribute present must reject."""
    test_date = date(2026, 11, 20)

    class OnlyEodTrueProvider:
        is_eod_finalized = True
        # has_finalization_evidence is missing

        def get_feed_health(self):
            return {"provider_name": "OnlyEod", "is_external": True, "feed_type": "EXTERNAL", "status": "HEALTHY"}

        def get_historical_data(self, sym, period="5d", interval="1d"):
            return _make_daily_ohlcv(test_date, quality="PRISTINE")

    class OnlyEvidenceTrueProvider:
        has_finalization_evidence = True
        # is_eod_finalized is missing

        def get_feed_health(self):
            return {"provider_name": "OnlyEvidence", "is_external": True, "feed_type": "EXTERNAL", "status": "HEALTHY"}

        def get_historical_data(self, sym, period="5d", interval="1d"):
            return _make_daily_ohlcv(test_date, quality="PRISTINE")

    res1 = ObservationFramework.validate_eod_observation_eligibility(
        provider=OnlyEodTrueProvider(), target_date=test_date, symbols_to_check=["RELIANCE.NS"]
    )
    assert res1["is_eligible"] is False
    assert any("missing required 'has_finalization_evidence'" in r for r in res1["rejection_reasons"])

    res2 = ObservationFramework.validate_eod_observation_eligibility(
        provider=OnlyEvidenceTrueProvider(), target_date=test_date, symbols_to_check=["RELIANCE.NS"]
    )
    assert res2["is_eligible"] is False
    assert any("missing required 'is_eod_finalized'" in r for r in res2["rejection_reasons"])


def test_task8_both_true_but_no_date_specific_evidence_rejected():
    """5. Both flags True but no date-specific evidence report must reject."""
    test_date = date(2026, 11, 20)

    class FlagsTrueNoEvidenceProvider:
        is_eod_finalized = True
        has_finalization_evidence = True

        def get_feed_health(self):
            return {"provider_name": "FlagsTrueNoEvidence", "is_external": True, "feed_type": "EXTERNAL", "status": "HEALTHY"}

        def get_historical_data(self, sym, period="5d", interval="1d"):
            return _make_daily_ohlcv(test_date, quality="PRISTINE")

        def get_eod_finalization_evidence(self, target_date=None, symbols=None):
            return None  # Missing / None report

    res = ObservationFramework.validate_eod_observation_eligibility(
        provider=FlagsTrueNoEvidenceProvider(),
        target_date=test_date,
        symbols_to_check=["RELIANCE.NS"],
        verifier=ConfiguredTestVerifier(),
    )
    assert res["is_eligible"] is False
    assert res["data_quality_grade"] == "REJECTED_FOR_OBSERVATION"
    assert any("missing, None, or empty finalization evidence report" in r for r in res["rejection_reasons"])


def test_task8_valid_evidence_for_wrong_trading_date_rejected():
    """6. Valid evidence for wrong trading date must reject."""
    test_date = date(2026, 11, 20)  # Requested
    wrong_date = date(2026, 11, 19)  # Evidence is for yesterday

    class WrongDateEvidenceProvider:
        is_eod_finalized = True
        has_finalization_evidence = True

        def get_feed_health(self):
            return {"provider_name": "WrongDate", "is_external": True, "feed_type": "EXTERNAL", "status": "HEALTHY"}

        def get_historical_data(self, sym, period="5d", interval="1d"):
            return _make_daily_ohlcv(test_date, quality="PRISTINE")

        def get_eod_finalization_evidence(self, target_date=None, symbols=None):
            return {
                "target_date": wrong_date,  # Wrong date!
                "is_finalized": True,
                "has_evidence": True,
                "symbols_evidence": {"RELIANCE.NS": True},
            }

    res = ObservationFramework.validate_eod_observation_eligibility(
        provider=WrongDateEvidenceProvider(),
        target_date=test_date,
        symbols_to_check=["RELIANCE.NS"],
        verifier=ConfiguredTestVerifier(),
    )
    assert res["is_eligible"] is False
    assert res["data_quality_grade"] == "REJECTED_FOR_OBSERVATION"
    assert any("Finalization evidence date mismatch" in r for r in res["rejection_reasons"])


def _recent_trading_date() -> date:
    """Return the most recent weekday <= today so EOD freshness checks are deterministic."""
    d = date.today()
    while d.weekday() >= 5:
        d -= datetime.timedelta(days=1)
    return d


def test_task8_valid_evidence_for_requested_date_passes():
    """7. Valid evidence for requested date passes."""
    test_date = _recent_trading_date()

    class ValidEvidenceProvider:
        is_eod_finalized = True
        has_finalization_evidence = True

        def get_feed_health(self):
            return {"provider_name": "ValidProvider", "is_external": True, "feed_type": "EXTERNAL", "status": "HEALTHY"}

        def get_historical_data(self, sym, period="5d", interval="1d"):
            return _make_daily_ohlcv(test_date, quality="PRISTINE")

        def get_eod_finalization_evidence(self, target_date=None, symbols=None):
            sym_list = symbols or ["RELIANCE.NS"]
            raw_bytes = f"NSE_CLEARING_{test_date.isoformat()}".encode("utf-8")
            sha = hashlib.sha256(raw_bytes).hexdigest()
            return {
                "exchange": "NSE",
                "target_date": test_date,
                "record_id": f"NSE_CM_BHAV_{test_date.strftime('%Y%m%d')}.csv",
                "source_identity": "NSE_BHAVCOPY_REGULATORY_CLEARING",
                "authentication_method": "DIGITAL_SIGNATURE",
                "authenticity_signature": "TEST_VALID_AUTH_SECRET_2026",
                "raw_artifact_bytes": raw_bytes,
                "artifact_hash_sha256": sha,
                "published_at_utc": datetime.datetime(test_date.year, test_date.month, test_date.day, 11, 0, 0, tzinfo=datetime.timezone.utc),
                "status": "FINALIZED",
                "symbols_settlement_data": {
                    sym: {
                        "series": "EQ",
                        "official_close_price": 106.0,
                        "last_traded_price": 106.0,
                        "is_adjusted": False,
                        "corporate_action_factor": 1.0,
                    }
                    for sym in sym_list
                },
                "is_finalized": True,
                "has_evidence": True,
            }

    res = ObservationFramework.validate_eod_observation_eligibility(
        provider=ValidEvidenceProvider(),
        target_date=test_date,
        symbols_to_check=["RELIANCE.NS"],
        verifier=ConfiguredTestVerifier(),
    )
    assert res["is_eligible"] is True
    assert res["data_quality_grade"] == "PRISTINE"
    assert len(res["rejection_reasons"]) == 0


def test_task8_production_yfinance_adapter_rejected():
    """8. Production YFinanceAdapter must be rejected for official EOD observation."""
    test_date = date(2026, 11, 20)
    adapter = YFinanceAdapter()

    assert adapter.is_eod_finalized is False
    assert adapter.has_finalization_evidence is False

    ev = adapter.get_eod_finalization_evidence(target_date=test_date, symbols=["RELIANCE.NS"])
    assert ev["is_finalized"] is False
    assert ev["has_evidence"] is False
    assert "delayed vendor feed" in ev["rejection_reason"]

    # Even with mock pristine data, production YFinanceAdapter MUST be rejected
    class YFWithMockData(YFinanceAdapter):
        def get_historical_data(self, sym, period="5d", interval="1d"):
            return _make_daily_ohlcv(test_date, quality="PRISTINE")

    yf_test = YFWithMockData()
    res = ObservationFramework.validate_eod_observation_eligibility(
        provider=yf_test,
        target_date=test_date,
        symbols_to_check=["RELIANCE.NS"],
    )
    assert res["is_eligible"] is False
    assert res["data_quality_grade"] == "REJECTED_FOR_OBSERVATION"
    assert any("Provider explicitly reports EOD daily candle is incomplete or unfinalized" in r for r in res["rejection_reasons"])
    assert any("Provider lacks exchange finalization evidence" in r for r in res["rejection_reasons"])


def test_task8_one_symbol_missing_evidence_among_several_rejected():
    """9. One symbol with missing/false evidence among several symbols must reject."""
    test_date = date(2026, 11, 20)

    class PartialSymbolEvidenceProvider:
        is_eod_finalized = True
        has_finalization_evidence = True

        def get_feed_health(self):
            return {"provider_name": "PartialSymbols", "is_external": True, "feed_type": "EXTERNAL", "status": "HEALTHY"}

        def get_historical_data(self, sym, period="5d", interval="1d"):
            return _make_daily_ohlcv(test_date, quality="PRISTINE")

        def get_eod_finalization_evidence(self, target_date=None, symbols=None):
            return {
                "target_date": test_date,
                "is_finalized": True,
                "has_evidence": True,
                "symbols_evidence": {
                    "RELIANCE.NS": True,
                    "TCS.NS": False,  # Missing evidence for TCS!
                    "HDFCBANK.NS": True,
                },
            }

    res = ObservationFramework.validate_eod_observation_eligibility(
        provider=PartialSymbolEvidenceProvider(),
        target_date=test_date,
        symbols_to_check=["RELIANCE.NS", "TCS.NS", "HDFCBANK.NS"],
        verifier=ConfiguredTestVerifier(),
    )
    assert res["is_eligible"] is False
    assert res["data_quality_grade"] == "REJECTED_FOR_OBSERVATION"
    assert any("TCS.NS: Lacks verified finalization evidence" in r for r in res["rejection_reasons"])


def test_task8_all_symbols_with_valid_evidence_passes():
    """10. All symbols with valid evidence pass."""
    test_date = _recent_trading_date()

    class AllSymbolsValidProvider:
        is_eod_finalized = True
        has_finalization_evidence = True

        def get_feed_health(self):
            return {"provider_name": "AllValid", "is_external": True, "feed_type": "EXTERNAL", "status": "HEALTHY"}

        def get_historical_data(self, sym, period="5d", interval="1d"):
            return _make_daily_ohlcv(test_date, quality="PRISTINE")

        def get_eod_finalization_evidence(self, target_date=None, symbols=None):
            sym_list = symbols or ["RELIANCE.NS", "TCS.NS", "HDFCBANK.NS"]
            raw_bytes = f"NSE_CLEARING_ALL_{test_date.isoformat()}".encode("utf-8")
            sha = hashlib.sha256(raw_bytes).hexdigest()
            return {
                "exchange": "NSE",
                "target_date": test_date,
                "record_id": f"NSE_CM_BHAV_{test_date.strftime('%Y%m%d')}.csv",
                "source_identity": "NSE_BHAVCOPY_REGULATORY_CLEARING",
                "authentication_method": "DIGITAL_SIGNATURE",
                "authenticity_signature": "TEST_VALID_AUTH_SECRET_2026",
                "raw_artifact_bytes": raw_bytes,
                "artifact_hash_sha256": sha,
                "published_at_utc": datetime.datetime(test_date.year, test_date.month, test_date.day, 11, 0, 0, tzinfo=datetime.timezone.utc),
                "status": "FINALIZED",
                "symbols_settlement_data": {
                    sym: {
                        "series": "EQ",
                        "official_close_price": 106.0,
                        "last_traded_price": 106.0,
                        "is_adjusted": False,
                        "corporate_action_factor": 1.0,
                    }
                    for sym in sym_list
                },
                "is_finalized": True,
                "has_evidence": True,
            }

    res = ObservationFramework.validate_eod_observation_eligibility(
        provider=AllSymbolsValidProvider(),
        target_date=test_date,
        symbols_to_check=["RELIANCE.NS", "TCS.NS", "HDFCBANK.NS"],
        verifier=ConfiguredTestVerifier(),
    )
    assert res["is_eligible"] is True
    assert res["data_quality_grade"] == "PRISTINE"
    assert len(res["rejection_reasons"]) == 0


# ─────────────────────────────────────────────────────────────────────────────
# Phase 8 Task 10: Secure EOD Evidence Verification Architecture Tests
# ─────────────────────────────────────────────────────────────────────────────

def _make_authentic_artifact_dict(t_date: date, sym_list: List[str], close_price: float = 106.0) -> Dict[str, Any]:
    """Helper creating a cryptographically valid test artifact for ConfiguredTestVerifier."""
    raw_bytes = f"NSE_OFFICIAL_BHAVCOPY_{t_date.isoformat()}_{','.join(sym_list)}".encode("utf-8")
    sha = hashlib.sha256(raw_bytes).hexdigest()
    return {
        "exchange": "NSE",
        "target_date": t_date,
        "record_id": f"NSE_CM_BHAV_{t_date.strftime('%Y%m%d')}.csv",
        "source_identity": "NSE_BHAVCOPY_REGULATORY_CLEARING",
        "authentication_method": "DIGITAL_SIGNATURE",
        "authenticity_signature": "TEST_VALID_AUTH_SECRET_2026",
        "raw_artifact_bytes": raw_bytes,
        "artifact_hash_sha256": sha,
        "published_at_utc": datetime.datetime(t_date.year, t_date.month, t_date.day, 11, 0, 0, tzinfo=datetime.timezone.utc),
        "status": "FINALIZED",
        "symbols_settlement_data": {
            sym: {
                "series": "EQ",
                "official_close_price": close_price,
                "last_traded_price": close_price,
                "is_adjusted": False,
                "corporate_action_factor": 1.0,
            }
            for sym in sym_list
        },
        "is_finalized": True,
        "has_evidence": True,
    }


def test_task10_adversarial_fabricated_evidence_rejected():
    """1. Fabricated evidence dictionary without authentic origin must reject."""
    test_date = date(2026, 11, 20)
    verifier = ConfiguredTestVerifier()

    class FabricatedProvider:
        is_eod_finalized = True
        has_finalization_evidence = True
        def get_feed_health(self): return {"is_external": True, "feed_type": "EXTERNAL", "status": "HEALTHY"}
        def get_historical_data(self, sym, period="5d", interval="1d"): return _make_daily_ohlcv(test_date, quality="PRISTINE")
        def get_eod_finalization_evidence(self, target_date=None, symbols=None):
            return {
                "target_date": test_date,
                "is_finalized": True,
                "has_evidence": True,
                "evidence_source": "Fabricated_Fake_Source",
                "symbols_evidence": {"RELIANCE.NS": True},
            }

    res = ObservationFramework.validate_eod_observation_eligibility(
        provider=FabricatedProvider(), target_date=test_date, symbols_to_check=["RELIANCE.NS"], verifier=verifier
    )
    assert res["is_eligible"] is False
    assert any("Document integrity failure" in r or "Source authenticity failure" in r for r in res["rejection_reasons"])


def test_task10_adversarial_arbitrary_source_names_rejected():
    """2. Arbitrary/unrecognized source names must reject."""
    test_date = date(2026, 11, 20)
    verifier = ConfiguredTestVerifier()

    art = _make_authentic_artifact_dict(test_date, ["RELIANCE.NS"])
    art["source_identity"] = "ARBITRARY_BLOG_OR_COMMUNITY_SCRAPER"

    class BadSourceProvider:
        is_eod_finalized = True
        has_finalization_evidence = True
        def get_feed_health(self): return {"is_external": True, "feed_type": "EXTERNAL", "status": "HEALTHY"}
        def get_historical_data(self, sym, period="5d", interval="1d"): return _make_daily_ohlcv(test_date, quality="PRISTINE")
        def get_eod_finalization_evidence(self, target_date=None, symbols=None): return art

    res = ObservationFramework.validate_eod_observation_eligibility(
        provider=BadSourceProvider(), target_date=test_date, symbols_to_check=["RELIANCE.NS"], verifier=verifier
    )
    assert res["is_eligible"] is False
    assert any("Unrecognized or untrusted evidence source" in r for r in res["rejection_reasons"])


def test_task10_adversarial_wrong_exchange_rejected():
    """3. Wrong exchange (e.g. NYSE) must reject."""
    test_date = date(2026, 11, 20)
    verifier = ConfiguredTestVerifier()

    art = _make_authentic_artifact_dict(test_date, ["RELIANCE.NS"])
    art["exchange"] = "NYSE"

    class WrongExchangeProvider:
        is_eod_finalized = True
        has_finalization_evidence = True
        def get_feed_health(self): return {"is_external": True, "feed_type": "EXTERNAL", "status": "HEALTHY"}
        def get_historical_data(self, sym, period="5d", interval="1d"): return _make_daily_ohlcv(test_date, quality="PRISTINE")
        def get_eod_finalization_evidence(self, target_date=None, symbols=None): return art

    res = ObservationFramework.validate_eod_observation_eligibility(
        provider=WrongExchangeProvider(), target_date=test_date, symbols_to_check=["RELIANCE.NS"], verifier=verifier
    )
    assert res["is_eligible"] is False
    assert any("Exchange mismatch" in r for r in res["rejection_reasons"])


def test_task10_adversarial_missing_record_identifiers_rejected():
    """4. Missing record/circular identifier must reject."""
    test_date = date(2026, 11, 20)
    verifier = ConfiguredTestVerifier()

    art = _make_authentic_artifact_dict(test_date, ["RELIANCE.NS"])
    art["record_id"] = None

    class MissingRecordIdProvider:
        is_eod_finalized = True
        has_finalization_evidence = True
        def get_feed_health(self): return {"is_external": True, "feed_type": "EXTERNAL", "status": "HEALTHY"}
        def get_historical_data(self, sym, period="5d", interval="1d"): return _make_daily_ohlcv(test_date, quality="PRISTINE")
        def get_eod_finalization_evidence(self, target_date=None, symbols=None): return art

    res = ObservationFramework.validate_eod_observation_eligibility(
        provider=MissingRecordIdProvider(), target_date=test_date, symbols_to_check=["RELIANCE.NS"], verifier=verifier
    )
    assert res["is_eligible"] is False
    assert any("Missing official record or circular identifier" in r for r in res["rejection_reasons"])


def test_task10_adversarial_future_timestamps_rejected():
    """5. Future publication timestamp must reject."""
    test_date = date(2026, 11, 20)
    verifier = ConfiguredTestVerifier()

    art = _make_authentic_artifact_dict(test_date, ["RELIANCE.NS"])
    art["published_at_utc"] = datetime.datetime(2099, 1, 1, 12, 0, 0, tzinfo=datetime.timezone.utc)

    class FutureTimestampProvider:
        is_eod_finalized = True
        has_finalization_evidence = True
        def get_feed_health(self): return {"is_external": True, "feed_type": "EXTERNAL", "status": "HEALTHY"}
        def get_historical_data(self, sym, period="5d", interval="1d"): return _make_daily_ohlcv(test_date, quality="PRISTINE")
        def get_eod_finalization_evidence(self, target_date=None, symbols=None): return art

    res = ObservationFramework.validate_eod_observation_eligibility(
        provider=FutureTimestampProvider(), target_date=test_date, symbols_to_check=["RELIANCE.NS"], verifier=verifier
    )
    assert res["is_eligible"] is False
    assert any("Future publication timestamp detected" in r for r in res["rejection_reasons"])


def test_task10_adversarial_revoked_evidence_rejected():
    """6. Revoked or amended settlement status must reject."""
    test_date = date(2026, 11, 20)
    verifier = ConfiguredTestVerifier()

    art = _make_authentic_artifact_dict(test_date, ["RELIANCE.NS"])
    art["status"] = "REVOKED"

    class RevokedProvider:
        is_eod_finalized = True
        has_finalization_evidence = True
        def get_feed_health(self): return {"is_external": True, "feed_type": "EXTERNAL", "status": "HEALTHY"}
        def get_historical_data(self, sym, period="5d", interval="1d"): return _make_daily_ohlcv(test_date, quality="PRISTINE")
        def get_eod_finalization_evidence(self, target_date=None, symbols=None): return art

    res = ObservationFramework.validate_eod_observation_eligibility(
        provider=RevokedProvider(), target_date=test_date, symbols_to_check=["RELIANCE.NS"], verifier=verifier
    )
    assert res["is_eligible"] is False
    assert any("Evidence status is 'REVOKED'" in r for r in res["rejection_reasons"])


def test_task10_adversarial_altered_artifact_bytes_rejected():
    """7. Altered artifact bytes (tampering) causing digest mismatch must reject."""
    test_date = date(2026, 11, 20)
    verifier = ConfiguredTestVerifier()

    art = _make_authentic_artifact_dict(test_date, ["RELIANCE.NS"])
    # Tamper with the raw bytes while leaving the original claimed hash
    art["raw_artifact_bytes"] = b"TAMPERED_MODIFIED_CORRUPTED_BYTES"

    class AlteredBytesProvider:
        is_eod_finalized = True
        has_finalization_evidence = True
        def get_feed_health(self): return {"is_external": True, "feed_type": "EXTERNAL", "status": "HEALTHY"}
        def get_historical_data(self, sym, period="5d", interval="1d"): return _make_daily_ohlcv(test_date, quality="PRISTINE")
        def get_eod_finalization_evidence(self, target_date=None, symbols=None): return art

    res = ObservationFramework.validate_eod_observation_eligibility(
        provider=AlteredBytesProvider(), target_date=test_date, symbols_to_check=["RELIANCE.NS"], verifier=verifier
    )
    assert res["is_eligible"] is False
    assert any("Artifact SHA-256 digest mismatch" in r for r in res["rejection_reasons"])


def test_task10_adversarial_invalid_authenticity_verification_rejected():
    """8. Invalid credentials/signature for authority must reject."""
    test_date = date(2026, 11, 20)
    verifier = ConfiguredTestVerifier()

    art = _make_authentic_artifact_dict(test_date, ["RELIANCE.NS"])
    art["authenticity_signature"] = "FORGED_OR_INVALID_AUTH_KEY"

    class InvalidSignatureProvider:
        is_eod_finalized = True
        has_finalization_evidence = True
        def get_feed_health(self): return {"is_external": True, "feed_type": "EXTERNAL", "status": "HEALTHY"}
        def get_historical_data(self, sym, period="5d", interval="1d"): return _make_daily_ohlcv(test_date, quality="PRISTINE")
        def get_eod_finalization_evidence(self, target_date=None, symbols=None): return art

    res = ObservationFramework.validate_eod_observation_eligibility(
        provider=InvalidSignatureProvider(), target_date=test_date, symbols_to_check=["RELIANCE.NS"], verifier=verifier
    )
    assert res["is_eligible"] is False
    assert any("Invalid or unverified credentials for authority" in r for r in res["rejection_reasons"])


def test_task10_adversarial_wrong_trading_date_rejected():
    """9. Evidence for wrong trading date must reject."""
    test_date = date(2026, 11, 20)
    yesterday = date(2026, 11, 19)
    verifier = ConfiguredTestVerifier()

    art = _make_authentic_artifact_dict(yesterday, ["RELIANCE.NS"])  # Yesterday's date!

    class WrongDateProvider:
        is_eod_finalized = True
        has_finalization_evidence = True
        def get_feed_health(self): return {"is_external": True, "feed_type": "EXTERNAL", "status": "HEALTHY"}
        def get_historical_data(self, sym, period="5d", interval="1d"): return _make_daily_ohlcv(test_date, quality="PRISTINE")
        def get_eod_finalization_evidence(self, target_date=None, symbols=None): return art

    res = ObservationFramework.validate_eod_observation_eligibility(
        provider=WrongDateProvider(), target_date=test_date, symbols_to_check=["RELIANCE.NS"], verifier=verifier
    )
    assert res["is_eligible"] is False
    assert any("date mismatch" in r.lower() for r in res["rejection_reasons"])


def test_task10_adversarial_wrong_symbols_rejected():
    """10. Wrong symbols in settlement data must reject."""
    test_date = date(2026, 11, 20)
    verifier = ConfiguredTestVerifier()

    art = _make_authentic_artifact_dict(test_date, ["INFY.NS", "WIPRO.NS"])  # Does not include RELIANCE.NS

    class WrongSymbolsProvider:
        is_eod_finalized = True
        has_finalization_evidence = True
        def get_feed_health(self): return {"is_external": True, "feed_type": "EXTERNAL", "status": "HEALTHY"}
        def get_historical_data(self, sym, period="5d", interval="1d"): return _make_daily_ohlcv(test_date, quality="PRISTINE")
        def get_eod_finalization_evidence(self, target_date=None, symbols=None): return art

    res = ObservationFramework.validate_eod_observation_eligibility(
        provider=WrongSymbolsProvider(), target_date=test_date, symbols_to_check=["RELIANCE.NS"], verifier=verifier
    )
    assert res["is_eligible"] is False
    assert any("RELIANCE.NS" in r and "evidence" in r for r in res["rejection_reasons"])


def test_task10_adversarial_unrelated_ohlcv_data_rejected():
    """11. Unrelated OHLCV data (Close=₹1.00 vs official settlement ₹2500) must reject."""
    test_date = date(2026, 11, 20)
    verifier = ConfiguredTestVerifier()

    # Evidence claims official Close is 2500.0
    art = _make_authentic_artifact_dict(test_date, ["RELIANCE.NS"], close_price=2500.0)

    class UnrelatedOHLCVProvider:
        is_eod_finalized = True
        has_finalization_evidence = True
        def get_feed_health(self): return {"is_external": True, "feed_type": "EXTERNAL", "status": "HEALTHY"}
        def get_historical_data(self, sym, period="5d", interval="1d"):
            # Clean structure, but vendor Close is 106.0, completely unrelated to settlement 2500.0
            return _make_daily_ohlcv(test_date, quality="PRISTINE")
        def get_eod_finalization_evidence(self, target_date=None, symbols=None): return art

    res = ObservationFramework.validate_eod_observation_eligibility(
        provider=UnrelatedOHLCVProvider(), target_date=test_date, symbols_to_check=["RELIANCE.NS"], verifier=verifier
    )
    assert res["is_eligible"] is False
    assert any("OHLCV reconciliation failure" in r for r in res["rejection_reasons"])


def test_task10_adversarial_yahoo_finance_rejected():
    """12. Yahoo Finance adapter is explicitly rejected by verifier."""
    test_date = date(2026, 11, 20)
    adapter = YFinanceAdapter()

    res = ObservationFramework.validate_eod_observation_eligibility(
        provider=adapter, target_date=test_date, symbols_to_check=["RELIANCE.NS"]
    )
    assert res["is_eligible"] is False
    assert res["data_quality_grade"] == "REJECTED_FOR_OBSERVATION"


def test_task10_adversarial_unconfigured_production_verifier_rejects_all_evidence():
    """13. An unconfigured production verifier rejects all evidence regardless of content."""
    test_date = date(2026, 11, 20)
    # Default verifier is ProductionEODVerifier
    art = _make_authentic_artifact_dict(test_date, ["RELIANCE.NS"])

    class FullyAuthenticLookingProvider:
        is_eod_finalized = True
        has_finalization_evidence = True
        def get_feed_health(self): return {"is_external": True, "feed_type": "EXTERNAL", "status": "HEALTHY"}
        def get_historical_data(self, sym, period="5d", interval="1d"): return _make_daily_ohlcv(test_date, quality="PRISTINE")
        def get_eod_finalization_evidence(self, target_date=None, symbols=None): return art

    # Call WITHOUT passing test verifier (defaults to ProductionEODVerifier)
    res = ObservationFramework.validate_eod_observation_eligibility(
        provider=FullyAuthenticLookingProvider(), target_date=test_date, symbols_to_check=["RELIANCE.NS"]
    )
    assert res["is_eligible"] is False
    assert any("No authenticated official NSE regulatory settlement authority is configured" in r for r in res["rejection_reasons"])


def test_task10_adversarial_only_genuinely_configured_verifier_can_approve():
    """14. Only a genuinely configured verifier with successful authenticity, finality and linkage approves."""
    test_date = _recent_trading_date()
    verifier = ConfiguredTestVerifier()

    # Vendor Close from _make_daily_ohlcv is 106.0
    art = _make_authentic_artifact_dict(test_date, ["RELIANCE.NS"], close_price=106.0)

    class GenuinelyConformingProvider:
        is_eod_finalized = True
        has_finalization_evidence = True
        def get_feed_health(self): return {"provider_name": "VerifiedProvider", "is_external": True, "feed_type": "EXTERNAL", "status": "HEALTHY"}
        def get_historical_data(self, sym, period="5d", interval="1d"): return _make_daily_ohlcv(test_date, quality="PRISTINE")
        def get_eod_finalization_evidence(self, target_date=None, symbols=None): return art

    res = ObservationFramework.validate_eod_observation_eligibility(
        provider=GenuinelyConformingProvider(), target_date=test_date, symbols_to_check=["RELIANCE.NS"], verifier=verifier
    )
    assert res["is_eligible"] is True
    assert res["data_quality_grade"] == "PRISTINE"
    assert len(res["rejection_reasons"]) == 0
    assert res["verification_diagnostics"]["document_integrity_verified"] is True
    assert res["verification_diagnostics"]["source_authenticity_verified"] is True
    assert res["verification_diagnostics"]["settlement_finality_verified"] is True
    assert res["verification_diagnostics"]["ohlcv_reconciliation_verified"] is True
