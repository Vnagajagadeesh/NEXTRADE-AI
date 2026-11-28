"""NEXTRADE AI — Phase 24: Smart Market Intelligence & Telegram Alerts Tests.

Verifies:
1. Quiet-hours detection (21:00–08:00 IST)
2. Grouped watchlist alert formatting, research-only labeling, and deduplication
3. Enriched event alert formatting with source, timestamp, risk factors, and delayed label
4. Safety locks preserved (LIVE_TRADING_ENABLED=False, PAPER_TRADING_ENABLED=False)
"""

import uuid
from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo
import pytest

from app.config import settings
from app.services.telegram.client import TelegramClient
from app.services.telegram.deduplicator import NotificationDeduplicator
from app.services.telegram.formatter import TelegramFormatter
from app.services.telegram.scheduler import TelegramScheduler


def test_quiet_hours_ist_window():
    """Quiet hours are active from 21:00 to 07:59 IST and inactive during market hours."""
    ist = ZoneInfo("Asia/Kolkata")
    assert NotificationDeduplicator.is_quiet_hours(datetime(2026, 11, 28, 22, 30, tzinfo=ist)) is True
    assert NotificationDeduplicator.is_quiet_hours(datetime(2026, 11, 28, 6, 45, tzinfo=ist)) is True
    assert NotificationDeduplicator.is_quiet_hours(datetime(2026, 11, 28, 10, 15, tzinfo=ist)) is False


@pytest.mark.anyio
async def test_grouped_watchlist_alerts_and_deduplication():
    """Watchlist alerts group multiple flagged symbols into one research-only message and deduplicate."""
    client = TelegramClient(mock_mode=True, enabled=True)
    dedup = NotificationDeduplicator()
    dedup.set_paused(False)
    scheduler = TelegramScheduler(client=client, deduplicator=dedup)

    entries = [
        {
            "symbol": "TCS",
            "current_price": 2572.5,
            "is_live_price": False,
            "data_source": "YAHOO_FINANCE_DELAYED",
            "trend": "UPTREND",
            "alerts": ["SIGNIFICANT_MOVE (+3.40%)"],
        },
        {
            "symbol": "INFY",
            "current_price": 1580.0,
            "is_live_price": False,
            "data_source": "YAHOO_FINANCE_DELAYED",
            "trend": "UPTREND",
            "alerts": ["ABNORMAL_VOLUME (2.4x)"],
        },
        {
            "symbol": "ITC",
            "current_price": None,
            "is_live_price": False,
            "data_source": "UNAVAILABLE",
            "trend": "UNKNOWN",
            "alerts": ["DATA_UNAVAILABLE"],
        },
    ]

    # Use a unique date/hour per test run so SQLite cooldown doesn't collide across repeated runs
    ist = ZoneInfo("Asia/Kolkata")
    uid = uuid.uuid4().int
    daytime_ist = datetime(2030 + (uid % 50), 1 + (uid % 12), 1 + (uid % 28), 10 + (uid % 5), 15, tzinfo=ist)
    with patch.object(scheduler, "get_current_ist_time", return_value=daytime_ist), patch.object(settings, "TELEGRAM_CHAT_ID", "10001"):
        sent_1 = await scheduler.run_watchlist_alerts(watchlist_entries=entries)
        # Second call within same hour must be deduplicated
        sent_2 = await scheduler.run_watchlist_alerts(watchlist_entries=entries)

    assert sent_1 == 1
    assert sent_2 == 0
    assert len(client._sent_messages_log) == 1
    msg = client._sent_messages_log[0]["text"]
    assert "WATCHLIST MARKET INTELLIGENCE ALERT" in msg
    assert "RESEARCH ONLY" in msg
    assert "TCS" in msg
    assert "INFY" in msg
    assert "ITC" not in msg  # DATA_UNAVAILABLE excluded


def test_event_alert_includes_provenance_and_risks():
    """Event alerts must show symbol, classification, source, timestamp, reason, and risk factors."""
    msg = TelegramFormatter.format_event_alert(
        "REGIME_CHANGE",
        {
            "symbol": "^NSEI",
            "price": 25607.20,
            "message": "Market regime transitioned from SIDEWAYS to BULLISH.",
            "data_source": "YAHOO_FINANCE_DELAYED",
            "timestamp": "2026-11-28 10:00:00 UTC",
            "is_live_price": False,
            "risks": "Sudden global macro reversal.",
        },
    )
    assert "DELAYED/RESEARCH ONLY" in msg
    assert "YAHOO_FINANCE_DELAYED" in msg
    assert "Sudden global macro reversal." in msg
    assert "No broker orders were created or modified" in msg
    assert settings.LIVE_TRADING_ENABLED is False
    assert settings.PAPER_TRADING_ENABLED is False
