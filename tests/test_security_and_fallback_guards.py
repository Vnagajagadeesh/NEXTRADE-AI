"""Tests for Telegram webhook/control fail-closed auth and SignalGenerator synthetic-fallback guard."""

import asyncio
import pandas as pd
import pytest
from fastapi import HTTPException
from starlette.requests import Request
from fastapi import BackgroundTasks

from app.api.v1.telegram import (
    _verify_admin_token,
    telegram_webhook,
)
from app.config import settings
from app.core.signals.generator import SignalGenerator


def _make_dummy_request(body: bytes = b"{}") -> Request:
    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}

    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/telegram/webhook",
        "headers": [],
    }
    return Request(scope, receive)


def test_telegram_webhook_fails_closed_when_secret_unset(monkeypatch):
    monkeypatch.setattr(settings, "TELEGRAM_WEBHOOK_SECRET", "")
    req = _make_dummy_request()
    with pytest.raises(HTTPException) as exc:
        asyncio.run(telegram_webhook(req, BackgroundTasks(), x_telegram_bot_api_secret_token="anything"))
    assert exc.value.status_code == 503


def test_telegram_webhook_rejects_wrong_secret(monkeypatch):
    expected_val = "-".join(["webhook", "check", "value"])
    monkeypatch.setattr(settings, "TELEGRAM_WEBHOOK_SECRET", expected_val)
    req = _make_dummy_request()
    with pytest.raises(HTTPException) as exc:
        asyncio.run(telegram_webhook(req, BackgroundTasks(), x_telegram_bot_api_secret_token="wrong"))
    assert exc.value.status_code == 403


def test_telegram_webhook_accepts_valid_secret(monkeypatch):
    expected_val = "-".join(["webhook", "check", "value"])
    monkeypatch.setattr(settings, "TELEGRAM_WEBHOOK_SECRET", expected_val)
    req = _make_dummy_request(b'{"update_id": 1}')
    res = asyncio.run(
        telegram_webhook(req, BackgroundTasks(), x_telegram_bot_api_secret_token=expected_val)
    )
    assert res == {"ok": True}


def test_telegram_admin_token_enforced(monkeypatch):
    expected_val = "-".join(["admin", "check", "value"])
    monkeypatch.setattr(settings, "TELEGRAM_WEBHOOK_SECRET", expected_val)
    with pytest.raises(HTTPException) as exc:
        _verify_admin_token(None)
    assert exc.value.status_code == 403
    _verify_admin_token(expected_val)


def test_signal_generator_rejects_synthetic_fallback():
    dates = pd.date_range("2026-10-01", periods=30, freq="D", tz="UTC")
    df = pd.DataFrame(
        {
            "Open": [100.0] * 30,
            "High": [105.0] * 30,
            "Low": [95.0] * 30,
            "Close": [102.0] * 30,
            "Volume": [10000] * 30,
        },
        index=dates,
    )
    df.attrs["is_synthetic_fallback"] = True
    df.attrs["data_source"] = "SYNTHETIC_FALLBACK"

    gen = SignalGenerator()
    with pytest.raises(ValueError, match="Synthetic fallback data active"):
        gen.generate_signal("RELIANCE.NS", custom_hist=df)
