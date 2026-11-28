"""NEXTRADE AI — Phases 36–45 Platform Discovery, Ranking, Attribution & Operations Tests.

Uses an isolated temporary SQLite database (tmp_path) so production DB records are never touched.
"""

from datetime import datetime, timezone
import numpy as np
import pandas as pd
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import pytest

from app.config import settings
from app.database import Base
from app.models.telegram import TelegramBotState, TelegramNotificationLog
from app.core.research.stock_research import StockResearchEngine
from app.core.research.discovery_engine import StockDiscoveryEngine
from app.core.research.research_history import ResearchHistoryTracker
from app.services.telegram.deduplicator import NotificationDeduplicator
from app.services.telegram.worker import TelegramWorker
from app.services.telegram.client import TelegramClient


def _make_isolated_dedup(tmp_path) -> NotificationDeduplicator:
    db_path = tmp_path / "isolated_test.db"
    eng = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    TelegramNotificationLog.__table__.create(bind=eng, checkfirst=True)
    TelegramBotState.__table__.create(bind=eng, checkfirst=True)
    Session = sessionmaker(autocommit=False, autoflush=False, bind=eng)
    return NotificationDeduplicator(db_session_factory=Session)


def _sample_research(sym="TCS.NS", price=2500.0, rsi=58.0, macd=10.0, rvol=1.6, breakout=False, stale=False, pe=24.0):
    dates = pd.date_range(end=datetime.now(timezone.utc), periods=60, freq="B")
    closes = np.linspace(price * 0.9, price, 60)
    df = pd.DataFrame(
        {"Open": closes * 0.995, "High": closes * 1.01, "Low": closes * 0.99, "Close": closes, "Volume": np.full(60, 500000)},
        index=dates,
    )
    info = {"trailingPE": pe, "returnOnEquity": 0.22, "debtToEquity": 15.0, "profitMargins": 0.16, "earningsDate": ["2027-01-15"]} if pe else {"trailingPE": None}
    res = StockResearchEngine().research_stock(sym, custom_hist=df, custom_info=info)
    if stale:
        res["is_stale"] = True
        res["status"] = "DATA_UNAVAILABLE"
    else:
        res["technical_analysis"]["rsi_14"] = rsi
        res["technical_analysis"]["macd_histogram"] = macd
        res["technical_analysis"]["relative_volume"] = rvol
        res["technical_analysis"]["is_breakout"] = breakout
    return res


def test_phase36_screener_categories_and_no_buy_labels():
    """Screener validates NSE symbols, excludes stale/invalid stocks, and never emits BUY."""
    tcs = _sample_research("TCS.NS", breakout=True, rvol=1.8)
    stale = _sample_research("INFY.NS", stale=True)
    bad_sym = {"symbol": "BAD SYMBOL", "status": "SUCCESS", "current_price": 100.0}

    results = StockDiscoveryEngine.screen_universe([tcs, stale, bad_sym])
    assert len(results) == 3
    assert results[0]["category"] == "Breakout candidates"
    assert results[1]["category"] == "Insufficient-data stocks"
    assert results[2]["passed"] is False
    assert all(r["is_buy_signal"] is False for r in results)


def test_phase37_ranking_penalizes_missing_and_delayed_data():
    """Ranking engine gives 0 positive fundamental points for Insufficient Data and excludes stale stocks."""
    strong = _sample_research("TCS.NS", pe=22.0)
    no_fund = _sample_research("WIPRO.NS", pe=None)
    stale = _sample_research("INFY.NS", stale=True)

    ranked = StockDiscoveryEngine.rank_stocks([strong, no_fund, stale], sector_scores_map={"Information Technology": 3.0})
    overall = ranked["overall_ranking"]
    assert len(overall) == 2  # stale excluded
    assert overall[0]["symbol"] == "TCS.NS"
    assert overall[1]["fundamental_quality"] == 0.0
    assert overall[0]["score_contributions"]["delayed_data_penalty"] == -5.0
    assert "not guaranteed returns" in ranked["disclaimer"]


def test_phase38_breakout_classifications_and_delayed_guard():
    """Breakout analyzer distinguishes Confirmed Historical, Weak, Breakdown, and blocks live alerts on delayed feeds."""
    confirmed = _sample_research("TCS.NS", breakout=True, rvol=1.8, rsi=62.0)
    bo_conf = StockDiscoveryEngine.analyze_breakout(confirmed)
    assert bo_conf["classification"] == "Confirmed Historical Breakout"
    assert bo_conf["actionable_alert_allowed"] is False  # Delayed feed!

    weak = _sample_research("TCS.NS", breakout=True, rvol=0.8, rsi=75.0)
    assert StockDiscoveryEngine.analyze_breakout(weak)["classification"] == "Weak Breakout"


def test_phase39_corporate_events_deduplication():
    """Event calendar collects announced/estimated dates, deduplicates, and never invents dates."""
    tcs = _sample_research("TCS.NS")
    events = StockDiscoveryEngine.collect_corporate_events([tcs, tcs])
    assert len(events) == 1
    assert events[0]["event_type"] == "QUARTERLY_EARNINGS"
    assert events[0]["event_date"] == "2027-01-15"


def test_phase40_relative_strength_comparison():
    """Relative strength classifies Market Leader, Underperformer, and Insufficient Data."""
    assert StockDiscoveryEngine.compare_relative_strength("TCS.NS", 8.5, 2.0, 4.0)["classification"] == "Market Leader"
    assert StockDiscoveryEngine.compare_relative_strength("WIPRO.NS", -4.0, 2.5)["classification"] == "Weak Relative Structure"
    assert StockDiscoveryEngine.compare_relative_strength("INFY.NS", None, 2.0)["classification"] == "Insufficient Data"


def test_phase41_unified_research_opportunities():
    """Opportunity engine outputs research priorities without converting to BUY."""
    tcs = _sample_research("TCS.NS", price=400.0)
    opps = StockDiscoveryEngine.build_research_opportunities([tcs])
    assert len(opps) == 1
    assert opps[0]["research_priority"] in ("High Research Priority", "Moderate Research Priority", "Low Research Priority", "Avoid / High Risk")
    assert opps[0]["is_actionable_buy"] is False


def test_phase43_research_history_attribution_isolated_db(tmp_path):
    """Research history records observations chronologically in an isolated DB without look-ahead."""
    dedup = _make_isolated_dedup(tmp_path)
    tracker = ResearchHistoryTracker(deduplicator=dedup)

    rec = tracker.record_observation("TCS.NS", "BULLISH", "YAHOO_FINANCE_DELAYED", "DELAYED", 2500.0)
    assert rec["record_type"] == "RESEARCH_OBSERVATION_ONLY"

    updated = tracker.update_subsequent_price("TCS.NS", 2625.0)
    assert updated == 1

    attr = tracker.evaluate_attribution()
    assert attr["total_observations"] == 1
    assert attr["evaluated_observations"] == 1
    assert attr["by_classification"]["BULLISH"]["mean_change_pct"] == 5.0


def test_phase44_worker_operational_diagnostics_and_safety():
    """Worker runtime health reports app_version, cache_entries, failed_notifications, and safety locks."""
    worker = TelegramWorker(client=TelegramClient(mock_mode=True, enabled=True))
    health = worker.get_runtime_health()
    assert health["app_version"] == settings.APP_VERSION
    assert health["db_connected"] is True
    assert "cache_entries" in health
    assert "failed_notifications_count" in health
    assert settings.LIVE_TRADING_ENABLED is False
    assert settings.PAPER_TRADING_ENABLED is False
