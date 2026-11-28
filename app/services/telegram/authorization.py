"""NEXTRADE AI - Telegram Authorization Manager.

Enforces strict private chat access controls.
Rejects unauthorized users from accessing financial data, recommendations, portfolio details, or commands.
"""

import logging
from typing import Union, List, Optional
from app.config import settings

logger = logging.getLogger(__name__)


class TelegramAuthorizationManager:
    """Manages authorization checks for incoming Telegram users and chats."""

    def __init__(self, authorized_chat_ids: Optional[List[str]] = None):
        self._authorized_chat_ids = authorized_chat_ids

    @property
    def authorized_ids(self) -> List[str]:
        """Return clean list of authorized chat/user IDs as strings."""
        if self._authorized_chat_ids is not None:
            return self._authorized_chat_ids
        return settings.authorized_telegram_chat_ids

    def is_authorized(self, chat_id: Union[str, int, None]) -> bool:
        """Verify whether the chat_id/user_id is explicitly authorized."""
        if chat_id is None:
            return False
        cid_str = str(chat_id).strip()
        auth_list = self.authorized_ids
        if not auth_list:
            # If no authorized IDs are configured, fail closed: reject all!
            logger.warning("No TELEGRAM_CHAT_ID configured in settings. Access denied for %s.", cid_str)
            return False
        return cid_str in auth_list

    def check_and_log(self, user_info: dict, chat_id: Union[str, int]) -> bool:
        """Check authorization and log security events without leaking tokens."""
        is_auth = self.is_authorized(chat_id)
        cid_str = str(chat_id)
        username = user_info.get("username") or user_info.get("first_name") or "Unknown"
        if not is_auth:
            logger.warning(
                "SECURITY: Unauthorized Telegram access attempt from user=%s (chat_id=%s). Request rejected.",
                username,
                cid_str,
            )
        return is_auth

    @staticmethod
    def get_unauthorized_message(chat_id: Union[str, int]) -> str:
        """Standard formatted message for unauthorized access attempts."""
        return (
            "⛔ <b>Access Denied: Private System</b>\n\n"
            f"Your Telegram Chat ID: <code>{chat_id}</code>\n\n"
            "This NEXTRADE AI bot is a private trading decision intelligence assistant. "
            "Your chat ID is not authorized to access system intelligence, portfolio balances, or commands.\n\n"
            "<i>To authorize this chat, configure <code>TELEGRAM_CHAT_ID={chat_id}</code> in your local environment.</i>"
        )
