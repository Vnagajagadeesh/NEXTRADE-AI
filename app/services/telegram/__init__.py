"""NEXTRADE AI - Telegram Notification & Assistant Service.

Provides private, autonomous market research and trading decision notifications directly to Telegram.

NOTE: TelegramWorker is intentionally NOT imported here.
Importing it eagerly causes a RuntimeWarning when the worker module is executed
via `python -m app.services.telegram.worker`, because runpy finds the module
already in sys.modules before it can run it as __main__.
Import TelegramWorker directly:  from app.services.telegram.worker import TelegramWorker
"""

from app.services.telegram.client import TelegramClient
from app.services.telegram.authorization import TelegramAuthorizationManager
from app.services.telegram.formatter import TelegramFormatter
from app.services.telegram.deduplicator import NotificationDeduplicator
from app.services.telegram.command_handler import TelegramCommandHandler
from app.services.telegram.scheduler import TelegramScheduler

__all__ = [
    "TelegramClient",
    "TelegramAuthorizationManager",
    "TelegramFormatter",
    "NotificationDeduplicator",
    "TelegramCommandHandler",
    "TelegramScheduler",
]
