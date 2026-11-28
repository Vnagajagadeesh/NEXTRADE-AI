"""NEXTRADE AI — Phases 46–55 Institutional Analytics, Memory & Validation Tests.

Uses isolated temporary SQLite databases (tmp_path) so production DB records are never touched.
"""

from datetime import datetime, timezone
import numpy as np
import pandas as pd
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.models.telegram import TelegramBotState, TelegramNotificationLog
from app.core.research.institutional_analytics import InstitutionalAnalyticsEngine
from app.core.research.research_history import ResearchHistoryTracker
from app.services.telegram.deduplicator import NotificationDeduplicator
from app.services.telegram.worker import TelegramWorker
from app.services.telegram.client import TelegramClient


def _make_df(days=40, base=400.0):
    dates = pd.date_range(end=datetime.now(timezone.utc), periods=days, freq="B")
    closes = np.linspace(base * 0.92, base, days)
    return pd.DataFrame(
        {
            "Open": closes * 0.995,
            "High": closes * 1.015,
            "Low": closes * 0.985,
            "Close": closes,
            "Volume": np.full(days, 600000),
        },
        index=dates,
    )


def test_phase46_microstructure_never_fabricates_order_book():
    """Microstructure reports OHLCV metrics and marks L2 depth/bid-ask/institutional flow UNAVAILABLE."""
    df = _make_df()
    res = InstitutionalAnalyticsEngine.analyze_microstructure(df, "ITC.NS", is_live=False)
    assert res["status"] == "SUCCESS"
    assert res["data_classification"] == "DELAYED_OR_EOD"
    assert res["observed_metrics"]["liquidity_grade"] == "HIGH"
    assert "UNAVAILABLE" in res["unavailable_depth_fields"]["order_book_depth"]
    assert res["unavailable_depth_fields"]["bid_ask_spread"] == "UNAVAILABLE"


def test_phase47_macro_context_separates_facts_and_missing_feed():
    """Macro engine handles missing feed gracefully and preserves source/timestamps when supplied."""
    empty_macro = InstitutionalAnalyticsEngine.analyze_macro_context(None)
    assert empty_macro["status"] == "NO_LIVE_MACRO_FEED"
    assert "RBI Repo Rate" in empty_macro["missing_indicators"]

    obs = [{"topic": "RBI_POLICY", "fact": "Repo rate unchanged at 6.50%", "source": "RBI Press Release", "published_at_utc": "2026-11-28T05:00:00Z"}]
    res = InstitutionalAnalyticsEngine.analyze_macro_context(obs)
    assert res["status"] == "SUCCESS"
    assert res["observations"][0]["source"] == "RBI Press Release"


def test_phase48_and_49_allocation_and_decimal_stress_scenarios():
    """Allocation computes correlation/volatility without auto-rebalance; stress scenarios use Decimal."""
    port = {
        "total_market_value": 1000.0,
        "holdings": [
            {"symbol": "ITC", "allocation_pct": 60.0},
            {"symbol": "TCS", "allocation_pct": 40.0},
        ],
        "sector_allocation_pct": {"FMCG": 60.0, "IT": 40.0},
    }
    histories = {"ITC": _make_df(30, 400.0)["Close"], "TCS": _make_df(30, 2500.0)["Close"]}
    alloc = InstitutionalAnalyticsEngine.analyze_portfolio_allocation(port, price_histories=histories)
    assert alloc["auto_rebalance_enabled"] is False
    assert alloc["correlation_matrix"] is not None
    assert alloc["portfolio_annualized_volatility_pct"] is not None

    stress = InstitutionalAnalyticsEngine.run_stress_scenarios(port)
    assert stress["status"] == "SUCCESS"
    assert stress["is_hypothetical"] is True
    assert stress["scenarios"][0]["estimated_pnl_impact_inr"] == -100.0
    assert stress["scenarios"][0]["stressed_portfolio_value_inr"] == 900.0
    assert "NOT A FORECAST" in stress["disclaimer"]


