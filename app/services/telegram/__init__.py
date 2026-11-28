"""NEXTRADE AI - Telegram Notification & Assistant Service.

Provides private, autonomous market research and trading decision notifications directly to Telegram.
"""

from app.services.telegram.client import TelegramClient
from app.services.telegram.authorization import TelegramAuthorizationManager
from app.services.telegram.formatter import TelegramFormatter
from app.services.telegram.deduplicator import NotificationDeduplicator
from app.services.telegram.command_handler import TelegramCommandHandler
from app.services.telegram.scheduler import TelegramScheduler
from app.services.telegram.worker import TelegramWorker

__all__ = [
    "TelegramClient",
    "TelegramAuthorizationManager",
    "TelegramFormatter",
    "NotificationDeduplicator",
    "TelegramCommandHandler",
    "TelegramScheduler",
    "TelegramWorker",
]
