"""NEXTRADE AI - Telegram Background Worker Runner.

Dedicated standalone worker that operates independently of Streamlit.
Concurrently executes:
1. Long-polling Telegram update loop for instantaneous bot command handling.
2. Background periodic scheduler for scheduled reports and event-driven market alerts.

Startup:
    python -m app.services.telegram.worker
"""

import asyncio
import logging
import signal
import sys
from typing import Optional

from app.config import settings
from app.services.telegram.client import TelegramClient
from app.services.telegram.authorization import TelegramAuthorizationManager
from app.services.telegram.deduplicator import NotificationDeduplicator
from app.services.telegram.command_handler import TelegramCommandHandler
from app.services.telegram.scheduler import TelegramScheduler

# Configure logging for worker
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("telegram_worker")

# SECURITY: Suppress httpx request logging which leaks the full bot token in URLs
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


class TelegramWorker:
    """Standalone background worker orchestrating Telegram bot polling and automated scheduling."""

    def __init__(
        self,
        client: Optional[TelegramClient] = None,
        command_handler: Optional[TelegramCommandHandler] = None,
        scheduler: Optional[TelegramScheduler] = None,
    ):
        self.client = client or TelegramClient()
        self.auth = TelegramAuthorizationManager()
        self.dedup = NotificationDeduplicator()
        self.handler = command_handler or TelegramCommandHandler(auth_manager=self.auth, deduplicator=self.dedup)
        self.scheduler = scheduler or TelegramScheduler(client=self.client, deduplicator=self.dedup)
        self._shutdown_event = asyncio.Event()
        self._last_update_id: Optional[int] = None
        self.conflict_409_count: int = 0
        self.consecutive_poll_errors: int = 0
        self.consecutive_scheduler_errors: int = 0
        self.last_poll_ok_utc: Optional[str] = None
        self.last_scheduler_ok_utc: Optional[str] = None

    def check_db_health(self) -> bool:
        """Verify database connectivity using a lightweight SELECT 1 check."""
        from sqlalchemy import text
        from app.database import SessionLocal

        db = SessionLocal()
        try:
            db.execute(text("SELECT 1"))
            return True
        except Exception as e:
            logger.critical("[FAILURE_ALERT] Database unavailable: %s", e)
            return False
        finally:
            db.close()

    def get_runtime_health(self) -> dict:
        """Return structured runtime & operational diagnostics without exposing secrets."""
        from app.core.research.stock_research import stock_research_engine
        from app.models.telegram import TelegramNotificationLog
        from app.database import SessionLocal, check_sqlite_integrity

        failed_notifs = 0
        db = SessionLocal()
        try:
            failed_notifs = db.query(TelegramNotificationLog).filter(TelegramNotificationLog.status == "FAILED").count()
        except Exception:
            failed_notifs = -1
        finally:
            db.close()

        return {
            "app_version": settings.APP_VERSION,
            "db_connected": self.check_db_health(),
            "db_integrity_ok": check_sqlite_integrity(),
            "conflict_409_count": self.conflict_409_count,
            "consecutive_poll_errors": self.consecutive_poll_errors,
            "consecutive_scheduler_errors": self.consecutive_scheduler_errors,
            "last_poll_ok_utc": self.last_poll_ok_utc,
            "last_scheduler_ok_utc": self.last_scheduler_ok_utc,
            "scheduler_last_slot": self.dedup.get_state("last_completed_slot"),
            "cache_entries": len(getattr(stock_research_engine, "_research_cache", {})),
            "failed_notifications_count": failed_notifs,
            "memory_tracking_pid": __import__("os").getpid(),
            "notifications_enabled": settings.is_notifications_enabled,
        }

    def stop(self):
        """Signal worker to terminate."""
        logger.info("Termination signal received. Stopping Telegram worker...")
        self._shutdown_event.set()

    async def run(self):
        """Main asynchronous runner."""
        logger.info("==================================================")
        logger.info("   NEXTRADE AI — TELEGRAM ASSISTANT WORKER")
        logger.info("==================================================")
        logger.info("Configured: %s", settings.is_telegram_configured())
        logger.info("Bot Token: %s", settings.masked_telegram_token())
        logger.info("Authorized Chat IDs: %d configured", len(settings.authorized_telegram_chat_ids))
        logger.info("Notifications Enabled: %s", settings.is_notifications_enabled)
        logger.info("Safety Locks: LIVE_TRADING=%s, PAPER_TRADING=%s", settings.LIVE_TRADING_ENABLED, settings.PAPER_TRADING_ENABLED)
        logger.info("Database Health: %s", "CONNECTED" if self.check_db_health() else "UNAVAILABLE")
        logger.info("==================================================")

        if not settings.is_notifications_enabled and not self.client.mock_mode:
            logger.warning(
                "Telegram notifications are disabled. Telegram worker will operate in passive listening/mock mode. "
                "Set TELEGRAM_ENABLED=True in your environment to enable active live message dispatch."
            )

        # Launch concurrent tasks: Bot Polling + Scheduler Loop
        polling_task = asyncio.create_task(self._poll_updates_loop())
        scheduler_task = asyncio.create_task(self._scheduler_loop())

        try:
            # Wait until shutdown event is triggered
            await self._shutdown_event.wait()
        finally:
            polling_task.cancel()
            scheduler_task.cancel()
            await asyncio.gather(polling_task, scheduler_task, return_exceptions=True)
            logger.info("Telegram worker shutdown complete.")

    async def _poll_updates_loop(self):
        """Poll incoming messages from Telegram servers."""
        logger.info("Telegram update polling loop started.")
        while not self._shutdown_event.is_set():
            try:
                if not self.client.is_configured:
                    await asyncio.sleep(5.0)
                    continue

                updates_resp = await self.client.get_updates(
                    offset=self._last_update_id,
                    timeout=20,
                )

                if updates_resp.get("ok"):
                    from datetime import datetime, timezone
                    self.consecutive_poll_errors = 0
                    self.last_poll_ok_utc = datetime.now(timezone.utc).isoformat()
                    results = updates_resp.get("result", [])
                    for update in results:
                        update_id = update.get("update_id")
                        if update_id is not None:
                            self._last_update_id = update_id + 1

                        # Process command
                        reply = await self.handler.handle_update(update)
                        if reply and reply.get("chat_id") and reply.get("text"):
                            send_resp = await self.client.send_message(
                                chat_id=reply["chat_id"],
                                text=reply["text"],
                            )
                            if not send_resp.get("ok"):
                                logger.warning(
                                    "[FAILURE_ALERT] Telegram reply delivery failed: status=%s err=%s",
                                    send_resp.get("status_code"),
                                    send_resp.get("error", "Unknown"),
                                )
                else:
                    status_code = updates_resp.get("status_code")
                    err = updates_resp.get("error", "Unknown")
                    if status_code == 409:
                        self.conflict_409_count += 1
                        logger.error(
                            "[FAILURE_ALERT] DUPLICATE WORKER DETECTED (HTTP 409 Conflict #%d): "
                            "Another instance is polling this bot token. Backing off 15s.",
                            self.conflict_409_count,
                        )
                        await asyncio.sleep(15.0)
                    else:
                        self.consecutive_poll_errors += 1
                        if self.consecutive_poll_errors >= 5:
                            logger.critical(
                                "[FAILURE_ALERT] Repeated Telegram polling failures (%d consecutive): %s",
                                self.consecutive_poll_errors,
                                err,
                            )
                        else:
                            logger.warning("getUpdates returned non-ok (status=%s): %s", status_code, err)
                        await asyncio.sleep(5.0)

            except asyncio.CancelledError:
                break
            except Exception as e:
                self.consecutive_poll_errors += 1
                if self.consecutive_poll_errors >= 5:
                    logger.critical("[FAILURE_ALERT] Repeated polling loop crashes (%d): %s", self.consecutive_poll_errors, e)
                else:
                    logger.error("Exception in update polling loop: %s", e, exc_info=True)
                await asyncio.sleep(5.0)

    async def _scheduler_loop(self):
        """Periodically evaluate market schedule and automated reports."""
        from datetime import datetime, timezone

        logger.info("Telegram schedule monitor loop started.")
        while not self._shutdown_event.is_set():
            try:
                # Check schedule every 30 seconds
                triggered_slot = await self.scheduler.check_and_run_schedule()
                self.consecutive_scheduler_errors = 0
                self.last_scheduler_ok_utc = datetime.now(timezone.utc).isoformat()
                if triggered_slot:
                    logger.info("Scheduled slot [%s] executed successfully.", triggered_slot)

                await asyncio.sleep(30.0)
            except asyncio.CancelledError:
                break
            except Exception as e:
                self.consecutive_scheduler_errors += 1
                if self.consecutive_scheduler_errors >= 5:
                    logger.critical("[FAILURE_ALERT] Repeated scheduler crashes (%d): %s", self.consecutive_scheduler_errors, e)
                else:
                    logger.error("Exception in schedule loop: %s", e, exc_info=True)
                await asyncio.sleep(30.0)


def main():
    """CLI entry point for running the background worker."""
    worker = TelegramWorker()

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    # Register signals for graceful termination
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, worker.stop)
        except (NotImplementedError, RuntimeError):
            # Windows signals support via keyboard interrupt
            pass

    try:
        loop.run_until_complete(worker.run())
    except KeyboardInterrupt:
        logger.info("Keyboard interrupt received.")
        worker.stop()
        loop.run_until_complete(asyncio.sleep(0.5))
    finally:
        loop.close()


if __name__ == "__main__":
    main()
