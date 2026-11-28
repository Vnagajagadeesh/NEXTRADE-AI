"""NEXTRADE AI — Phases 56–75 Maturity, Calendar, Governance, Lifecycle & Integrity Tests.

All persistence tests use isolated temporary SQLite databases (tmp_path).
"""

from datetime import datetime, timezone, timedelta
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import pytest

from app.config import settings
from app.database import check_sqlite_integrity
from app.core.broker.market_hours import get_market_calendar_status
from app.core.market_data.governance import DataSourceRegistry, DataFreshnessEngine
from app.core.universe.nifty50 import NSEUniverseManager
from app.core.research.research_lifecycle import ResearchLifecycleManager, ResearchQualityScorer
from app.core.research.research_history import ResearchHistoryTracker
from app.models.telegram import TelegramBotState, TelegramNotificationLog
from app.services.telegram.deduplicator import NotificationDeduplicator
from app.services.telegram.worker import TelegramWorker
from app.services.telegram.client import TelegramClient


def test_phase56_nse_market_calendar_classifications():
    """Calendar classifies PRE_MARKET, MARKET_OPEN, MARKET_CLOSED, HOLIDAY, SPECIAL_SESSION, UNKNOWN."""
    # 09:05 IST on 2026-11-27 (Friday) -> 03:35 UTC
    assert get_market_calendar_status(datetime(2026, 11, 27, 3, 35, tzinfo=timezone.utc))["status"] == "PRE_MARKET"
    # 11:00 IST on 2026-11-27 -> 05:30 UTC
    assert get_market_calendar_status(datetime(2026, 11, 27, 5, 30, tzinfo=timezone.utc))["status"] == "MARKET_OPEN"
    # 18:00 IST on 2026-11-27 -> 12:30 UTC
    assert get_market_calendar_status(datetime(2026, 11, 27, 12, 30, tzinfo=timezone.utc))["status"] == "MARKET_CLOSED"
    # 2026-12-25 Christmas -> HOLIDAY
    assert get_market_calendar_status(datetime(2026, 12, 25, 5, 30, tzinfo=timezone.utc))["status"] == "HOLIDAY"
    # 2026-11-08 Diwali Muhurat -> SPECIAL_SESSION
    assert get_market_calendar_status(datetime(2026, 11, 8, 13, 0, tzinfo=timezone.utc))["status"] == "SPECIAL_SESSION"
    # 2027 -> UNKNOWN (outdated calendar disclosed)
    res_2027 = get_market_calendar_status(datetime(2027, 1, 15, 5, 30, tzinfo=timezone.utc))
    assert res_2027["status"] == "UNKNOWN"
    assert res_2027["calendar_outdated"] is True


def test_phase57_and_58_source_registry_and_freshness_engine():
    """Registry tracks success/failure; freshness classifies FRESH, DELAYED, STALE, HISTORICAL, INVALID, UNKNOWN."""
    DataSourceRegistry.record_success("YAHOO_FINANCE_DELAYED", data_timestamp="2026-11-28T10:00:00Z")
    sources = DataSourceRegistry.get_all_sources()
    assert sources["YAHOO_FINANCE_DELAYED"]["classification"] == "DELAYED"
    assert sources["YAHOO_FINANCE_DELAYED"]["is_available"] is True

    now = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
    assert DataFreshnessEngine.validate_freshness(now - timedelta(seconds=30), 100.0, is_live=True, now_utc=now)["freshness"] == "FRESH"
    assert DataFreshnessEngine.validate_freshness(now - timedelta(minutes=15), 100.0, is_live=False, now_utc=now)["freshness"] == "DELAYED"
    assert DataFreshnessEngine.validate_freshness(now - timedelta(days=10), 100.0, is_live=False, now_utc=now)["freshness"] == "HISTORICAL"
    assert DataFreshnessEngine.validate_freshness(now + timedelta(hours=1), 100.0, is_live=True, now_utc=now)["freshness"] == "INVALID"
    assert DataFreshnessEngine.validate_freshness(None, 100.0, is_live=True, now_utc=now)["freshness"] == "UNKNOWN"
    assert DataFreshnessEngine.validate_freshness(now, 0.0, is_live=True, now_utc=now)["freshness"] == "INVALID"


def test_phase59_universe_manager_excludes_delisted_and_derivatives():
    """Universe manager validates equities, blocks F&O/crypto/delisted, and has zero duplicates."""
    audit = NSEUniverseManager.audit_universe()
    assert audit["duplicates"] == []
    assert "TATAMOTORS.NS" in audit["delisted_excluded"]
    assert NSEUniverseManager.validate_equity_symbol("INFY")["is_valid"] is True
    assert NSEUniverseManager.validate_equity_symbol("TATAMOTORS.NS")["is_valid"] is False
    assert NSEUniverseManager.validate_equity_symbol("NIFTY26NOVFUT")["is_valid"] is False


def test_phase61_and_65_lifecycle_and_quality_scorer():
    """Lifecycle tracks transitions; quality scorer hard-blocks BUY on delayed/missing data."""
    lm = ResearchLifecycleManager()
    obs = lm.create_observation("OBS-1", "TCS.NS", "2026-11-28T10:00:00Z")
    assert obs["state"] == "CREATED"
    lm.transition("OBS-1", "CONFIRMED", "Technical + fundamental confluence")
    assert lm._records["OBS-1"]["state"] == "CONFIRMED"
    assert len(lm._records["OBS-1"]["transitions"]) == 2

    q_delayed = ResearchQualityScorer.score({
        "status": "SUCCESS", "current_price": 2500.0, "is_live_price": False,
        "technical_analysis": {"rsi_14": 60.0, "ema_50": 2400.0},
        "fundamental_analysis": {"classification": "Fundamentally Strong"},
    })
    assert q_delayed["actionable_buy_allowed"] is False
    assert "Delayed/EOD feed" in q_delayed["warnings"][0]


def test_phase66_67_72_73_attribution_and_db_integrity(tmp_path):
    """Attribution groups by provider with small-sample warning; SQLite integrity check passes."""
    db_path = tmp_path / "phase73_isolated.db"
    eng = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    TelegramNotificationLog.__table__.create(bind=eng, checkfirst=True)
    TelegramBotState.__table__.create(bind=eng, checkfirst=True)
    dedup = NotificationDeduplicator(db_session_factory=sessionmaker(autocommit=False, autoflush=False, bind=eng))
    tracker = ResearchHistoryTracker(deduplicator=dedup)
    tracker.record_observation("ITC.NS", "BULLISH", "YAHOO_FINANCE_DELAYED", "DELAYED", 400.0)
    tracker.update_subsequent_price("ITC.NS", 420.0)
    attr = tracker.evaluate_attribution()
    assert attr["small_sample_warning"] is True
    assert "YAHOO_FINANCE_DELAYED" in attr["by_provider"]

    assert check_sqlite_integrity() is True
    health = TelegramWorker(client=TelegramClient(mock_mode=True, enabled=True)).get_runtime_health()
    assert health["db_integrity_ok"] is True
    assert settings.LIVE_TRADING_ENABLED is False
    assert settings.PAPER_TRADING_ENABLED is False
