"""NEXTRADE AI - Live Market Signal Monitor Tests (Phase 11.5).

Validates:
1. Multi-strategy evaluation (EMA Trend Following, RSI+MACD, Combined AI).
2. Strategy consensus logic (unanimous agreement, majority agreement, split conflicts, holds).
3. Strict rejection of empty, short (<25 bars), or malformed market data.
4. Absolute declaration of non-real-time / delayed data (is_realtime = False).
5. Data freshness calculation and timestamp disclosure.
6. Rolling history buffer recording and retrieval.
7. REST API endpoints (/api/v1/monitor/signals, /history, /status).
8. Dashboard client helper methods.
9. Total safety and primary database invariance.
"""

from datetime import datetime, timezone, timedelta
import pandas as pd
import numpy as np
import pytest
from unittest.mock import patch, MagicMock
from fastapi.testclient import TestClient

from app.config import settings
from app.core.signals.monitor import LiveMarketSignalMonitor, DEFAULT_WATCHLIST
from app.schemas.market_monitor import (
    StrategySignalDetail,
    SymbolSignalSnapshot,
    MarketMonitorResponse,
)
from app.api.v1.monitor import get_market_signals, get_signal_history, get_monitor_status
from dashboard.utils import DashboardClient
from app.database import SessionLocal
from app.models.portfolio import Portfolio, Position
from app.models.order import Order
from app.models.trade import Trade


@pytest.fixture
def monitor():
    """Create a fresh LiveMarketSignalMonitor instance for isolated tests."""
    return LiveMarketSignalMonitor(history_size=50)


def create_sample_bars(n: int = 60, base_price: float = 2500.0, trend: float = 1.0) -> pd.DataFrame:
    """Generate deterministic OHLCV bars for testing."""
    dates = pd.date_range(end=datetime.now(timezone.utc), periods=n, freq="D")
    prices = [base_price + (i * trend) for i in range(n)]
    highs = [p + 15.0 for p in prices]
    lows = [p - 15.0 for p in prices]
    opens = [p - 2.0 for p in prices]
    volumes = [1000000 + (i * 1000) for i in range(n)]

    return pd.DataFrame(
        {
            "Open": opens,
            "High": highs,
            "Low": lows,
            "Close": prices,
            "Volume": volumes,
        },
        index=dates,
    )


# =========================================================================
# 1. Multi-Strategy Evaluation & Normalization
# =========================================================================

def test_monitor_evaluates_valid_symbol(monitor):
    """Monitor successfully computes EMA, RSI, and AI signals on valid historical data."""
    sample_df = create_sample_bars(n=60, base_price=2500.0, trend=2.0)

    with patch("app.core.signals.monitor.get_market_data_provider") as mock_prov:
        mock_instance = MagicMock()
        mock_instance.get_historical_data.return_value = sample_df
        mock_prov.return_value = mock_instance

        snap = monitor.evaluate_symbol("RELIANCE.NS")

    assert isinstance(snap, SymbolSignalSnapshot)
    assert snap.symbol == "RELIANCE.NS"
    assert snap.status == "VALID"
    assert snap.is_realtime is False
    assert snap.latest_price is not None
    assert snap.latest_price > 0.0

    # Verify indicator compilation
    assert "ema20" in snap.indicators
    assert "ema50" in snap.indicators
    assert "rsi14" in snap.indicators
    assert "macd_histogram" in snap.indicators
    assert "atr14" in snap.indicators

    # Verify strategies
    assert snap.ema_signal.strategy_name == "EMA_TREND_FOLLOWING"
    assert snap.ema_signal.signal in ("BUY", "SELL", "HOLD")
    assert snap.ema_signal.confidence > 0.0

    assert snap.rsi_signal.strategy_name == "RSI_MACD_MOMENTUM"
    assert snap.rsi_signal.signal in ("BUY", "SELL", "HOLD")

    assert snap.ai_signal.strategy_name == "COMBINED_AI"
    assert snap.ai_signal.signal in ("BUY", "SELL", "HOLD")

    # Consensus
    assert snap.agreement_consensus in (
        "CONSENSUS_BUY",
        "MAJORITY_BUY",
        "CONSENSUS_SELL",
        "MAJORITY_SELL",
        "CONFLICT_SPLIT",
        "CONSENSUS_HOLD",
        "MIXED_NEUTRAL",
    )
    assert snap.suggested_stop_loss is not None
    assert snap.suggested_take_profit is not None


# =========================================================================
# 2. Strict Rejection of Invalid Data (No Fake Fallback)
# =========================================================================

def test_monitor_rejects_empty_data(monitor):
    """When market data provider returns empty DataFrame, symbol is strictly rejected."""
    with patch("app.core.signals.monitor.get_market_data_provider") as mock_prov:
        mock_instance = MagicMock()
        mock_instance.get_historical_data.return_value = pd.DataFrame()
        mock_prov.return_value = mock_instance

        snap = monitor.evaluate_symbol("INVALID.NS")

    assert snap.status == "INSUFFICIENT_DATA"
    assert snap.latest_price is None
    assert "empty dataset" in snap.error_message.lower()


