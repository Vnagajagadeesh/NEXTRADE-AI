"""NEXTRADE AI — Phase 20: Production Monitoring & Reliability Tests.

Verifies:
1. HTTP 409 duplicate-worker conflict detection and safe logging (no token leaked)
2. Database connectivity check & runtime health reporting
3. Repeated polling/scheduler error tracking and recovery reset
4. Scheduler state persistence across worker restarts (last_completed_slot & last_evaluated_regime)
5. NSE holiday / weekend handling in Asia/Kolkata timezone
6. Safety locks preserved (LIVE_TRADING_ENABLED=False, PAPER_TRADING_ENABLED=False)
"""

import asyncio
import logging
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch
from zoneinfo import ZoneInfo
import pytest

from app.config import settings
from app.services.telegram.client import TelegramClient
from app.services.telegram.deduplicator import NotificationDeduplicator
from app.services.telegram.scheduler import TelegramScheduler
from app.services.telegram.worker import TelegramWorker


def test_worker_runtime_health_and_db_check():
    """Worker reports DB connectivity and structured runtime metrics."""
    client = TelegramClient(mock_mode=True, enabled=True)
    worker = TelegramWorker(client=client)
    health = worker.get_runtime_health()
    assert health["db_connected"] is True
    assert health["conflict_409_count"] == 0
    assert health["consecutive_poll_errors"] == 0
    assert health["consecutive_scheduler_errors"] == 0
    assert settings.LIVE_TRADING_ENABLED is False
    assert settings.PAPER_TRADING_ENABLED is False


@pytest.mark.anyio
async def test_worker_detects_http_409_conflict_without_token_leak(caplog):
    """HTTP 409 from getUpdates increments conflict_409_count and logs alert without exposing token."""
    client = TelegramClient(bot_token="987654321:SECRET_TOKEN_SHOULD_NOT_APPEAR", enabled=True)
    worker = TelegramWorker(client=client)

    async def fake_get_updates(offset=None, timeout=20):
        # Stop worker right after returning 409 so loop exits cleanly
        worker.stop()
        return {"ok": False, "status_code": 409, "error": "Conflict: terminated by other getUpdates request"}

    worker.client.get_updates = fake_get_updates  # type: ignore

    with caplog.at_level(logging.ERROR):
        with patch("asyncio.sleep", new_callable=AsyncMock):
            await worker._poll_updates_loop()

    assert worker.conflict_409_count == 1
    assert any("DUPLICATE WORKER DETECTED (HTTP 409 Conflict #1)" in rec.message for rec in caplog.records)
    for rec in caplog.records:
        assert "SECRET_TOKEN_SHOULD_NOT_APPEAR" not in rec.message


@pytest.mark.anyio
async def test_worker_tracks_repeated_poll_errors_and_resets_on_success(caplog):
    """Consecutive polling failures trigger CRITICAL alert at 5 and reset on recovery."""
    client = TelegramClient(bot_token="123456:DUMMY", enabled=True)
    worker = TelegramWorker(client=client)

    calls = 0

    async def flaky_get_updates(offset=None, timeout=20):
        nonlocal calls
        calls += 1
        if calls <= 5:
            return {"ok": False, "status_code": 502, "error": "Bad Gateway"}
        worker.stop()
        return {"ok": True, "result": []}

    worker.client.get_updates = flaky_get_updates  # type: ignore

    with caplog.at_level(logging.CRITICAL):
        with patch("asyncio.sleep", new_callable=AsyncMock):
            await worker._poll_updates_loop()

    assert worker.consecutive_poll_errors == 0  # Reset on 6th (ok=True) call
    assert worker.last_poll_ok_utc is not None
    assert any("Repeated Telegram polling failures (5 consecutive)" in rec.message for rec in caplog.records)


@pytest.mark.anyio
async def test_scheduler_persists_slot_and_regime_across_restart():
    """Scheduler state (last_completed_slot & last_evaluated_regime) survives restart via SQLite."""
    dedup = NotificationDeduplicator()
    dedup.set_state("last_completed_slot", "OPENING_2026-11-27")
    dedup.set_state("last_evaluated_regime", "BULLISH")

    client = TelegramClient(mock_mode=True, enabled=True)
    restarted_scheduler = TelegramScheduler(client=client, deduplicator=dedup)

    assert "OPENING_2026-11-27" in restarted_scheduler._completed_daily_slots
    assert restarted_scheduler._last_evaluated_regime == "BULLISH"


@pytest.mark.anyio
async def test_scheduler_holiday_slot_uses_ist_and_skips_intraday_scans():
    """On an official NSE 2026 holiday, scheduler broadcasts HOLIDAY notice and skips intraday scans."""
    client = TelegramClient(mock_mode=True, enabled=True)
    dedup = NotificationDeduplicator()
    dedup.set_paused(False)
    scheduler = TelegramScheduler(client=client, deduplicator=dedup)

    # 2026-12-25 (Christmas) at 08:50 AM IST -> Holiday notice
    ist = ZoneInfo("Asia/Kolkata")
    holiday_morning = datetime(2026, 12, 25, 8, 50, tzinfo=ist)
    with patch.object(scheduler, "get_current_ist_time", return_value=holiday_morning), patch.object(settings, "TELEGRAM_CHAT_ID", "10001"):
        res_morning = await scheduler.check_and_run_schedule()
    assert res_morning == "HOLIDAY"

    # 2026-12-25 at 11:00 AM IST -> Market scan must NOT run on holiday
    holiday_midday = datetime(2026, 12, 25, 11, 0, tzinfo=ist)
    with patch.object(scheduler, "get_current_ist_time", return_value=holiday_midday):
        res_midday = await scheduler.check_and_run_schedule()
    assert res_midday is None