def test_phase50_price_action_delayed_labeling():
    """Price action detects candlestick/compression patterns and marks delayed EOD data honestly."""
    df = _make_df()
    # Force a Doji on last bar
    df.iloc[-1, df.columns.get_loc("Open")] = 400.0
    df.iloc[-1, df.columns.get_loc("Close")] = 400.05
    df.iloc[-1, df.columns.get_loc("High")] = 405.0
    df.iloc[-1, df.columns.get_loc("Low")] = 395.0
    pa = InstitutionalAnalyticsEngine.analyze_price_action(df, "ITC.NS", is_live=False)
    assert pa["data_label"] == "DELAYED / EOD ANALYSIS"
    assert any("Doji" in p for p in pa["patterns"])


def test_phase51_uncertainty_and_phase52_comparison():
    """Uncertainty quantifies completeness without manufacturing profit probability; comparison handles missing data."""
    res_a = {
        "symbol": "ITC.NS", "status": "SUCCESS", "current_price": 400.0, "is_live_price": False,
        "composite_score": 78.0, "price_source": "YAHOO_FINANCE_DELAYED", "exchange_timestamp": "2026-11-27",
        "technical_analysis": {"rsi_14": 58.0, "ema_50": 385.0, "atr_pct": 1.2},
        "fundamental_analysis": {"classification": "Fundamentally Strong", "pe_ratio": 25.0, "roe_percent": 28.0},
        "news_and_events": {"recent_headlines": [{"title": "Q3 Dividend"}]},
    }
    unc = InstitutionalAnalyticsEngine.assess_research_uncertainty(res_a, {"regime": "BULLISH"})
    assert unc["data_completeness_pct"] == 83.3  # 5 of 6 checks (missing live_feed)
    assert unc["uncertainty_classification"] == "MODERATE_UNCERTAINTY"
    assert "NOT profit probability" in unc["formula_note"]

    res_b = {**res_a, "symbol": "WIPRO.NS", "composite_score": 65.0}
    cmp = InstitutionalAnalyticsEngine.compare_stocks(res_a, res_b)
    assert cmp["status"] == "SUCCESS"
    assert "ITC.NS" in cmp["conclusion"]
    assert InstitutionalAnalyticsEngine.compare_stocks(res_a, {"status": "DATA_UNAVAILABLE"})["status"] == "INSUFFICIENT_DATA"


def test_phase53_research_memory_dedup_and_retention(tmp_path):
    """Research history prevents same-day duplicates and safely prunes old records in isolated DB."""
    db_path = tmp_path / "memory_test.db"
    eng = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    TelegramNotificationLog.__table__.create(bind=eng, checkfirst=True)
    TelegramBotState.__table__.create(bind=eng, checkfirst=True)
    dedup = NotificationDeduplicator(db_session_factory=sessionmaker(autocommit=False, autoflush=False, bind=eng))
    tracker = ResearchHistoryTracker(deduplicator=dedup)

    tracker.record_observation("TCS.NS", "BULLISH", "YFINANCE", "DELAYED", 2500.0, observed_at_utc="2026-11-28T10:00:00Z")
    tracker.record_observation("TCS.NS", "BULLISH", "YFINANCE", "DELAYED", 2500.0, observed_at_utc="2026-11-28T12:00:00Z")
    assert len(tracker.get_history("TCS.NS")) == 1  # Same-day duplicate prevented
    assert tracker.get_history("TCS.NS")[0]["is_historical_record"] is True

    # Add distinct observations and test safe pruning
    tracker.record_observation("INFY.NS", "NEUTRAL", "YFINANCE", "DELAYED", 1600.0, observed_at_utc="2026-11-27T10:00:00Z")
    removed = tracker.prune_old_observations(keep_last_n=1)
    assert removed == 1
    assert len(tracker.get_history()) == 1


def test_phase54_observability_and_safety_locks():
    """Worker observability includes memory PID, DB health, and preserves safety locks."""
    worker = TelegramWorker(client=TelegramClient(mock_mode=True, enabled=True))
    health = worker.get_runtime_health()
    assert "memory_tracking_pid" in health
    assert health["db_connected"] is True
    assert settings.LIVE_TRADING_ENABLED is False
    assert settings.PAPER_TRADING_ENABLED is False