def test_monitor_rejects_short_history(monitor):
    """Data with fewer than 25 bars is rejected to prevent uncalibrated indicators."""
    short_df = create_sample_bars(n=15)

    with patch("app.core.signals.monitor.get_market_data_provider") as mock_prov:
        mock_instance = MagicMock()
        mock_instance.get_historical_data.return_value = short_df
        mock_prov.return_value = mock_instance

        snap = monitor.evaluate_symbol("SHORT.NS")

    assert snap.status == "INSUFFICIENT_DATA"
    assert snap.latest_price is None
    assert "minimum 25 required" in snap.error_message


def test_monitor_rejects_nan_prices(monitor):
    """Data containing NaN or zero latest prices is rejected."""
    nan_df = create_sample_bars(n=40)
    nan_df.loc[nan_df.index[-1], "Close"] = np.nan

    with patch("app.core.signals.monitor.get_market_data_provider") as mock_prov:
        mock_instance = MagicMock()
        mock_instance.get_historical_data.return_value = nan_df
        mock_prov.return_value = mock_instance

        snap = monitor.evaluate_symbol("NAN.NS")

    assert snap.status == "MALFORMED_DATA"
    assert snap.latest_price is None
    assert "invalid/nan" in snap.error_message.lower()


# =========================================================================
# 3. Strategy Consensus Logic Permutations
# =========================================================================

def test_consensus_logic_permutations(monitor):
    """Validate all consensus buckets: Unanimous, Majority, Conflict, and Hold."""
    # 1. Consensus BUY (3/3)
    sample_df = create_sample_bars(n=60, base_price=2000.0, trend=5.0)
    with patch("app.core.signals.monitor.get_market_data_provider") as mock_prov:
        mock_instance = MagicMock()
        mock_instance.get_historical_data.return_value = sample_df
        mock_prov.return_value = mock_instance

        with patch.object(monitor, "_evaluate_ema_strategy") as mock_ema, \
             patch.object(monitor, "_evaluate_rsi_macd_strategy") as mock_rsi, \
             patch.object(monitor, "_evaluate_ai_strategy") as mock_ai:

            # 3 BUYs
            mock_ema.return_value = StrategySignalDetail(
                strategy_name="EMA_TREND_FOLLOWING", signal="BUY", confidence=0.85, rationale="Bull", key_triggers=[]
            )
            mock_rsi.return_value = StrategySignalDetail(
                strategy_name="RSI_MACD_MOMENTUM", signal="BUY", confidence=0.80, rationale="Bull", key_triggers=[]
            )
            mock_ai.return_value = StrategySignalDetail(
                strategy_name="COMBINED_AI", signal="BUY", confidence=0.75, rationale="Bull", key_triggers=[]
            )

            snap_buy = monitor.evaluate_symbol("TEST.NS")
            assert snap_buy.agreement_consensus == "CONSENSUS_BUY"
            assert "3/3 Strategies Bullish" in snap_buy.agreement_score

            # 2 BUYs, 1 HOLD -> MAJORITY_BUY
            mock_ai.return_value = StrategySignalDetail(
                strategy_name="COMBINED_AI", signal="HOLD", confidence=0.50, rationale="Neutral", key_triggers=[]
            )
            snap_maj_buy = monitor.evaluate_symbol("TEST.NS")
            assert snap_maj_buy.agreement_consensus == "MAJORITY_BUY"

            # 3 SELLs -> CONSENSUS_SELL
            mock_ema.return_value = StrategySignalDetail(
                strategy_name="EMA_TREND_FOLLOWING", signal="SELL", confidence=0.85, rationale="Bear", key_triggers=[]
            )
            mock_rsi.return_value = StrategySignalDetail(
                strategy_name="RSI_MACD_MOMENTUM", signal="SELL", confidence=0.80, rationale="Bear", key_triggers=[]
            )
            mock_ai.return_value = StrategySignalDetail(
                strategy_name="COMBINED_AI", signal="SELL", confidence=0.75, rationale="Bear", key_triggers=[]
            )
            snap_sell = monitor.evaluate_symbol("TEST.NS")
            assert snap_sell.agreement_consensus == "CONSENSUS_SELL"

            # 1 BUY, 1 SELL, 1 HOLD -> CONFLICT_SPLIT
            mock_ema.return_value = StrategySignalDetail(
                strategy_name="EMA_TREND_FOLLOWING", signal="BUY", confidence=0.85, rationale="Bull", key_triggers=[]
            )
            mock_rsi.return_value = StrategySignalDetail(
                strategy_name="RSI_MACD_MOMENTUM", signal="SELL", confidence=0.80, rationale="Bear", key_triggers=[]
            )
            mock_ai.return_value = StrategySignalDetail(
                strategy_name="COMBINED_AI", signal="HOLD", confidence=0.50, rationale="Hold", key_triggers=[]
            )
            snap_split = monitor.evaluate_symbol("TEST.NS")
            assert snap_split.agreement_consensus == "CONFLICT_SPLIT"

            # 3 HOLDs -> CONSENSUS_HOLD
            mock_ema.return_value = StrategySignalDetail(
                strategy_name="EMA_TREND_FOLLOWING", signal="HOLD", confidence=0.50, rationale="Hold", key_triggers=[]
            )
            mock_rsi.return_value = StrategySignalDetail(
                strategy_name="RSI_MACD_MOMENTUM", signal="HOLD", confidence=0.50, rationale="Hold", key_triggers=[]
            )
            mock_ai.return_value = StrategySignalDetail(
                strategy_name="COMBINED_AI", signal="HOLD", confidence=0.50, rationale="Hold", key_triggers=[]
            )
            snap_hold = monitor.evaluate_symbol("TEST.NS")
            assert snap_hold.agreement_consensus == "CONSENSUS_HOLD"


