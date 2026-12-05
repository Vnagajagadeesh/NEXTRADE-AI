"""NEXTRADE AI - Telegram API Routes.

Exposes REST endpoints for inspecting Telegram assistant status and pausing/resuming notifications.
"""

import hmac
from typing import Dict, Any, Optional
from fastapi import APIRouter, Depends, HTTPException, Header, Request, BackgroundTasks
from pydantic import BaseModel

from app.config import settings
from app.services.telegram.deduplicator import NotificationDeduplicator
from app.services.telegram.formatter import TelegramFormatter
from app.services.telegram.client import TelegramClient
from app.services.telegram.command_handler import TelegramCommandHandler

router = APIRouter(prefix="/telegram", tags=["Telegram Assistant"])
dedup = NotificationDeduplicator()
client = TelegramClient()
handler = TelegramCommandHandler(deduplicator=dedup)


class TelegramStatusResponse(BaseModel):
    configured: bool
    enabled: bool
    masked_token: str
    authorized_chat_count: int
    notifications_paused: bool


class BroadcastRequest(BaseModel):
    message: str
    is_critical: bool = False


@router.get("/status", response_model=TelegramStatusResponse)
def get_telegram_status():
    """Retrieve Telegram bot integration status and configuration."""
    return TelegramStatusResponse(
        configured=settings.is_telegram_configured(),
        enabled=settings.TELEGRAM_ENABLED,
        masked_token=settings.masked_telegram_token(),
        authorized_chat_count=len(settings.authorized_telegram_chat_ids),
        notifications_paused=dedup.is_paused(),
    )


def _verify_admin_token(x_admin_token: Optional[str] = Header(None)):
    """Require configured secret for mutating Telegram control endpoints."""
    expected = settings.TELEGRAM_WEBHOOK_SECRET
    if not expected:
        raise HTTPException(
            status_code=503,
            detail="TELEGRAM_WEBHOOK_SECRET is not configured; control endpoint disabled.",
        )
    if not x_admin_token or not hmac.compare_digest(x_admin_token, expected):
        raise HTTPException(status_code=403, detail="Invalid or missing admin token.")


@router.post("/pause", dependencies=[Depends(_verify_admin_token)])
def pause_notifications():
    """Pause non-critical routine Telegram notifications."""
    success = dedup.set_paused(True)
    if not success:
        raise HTTPException(status_code=500, detail="Failed to update notification pause state.")
    return {"status": "PAUSED", "message": "Non-critical notifications paused."}


@router.post("/resume", dependencies=[Depends(_verify_admin_token)])
def resume_notifications():
    """Resume routine Telegram notifications."""
    success = dedup.set_paused(False)
    if not success:
        raise HTTPException(status_code=500, detail="Failed to update notification pause state.")
    return {"status": "ACTIVE", "message": "Routine notifications resumed."}


@router.post("/webhook")
async def telegram_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    x_telegram_bot_api_secret_token: Optional[str] = Header(None),
):
    """Receive incoming webhook updates from Telegram server."""
    # 1. Fail-closed secret token validation
    if not settings.TELEGRAM_WEBHOOK_SECRET:
        raise HTTPException(
            status_code=503,
            detail="TELEGRAM_WEBHOOK_SECRET is not configured; webhook endpoint disabled.",
        )
    if not x_telegram_bot_api_secret_token or not hmac.compare_digest(
        x_telegram_bot_api_secret_token, settings.TELEGRAM_WEBHOOK_SECRET
    ):
        raise HTTPException(status_code=403, detail="Invalid Telegram webhook secret token.")

    # 2. Parse update payload
    try:
        update_data = await request.json()
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid JSON payload: {str(e)}")

    # 3. Handle update asynchronously in background
    async def process_update(upd: Dict[str, Any]):
        reply = await handler.handle_update(upd)
        if reply and reply.get("chat_id") and reply.get("text"):
            await client.send_message(chat_id=reply["chat_id"], text=reply["text"])

    background_tasks.add_task(process_update, update_data)
    return {"ok": True}


@router.post("/webhook/set", dependencies=[Depends(_verify_admin_token)])
async def set_telegram_webhook(webhook_url: Optional[str] = None):
    """Set the Telegram webhook URL."""
    target_url = webhook_url or settings.TELEGRAM_WEBHOOK_URL
    if not target_url:
        raise HTTPException(status_code=400, detail="TELEGRAM_WEBHOOK_URL is not configured.")

    res = await client.set_webhook(url=target_url, secret_token=settings.TELEGRAM_WEBHOOK_SECRET)
    return res


@router.post("/webhook/delete", dependencies=[Depends(_verify_admin_token)])
async def delete_telegram_webhook():
    """Delete Telegram webhook and revert to polling."""
    res = await client.delete_webhook()
    return res

