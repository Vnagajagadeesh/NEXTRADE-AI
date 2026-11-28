"""NEXTRADE AI - Telegram Bot API Client.

Direct asynchronous integration with the official Telegram Bot API via httpx.
- Secure token handling (tokens are never logged or echoed)
- Rate-limiting (HTTP 429) backoff respecting retry_after
- Network retry handling with exponential backoff
- Optional dry-run / mock mode for unit tests and unconfigured states
"""

import asyncio
import logging
from typing import Dict, Any, Optional, List
import httpx

from app.config import settings

logger = logging.getLogger(__name__)


class TelegramClient:
    """Asynchronous client for the Telegram Bot API."""

    API_BASE = "https://api.telegram.org/bot"

    def __init__(
        self,
        bot_token: Optional[str] = None,
        enabled: Optional[bool] = None,
        timeout_seconds: float = 15.0,
        mock_mode: bool = False,
    ):
        self.bot_token = bot_token or settings.TELEGRAM_BOT_TOKEN
        self.enabled = settings.is_notifications_enabled if enabled is None else enabled
        self.timeout_seconds = timeout_seconds
        self.mock_mode = mock_mode
        self._sent_messages_log: List[Dict[str, Any]] = []  # In-memory log for testing/verification

    @property
    def is_configured(self) -> bool:
        """Check if bot token is provided."""
        return bool(self.bot_token and str(self.bot_token).strip())

    @property
    def base_url(self) -> str:
        """Get API base URL without revealing token in stack traces."""
        if not self.bot_token:
            raise ValueError("Telegram Bot Token is not configured.")
        return f"{self.API_BASE}{self.bot_token.strip()}"

    def _mask_token(self) -> str:
        if not self.bot_token:
            return "UNCONFIGURED"
        raw = self.bot_token.strip()
        if len(raw) <= 8:
            return "***"
        return f"{raw[:4]}...{raw[-4:]}"

    async def _post_with_retry(self, method: str, payload: Dict[str, Any], max_retries: int = 3) -> Dict[str, Any]:
        """Execute a POST request to Telegram API with retry logic and rate-limit handling."""
        if self.mock_mode:
            logger.debug("TelegramClient (MOCK): Simulating %s with payload keys: %s", method, list(payload.keys()))
            simulated_response = {"ok": True, "result": {"message_id": 99999, "mock": True, **payload}}
            if method == "sendMessage":
                self._sent_messages_log.append(payload)
            return simulated_response

        if not self.is_configured:
            logger.warning("TelegramClient: Bot token not configured. Skipping request to %s.", method)
            return {"ok": False, "error": "NOT_CONFIGURED"}

        if not self.enabled:
            logger.debug("TelegramClient (DISABLED): Simulating %s with payload keys: %s", method, list(payload.keys()))
            simulated_response = {"ok": True, "result": {"message_id": 99999, "disabled": True, **payload}}
            if method == "sendMessage":
                self._sent_messages_log.append(payload)
            return simulated_response

        url = f"{self.base_url}/{method}"
        delay = 1.0

        for attempt in range(1, max_retries + 1):
            try:
                async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                    response = await client.post(url, json=payload)

                    if response.status_code == 200:
                        data = response.json()
                        if method == "sendMessage":
                            self._sent_messages_log.append(payload)
                        return data

                    if response.status_code == 429:
                        # Rate limited by Telegram
                        try:
                            err_data = response.json()
                            retry_after = err_data.get("parameters", {}).get("retry_after", delay)
                        except Exception:
                            retry_after = delay
                        logger.warning("Telegram rate limit (429) hit. Backing off for %.1f seconds (attempt %d/%d).", retry_after, attempt, max_retries)
                        await asyncio.sleep(float(retry_after))
                        continue

                    # Server-side 5xx error -> retry
                    if 500 <= response.status_code < 600:
                        logger.warning("Telegram server error (%d). Retrying in %.1fs (attempt %d/%d).", response.status_code, delay, attempt, max_retries)
                        await asyncio.sleep(delay)
                        delay *= 2
                        continue

                    # Client error 4xx (e.g. 400 Bad Request, 401 Unauthorized, 403 Forbidden)
                    logger.error("Telegram API error status=%d: %s", response.status_code, response.text)
                    return {"ok": False, "status_code": response.status_code, "error": response.text}

            except (httpx.ConnectError, httpx.TimeoutException, httpx.NetworkError) as net_err:
                logger.warning("Telegram network error on %s: %s (attempt %d/%d)", method, str(net_err), attempt, max_retries)
                if attempt == max_retries:
                    return {"ok": False, "error": f"Network error after {max_retries} attempts: {str(net_err)}"}
                await asyncio.sleep(delay)
                delay *= 2
            except Exception as exc:
                logger.error("Unexpected exception communicating with Telegram: %s", str(exc), exc_info=True)
                return {"ok": False, "error": str(exc)}

        return {"ok": False, "error": "MAX_RETRIES_EXCEEDED"}

    async def get_me(self) -> Dict[str, Any]:
        """Fetch bot identity and details."""
        if self.mock_mode or not self.enabled:
            return {"ok": True, "result": {"id": 123456789, "is_bot": True, "first_name": "NEXTRADE AI Mock Bot", "username": "NextradeAIBot"}}
        return await self._post_with_retry("getMe", {})

    async def send_message(
        self,
        chat_id: str,
        text: str,
        parse_mode: str = "HTML",
        disable_web_page_preview: bool = True,
        reply_markup: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Send a message to a Telegram chat."""
        # Split text into chunks if it exceeds Telegram's 4096 character limit
        MAX_MSG_LEN = 4000
        if len(text) <= MAX_MSG_LEN:
            payload: Dict[str, Any] = {
                "chat_id": str(chat_id),
                "text": text,
                "parse_mode": parse_mode,
                "disable_web_page_preview": disable_web_page_preview,
            }
            if reply_markup:
                payload["reply_markup"] = reply_markup
            return await self._post_with_retry("sendMessage", payload)

        # Multi-chunk dispatch
        chunks = [text[i : i + MAX_MSG_LEN] for i in range(0, len(text), MAX_MSG_LEN)]
        last_resp = {"ok": True}
        for chunk in chunks:
            payload = {
                "chat_id": str(chat_id),
                "text": chunk,
                "parse_mode": parse_mode,
                "disable_web_page_preview": disable_web_page_preview,
            }
            last_resp = await self._post_with_retry("sendMessage", payload)
            if not last_resp.get("ok"):
                return last_resp
            await asyncio.sleep(0.3)
        return last_resp

    async def get_updates(
        self,
        offset: Optional[int] = None,
        timeout: int = 30,
        allowed_updates: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Long poll updates from Telegram servers."""
        if not self.is_configured:
            return {"ok": False, "error": "NOT_CONFIGURED"}
        if self.mock_mode or not self.enabled:
            return {"ok": True, "result": []}

        payload: Dict[str, Any] = {"timeout": timeout}
        if offset is not None:
            payload["offset"] = offset
        if allowed_updates:
            payload["allowed_updates"] = allowed_updates

        url = f"{self.base_url}/getUpdates"
        try:
            # Long poll timeout needs client timeout > server poll timeout
            async with httpx.AsyncClient(timeout=timeout + 10.0) as client:
                resp = await client.post(url, json=payload)
                if resp.status_code == 200:
                    return resp.json()
                return {"ok": False, "status_code": resp.status_code, "error": resp.text}
        except Exception as e:
            logger.debug("getUpdates polling timeout or exception: %s", str(e))
            return {"ok": False, "error": str(e)}

    async def send_chat_action(self, chat_id: str, action: str = "typing") -> Dict[str, Any]:
        """Broadcast a chat action (typing, upload_document, etc.)."""
        return await self._post_with_retry("sendChatAction", {"chat_id": str(chat_id), "action": action})

    async def set_webhook(self, url: str, secret_token: Optional[str] = None) -> Dict[str, Any]:
        """Register HTTPS webhook with Telegram servers for cloud deployment."""
        payload: Dict[str, Any] = {"url": url}
        if secret_token:
            payload["secret_token"] = secret_token
        return await self._post_with_retry("setWebhook", payload)

    async def delete_webhook(self, drop_pending_updates: bool = False) -> Dict[str, Any]:
        """Remove webhook and revert to long polling."""
        return await self._post_with_retry("deleteWebhook", {"drop_pending_updates": drop_pending_updates})

    async def get_webhook_info(self) -> Dict[str, Any]:
        """Get current webhook registration status."""
        return await self._post_with_retry("getWebhookInfo", {})