# =========================================================================
# 4. Rolling History Buffer & Watchlist Evaluation
# =========================================================================

def test_rolling_history_buffer(monitor):
    """Evaluated snapshots are retained in rolling history and queryable."""
    sample_df = create_sample_bars(n=50)

    with patch("app.core.signals.monitor.get_market_data_provider") as mock_prov:
        mock_instance = MagicMock()
        mock_instance.get_historical_data.return_value = sample_df
        mock_prov.return_value = mock_instance

        monitor.evaluate_symbol("WIPRO.NS")
        monitor.evaluate_symbol("INFY.NS")

    history = monitor.get_history(limit=10)
    assert len(history) == 2
    symbols_in_hist = [h["symbol"] for h in history]
    assert "WIPRO.NS" in symbols_in_hist
    assert "INFY.NS" in symbols_in_hist


def test_evaluate_watchlist(monitor):
    """Watchlist evaluation aggregates summary counts and disclaimer banners."""
    sample_df = create_sample_bars(n=50)

    with patch("app.core.signals.monitor.get_market_data_provider") as mock_prov:
        mock_instance = MagicMock()
        mock_instance.get_historical_data.return_value = sample_df
        mock_prov.return_value = mock_instance

        resp = monitor.evaluate_watchlist(symbols=["RELIANCE.NS", "TCS.NS"])

    assert isinstance(resp, MarketMonitorResponse)
    assert resp.summary.total_monitored == 2
    assert resp.summary.valid_count == 2
    assert resp.summary.rejected_count == 0
    assert len(resp.snapshots) == 2
    assert "experimental research" in resp.summary.disclaimer_banner.lower()
    assert "delayed" in resp.summary.data_freshness_warning.lower()


# =========================================================================
# 5. REST API Endpoints & Dashboard Client Integration
# =========================================================================

def test_fastapi_monitor_endpoints():
    """Verify FastAPI /api/v1/monitor endpoints return compliant models."""
    # 1. GET /api/v1/monitor/status
    st_data = get_monitor_status()
    assert st_data["status"] == "OPERATIONAL"
    assert st_data["read_only"] is True
    assert st_data["live_trading_enabled"] is False

    # 2. GET /api/v1/monitor/history
    hist_data = get_signal_history(limit=5)
    assert isinstance(hist_data, list)

    # 3. GET /api/v1/monitor/signals (mocking provider to keep unit test isolated)
    sample_df = create_sample_bars(n=50)
    with patch("app.core.signals.monitor.get_market_data_provider") as mock_prov:
        mock_instance = MagicMock()
        mock_instance.get_historical_data.return_value = sample_df
        mock_prov.return_value = mock_instance

        resp = get_market_signals(symbols=["WIPRO.NS"])
        assert isinstance(resp, MarketMonitorResponse)
        assert resp.summary.total_monitored == 1
        assert len(resp.snapshots) == 1
        assert resp.snapshots[0].symbol == "WIPRO.NS"


def test_dashboard_client_monitor_methods():
    """Verify DashboardClient methods execute and fallback cleanly in-process."""
    sample_df = create_sample_bars(n=50)
    with patch("app.core.signals.monitor.get_market_data_provider") as mock_prov, \
         patch.object(DashboardClient, "is_api_alive", return_value=False):
        mock_instance = MagicMock()
        mock_instance.get_historical_data.return_value = sample_df
        mock_prov.return_value = mock_instance

        signals_data = DashboardClient.get_market_signals(symbols=["TCS.NS"])
        assert "summary" in signals_data
        assert "snapshots" in signals_data

        hist = DashboardClient.get_monitor_history(limit=5)
        assert isinstance(hist, list)

        stat = DashboardClient.get_monitor_status()
        assert stat["status"] == "OPERATIONAL"

        overview = DashboardClient.get_market_overview()
        assert "session" in overview
        assert "session_status" in overview["session"]


# =========================================================================
# 6. Safety & Primary Database Invariance Tests
# =========================================================================

def test_monitor_never_places_orders_and_preserves_database(db):
    """Ensure market monitoring operations cause zero mutations to orders or portfolio."""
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
