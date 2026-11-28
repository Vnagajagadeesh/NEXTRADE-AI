"""NEXTRADE AI - Phase 6 Real-Market Paper-Trading Observation Test Suite.

Automated tests for:
1. Feed Provenance & Transparency (Provider identity, timestamp, simulated flag).
2. Feed Health & Outage Telemetry (Diagnostics, latency, outage tracking).
3. Dry-Run Observation Mode (Signals observed without altering virtual capital).
4. Dual-Switch Execution Safety (Requires enabled=True and dry_run=False).
5. Cycle Concurrency Locking (Duplicate scheduled run prevention).
6. Observation Manager Telemetry (Observational audit reporting).
"""

import pytest
from sqlalchemy.orm import Session

from app.core.market_data import get_market_data_provider
from app.core.market_data.mock_adapter import MockMarketDataProvider
from app.core.market_data.yfinance_adapter import YFinanceAdapter
from app.core.execution.automated_trader import AutomatedPaperTrader
from app.core.analytics.observation_manager import ObservationManager
from app.core.execution.paper_engine import PaperExecutionEngine
from app.models.signal import SignalRecord
from app.models.portfolio import Portfolio, Position


# ── 1. Feed Provenance & Transparency Tests ───────────────────────────────────

def test_mock_feed_quote_transparency():
    """Verifies that synthetic quotes carry timestamp, simulated flag, and source identity."""
    adapter = MockMarketDataProvider(seed=42)
    quote = adapter.get_market_quote("RELIANCE.NS")

    assert quote["symbol"] == "RELIANCE.NS"
    assert quote["latest_price"] > 0
    assert quote["is_simulated"] is True
    assert quote["source"] == "SIMULATED_MOCK_FEED"
    assert "timestamp_utc" in quote
    assert "feed_status" in quote
    assert "SIMULATED DATA" in quote["disclaimer"]


def test_feed_health_diagnostics():
    """Verifies that get_feed_health returns latency, status, and provider identity."""
    adapter = MockMarketDataProvider()
    health = adapter.get_feed_health()

    assert health["provider_name"] == "MockMarketDataProvider"
    assert health["is_external"] is False
    assert health["is_connected"] is True
    assert health["latency_ms"] >= 0
    assert "last_checked_utc" in health
    assert health["status"] == "HEALTHY_SYNTHETIC"


def test_yfinance_adapter_transparent_fallback(monkeypatch):
    """Verifies that when yfinance encounters an exception, it marks SYNTHETIC_FALLBACK."""
    yf_adapter = YFinanceAdapter(cache_ttl=1)

    # Force an exception on yfinance ticker fetch
    def mock_fail(*args, **kwargs):
        raise ConnectionError("Simulated DNS timeout for offline test")

    monkeypatch.setattr("yfinance.Ticker", mock_fail)

    quote = yf_adapter.get_market_quote("TCS.NS")
    assert quote["is_simulated"] is True
    assert quote["source"] == "SYNTHETIC_FALLBACK"
    assert quote["feed_status"] == "OUTAGE_FALLBACK_ACTIVE"
    assert "fallback_reason" in quote

    health = yf_adapter.get_feed_health()
    assert health["total_outages_detected"] >= 1
    assert health["status"] == "DEGRADED_USING_FALLBACK"


# ── 2. Dry-Run Observation Mode Tests ─────────────────────────────────────────

def test_automated_trader_defaults_to_dry_run():
    """Verifies automated trader is disabled by default and defaults to dry-run mode."""
    status = AutomatedPaperTrader.get_status()
    assert status["automated_mode_enabled"] is False
    assert status["dry_run_mode"] is True
    assert status["safety_mode"] == "STRICT_PAPER_TRADING_ONLY"


def test_dry_run_mode_preserves_cash_and_positions(db: Session, mock_market_provider):
    """Dry-run mode records signals with is_dry_run=True without placing orders."""
    portfolio = PaperExecutionEngine.get_or_create_primary_portfolio(db)
    initial_cash = portfolio.cash_balance
    initial_pos_count = len([p for p in portfolio.positions if p.quantity > 0])

    # Enable dry-run observation
    AutomatedPaperTrader.set_config(enabled=True, dry_run=True, min_confidence=0.30)

    res = AutomatedPaperTrader.run_automated_cycle(db, symbols=["RELIANCE.NS"], force_run=True)

    assert res["status"] == "COMPLETED"
    assert res["dry_run_mode"] is True
    assert res["orders_executed"] == 0

    # Portfolio cash and positions MUST remain completely unchanged
    db.refresh(portfolio)
    assert portfolio.cash_balance == pytest.approx(initial_cash, 0.01)
    assert len([p for p in portfolio.positions if p.quantity > 0]) == initial_pos_count

    # Check signal record audit table
    sig_record = db.query(SignalRecord).filter(SignalRecord.symbol == "RELIANCE.NS").order_by(SignalRecord.generated_at.desc()).first()
    if sig_record:
        assert sig_record.is_dry_run is True
        assert sig_record.executed is False

    # Reset
    AutomatedPaperTrader.set_config(enabled=False, dry_run=True)


def test_simulated_order_execution_mode_requires_dry_run_false(db: Session, mock_market_provider):
    """Simulated orders execute only when enabled=True AND dry_run=False."""
    portfolio = PaperExecutionEngine.get_or_create_primary_portfolio(db)
    portfolio.cash_balance = 50000.0
    db.commit()

    # Explicit user activation: Enabled=True AND DryRun=False
    AutomatedPaperTrader.set_config(enabled=True, dry_run=False, min_confidence=0.30, max_orders_per_cycle=1)

    res = AutomatedPaperTrader.run_automated_cycle(db, symbols=["RELIANCE.NS"], force_run=True)
    assert res["status"] == "COMPLETED"
    assert res["dry_run_mode"] is False

    # Reset
    AutomatedPaperTrader.set_config(enabled=False, dry_run=True)


def test_cycle_concurrency_lock(db: Session):
    """Rejects overlapping scan cycles when a cycle is already active."""
    # Simulate an active cycle
    AutomatedPaperTrader._is_cycle_running = True

    try:
        res = AutomatedPaperTrader.run_automated_cycle(db, symbols=["INFY.NS"])
        assert res["status"] == "CYCLE_ALREADY_IN_PROGRESS"
        assert "already in progress" in res["message"]
    finally:
        AutomatedPaperTrader._is_cycle_running = False


# ── 3. Observation Manager Telemetry Tests ────────────────────────────────────

def test_observation_manager_telemetry(db: Session, mock_market_provider):
    """Generates observation summary telemetry containing all safety declarations."""
    summary = ObservationManager.get_observation_summary(db)

    assert "observation_window" in summary
    assert summary["observation_window"]["status"] == "ACTIVE_OBSERVATION_WINDOW"
    assert summary["observation_window"]["days_active"] >= 1

    assert "market_feed_telemetry" in summary
    assert "active_provider" in summary["market_feed_telemetry"]
    assert "feed_status" in summary["market_feed_telemetry"]

    assert "signal_audit" in summary
    assert "dry_run_observations" in summary["signal_audit"]
    assert "simulated_orders_routed" in summary["signal_audit"]

    assert "safety_and_compliance" in summary
    safety = summary["safety_and_compliance"]
    assert safety["live_broker_connected"] is False
    assert safety["real_money_execution"] is False
    assert safety["short_selling_prohibited"] is True
