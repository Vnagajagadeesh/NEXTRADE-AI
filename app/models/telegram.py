"""NEXTRADE AI - Telegram Notification Models.

Tracks sent notifications, deduplication keys, alert delivery status, and assistant state.
"""

from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, DateTime, Text, Boolean
from app.database import Base


class TelegramNotificationLog(Base):
    """Log of all notifications dispatched via Telegram."""

    __tablename__ = "telegram_notification_logs"

    id = Column(Integer, primary_key=True, index=True)
    notification_type = Column(String(32), index=True, nullable=False)  # MARKET_INTEL, SIGNAL, ALERT, REPORT, SYSTEM
    symbol = Column(String(32), index=True, nullable=True)
    title = Column(String(256), nullable=False)
    message_hash = Column(String(64), index=True, nullable=False)
    recipient_chat_id = Column(String(64), nullable=False)
    status = Column(String(16), default="SENT", nullable=False)  # SENT, FAILED, SKIPPED, PAUSED
    error_message = Column(Text, nullable=True)
    metadata_json = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)


class TelegramBotState(Base):
    """Key-value persistence for Telegram bot runtime state (pause state, last regime, etc.)."""

    __tablename__ = "telegram_bot_state"

    id = Column(Integer, primary_key=True, index=True)
    key = Column(String(64), unique=True, index=True, nullable=False)
    value = Column(Text, nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)
