"""NEXTRADE AI - Telegram Notification Deduplicator & State Manager.

Prevents spam and duplicate alert dispatching:
- Deterministic alert hashing with configurable cooldown windows
- SQLite-backed notification history in `TelegramNotificationLog`
- Persistent Pause / Resume state in `TelegramBotState`
- Rate-limiting to prevent exceeding delivery limits
"""

import hashlib
import json
import logging
from datetime import datetime, timezone, timedelta
from typing import Optional, Dict, Any
from sqlalchemy.orm import Session

from app.database import SessionLocal, engine
from app.models.telegram import TelegramNotificationLog, TelegramBotState

logger = logging.getLogger(__name__)


class NotificationDeduplicator:
    """Manages alert deduplication, cooldowns, pause state, and delivery logging."""

    # Default cooldowns in seconds
    COOLDOWN_SIGNAL_SECONDS = 14400  # 4 hours
    COOLDOWN_EVENT_SECONDS = 3600  # 1 hour
    MAX_ALERTS_PER_HOUR = 20

    def __init__(self, db_session_factory=SessionLocal):
        self.session_factory = db_session_factory
        # Ensure database tables are created
        self._ensure_tables()

    def _ensure_tables(self):
        """Ensure telegram tables exist in SQLite."""
        try:
            TelegramNotificationLog.__table__.create(bind=engine, checkfirst=True)
            TelegramBotState.__table__.create(bind=engine, checkfirst=True)
        except Exception as e:
            logger.debug("Telegram tables checkfirst: %s", e)

    @staticmethod
    def compute_hash(notification_type: str, symbol: Optional[str], context_key: str) -> str:
        """Create a deterministic hash for deduplication."""
        raw = f"{notification_type.upper()}:{symbol.upper() if symbol else 'GLOBAL'}:{context_key}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def get_state(self, key: str, default: Optional[str] = None) -> Optional[str]:
        """Read a key-value runtime state entry from TelegramBotState."""
        db: Session = self.session_factory()
        try:
            row = db.query(TelegramBotState).filter(TelegramBotState.key == key).first()
            return row.value if row else default
        except Exception as e:
            logger.warning("Error reading state key=%s: %s", key, e)
            return default
        finally:
            db.close()

    def set_state(self, key: str, value: str) -> bool:
        """Persist a key-value runtime state entry into TelegramBotState."""
        db: Session = self.session_factory()
        try:
            row = db.query(TelegramBotState).filter(TelegramBotState.key == key).first()
            if row:
                row.value = str(value)
                row.updated_at = datetime.now(timezone.utc)
            else:
                db.add(TelegramBotState(key=key, value=str(value), updated_at=datetime.now(timezone.utc)))
            db.commit()
            return True
        except Exception as e:
            logger.error("Error persisting state key=%s: %s", key, e)
            db.rollback()
            return False
        finally:
            db.close()

    def is_paused(self) -> bool:
        """Check whether non-critical notifications are paused."""
        val = self.get_state("notifications_paused", "false")
        return bool(val and val.lower() in ("true", "1", "yes"))

    @staticmethod
    def is_quiet_hours(now_ist: Optional[datetime] = None) -> bool:
        """Return True during overnight quiet hours (21:00 to 08:00 IST)."""
        from zoneinfo import ZoneInfo

        if now_ist is None:
            now_ist = datetime.now(ZoneInfo("Asia/Kolkata"))
        hr = now_ist.hour
        return hr >= 21 or hr < 8

    def set_paused(self, paused: bool) -> bool:
        """Update notification pause state in database."""
        return self.set_state("notifications_paused", "true" if paused else "false")

    def should_send(
        self,
        notification_type: str,
        symbol: Optional[str],
        context_key: str,
        cooldown_seconds: Optional[int] = None,
        is_critical: bool = False,
    ) -> bool:
        """Evaluate if an alert should be dispatched based on pause state, cooldown, and history."""
        # 1. Check if non-critical notifications are paused
        if not is_critical and self.is_paused():
            logger.info("Notification suppressed: System is PAUSED (type=%s, symbol=%s)", notification_type, symbol)
            return False

        msg_hash = self.compute_hash(notification_type, symbol, context_key)
        cooldown = cooldown_seconds if cooldown_seconds is not None else self.COOLDOWN_SIGNAL_SECONDS
        cutoff = datetime.now(timezone.utc) - timedelta(seconds=cooldown)

        db: Session = self.session_factory()
        try:
            # 2. Check recent sent log with matching hash
            recent = (
                db.query(TelegramNotificationLog)
                .filter(
                    TelegramNotificationLog.message_hash == msg_hash,
                    TelegramNotificationLog.status == "SENT",
                    TelegramNotificationLog.created_at >= cutoff,
                )
                .first()
            )
            if recent:
                logger.info(
                    "Duplicate notification suppressed: hash=%s recently sent at %s (cooldown=%ds)",
                    msg_hash[:8],
                    recent.created_at,
                    cooldown,
                )
                return False

            # 3. Rate limiter: Check total alerts sent in the last 1 hour
            one_hour_ago = datetime.now(timezone.utc) - timedelta(hours=1)
            hour_count = (
                db.query(TelegramNotificationLog)
                .filter(
                    TelegramNotificationLog.status == "SENT",
                    TelegramNotificationLog.created_at >= one_hour_ago,
                )
                .count()
            )
            if hour_count >= self.MAX_ALERTS_PER_HOUR and not is_critical:
                logger.warning("Notification rate limit reached (%d alerts in past hour). Suppressed.", hour_count)
                return False

            return True
        except Exception as e:
            logger.error("Error in should_send deduplication check: %s", e)
            return True  # Fail open if check fails so critical alerts are not lost
        finally:
            db.close()

    def record_notification(
        self,
        notification_type: str,
        symbol: Optional[str],
        title: str,
        context_key: str,
        recipient_chat_id: str,
        status: str = "SENT",
        error_message: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ):
        """Persist notification dispatch log."""
        msg_hash = self.compute_hash(notification_type, symbol, context_key)
        db: Session = self.session_factory()
        try:
            log_entry = TelegramNotificationLog(
                notification_type=notification_type,
                symbol=symbol.upper() if symbol else None,
                title=title,
                message_hash=msg_hash,
                recipient_chat_id=str(recipient_chat_id),
                status=status,
                error_message=error_message,
                metadata_json=json.dumps(metadata) if metadata else None,
                created_at=datetime.now(timezone.utc),
            )
            db.add(log_entry)
            db.commit()
        except Exception as e:
            logger.error("Error saving TelegramNotificationLog: %s", e)
            db.rollback()
        finally:
            db.close()
