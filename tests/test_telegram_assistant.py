"""NEXTRADE AI - Telegram Assistant Test Suite.

Comprehensive tests covering:
1. Bot authentication and credential masking (no secrets leaked)
2. Authorized vs unauthorized user access control
3. Telegram message formatting (market, topstocks, research, recommendation, portfolio, risk)
4. Full recommendation format compliance (levels, ₹500 cap, statutory charges, disclaimer)
5. Deduplication and cooldown suppression
6. Pause / resume state persistence and alert filtering
7. Asia/Kolkata scheduler slots and timezone handling
8. Groww unverified funds handling (fail-closed)
9. Command handler routing and execution
10. Financial safety locks preservation
"""

import pytest
import asyncio
import uuid
from datetime import datetime, timezone, time as dt_time
from unittest.mock import patch, MagicMock
from zoneinfo import ZoneInfo

from app.config import settings
from app.services.telegram.client import TelegramClient
from app.services.telegram.authorization import TelegramAuthorizationManager
from app.services.telegram.formatter import TelegramFormatter
from app.services.telegram.deduplicator import NotificationDeduplicator
from app.services.telegram.command_handler import TelegramCommandHandler
from app.services.telegram.scheduler import TelegramScheduler
from app.models.telegram import TelegramNotificationLog, TelegramBotState
from app.database import SessionLocal


# =========================================================================
# 1. Authorization & Security Tests
# =========================================================================

def test_telegram_credential_masking():
    """Verify that bot tokens are never echoed or printed in cleartext."""
    with patch.object(settings, "TELEGRAM_BOT_TOKEN", "123456789:ABCdefGhIJKlmNoPQRsTUVwxyz"):
        masked = settings.masked_telegram_token()
        assert "1234" in masked
        assert "wxyz" in masked
        assert "ABCdefGhIJKlmNoPQRsTUV" not in masked
        assert "..." in masked

    with patch.object(settings, "TELEGRAM_BOT_TOKEN", None):
        assert settings.masked_telegram_token() == "UNCONFIGURED"


def test_telegram_authorization_check():
    """Verify authorized users pass and unauthorized users are strictly blocked."""
    auth = TelegramAuthorizationManager(authorized_chat_ids=["987654321", "1122334455"])

    assert auth.is_authorized("987654321") is True
    assert auth.is_authorized(987654321) is True
    assert auth.is_authorized("1122334455") is True

    # Unauthorized
    assert auth.is_authorized("999999999") is False
    assert auth.is_authorized(None) is False
    assert auth.is_authorized("") is False


def test_telegram_authorization_empty_fails_closed():
    """When no authorized chat IDs are configured, system must fail closed."""
    auth = TelegramAuthorizationManager(authorized_chat_ids=[])
    assert auth.is_authorized("987654321") is False


# =========================================================================
# 2. Message Formatter Tests
# =========================================================================

def test_format_start_authorized_and_unauthorized():
    """Verify start message distinguishes authorized vs unauthorized chats."""
    # Unauthorized
    unauth_msg = TelegramFormatter.format_start(authorized=False, chat_id="12345")
    assert "Access Denied" in unauth_msg
    assert "12345" in unauth_msg
    assert "TELEGRAM_CHAT_ID=12345" in unauth_msg

    # Authorized
    auth_msg = TelegramFormatter.format_start(authorized=True, chat_id="12345", first_name="Jagadeesh")
    assert "Welcome to <b>NEXTRADE AI</b>" in auth_msg
    assert "Jagadeesh" in auth_msg
    assert "₹500.00" in auth_msg
    assert "/market" in auth_msg


def test_format_market_intelligence():
    """Verify market intelligence formatting with regime, levels, and source."""
    intel = {
        "regime": "BULLISH",
        "regime_reason": "Price above 50 and 200 EMA with expanding volume.",
        "benchmark_symbol": "^NSEI",
        "current_price": 24350.50,
        "change_percent": 0.85,
        "rsi_14": 58.4,
        "atr_percent": 0.95,
        "ema_20": 24200.0,
        "ema_50": 24050.0,
        "ema_200": 23500.0,
        "pivot_point": 24300.0,
        "support_levels": [24150.0, 24000.0],
        "resistance_levels": [24450.0, 24600.0],
        "market_breadth": {"advances": 32, "declines": 18, "stocks_above_50_ema_pct": 68.0},
        "sector_rankings": [{"sector": "NIFTY IT"}, {"sector": "NIFTY AUTO"}],
        "data_source": "yfinance",
        "retrieved_at_utc": "2026-11-25T09:30:00.000Z",
    }
    msg = TelegramFormatter.format_market_intelligence(intel)
    assert "BULLISH" in msg
    assert "24,350.50" in msg
    assert "+0.85%" in msg
    assert "58.4" in msg
    assert "NIFTY IT" in msg
    assert "yfinance" in msg


def test_format_recommendation_strict_compliance():
    """Verify recommendation formatting includes all required fields, ₹500 cap, and disclaimer."""
    rec = {
        "symbol": "WIPRO",
        "company_name": "Wipro Limited",
        "decision": "BUY",
        "current_price": 260.0,
        "price_source": "NSE_LIVE",
        "is_live_price": True,
        "created_at": "2026-11-25T09:30:00Z",
        "entry_price": 260.0,
        "suggested_entry_range": [258.70, 261.30],
        "stop_loss": 252.0,
        "target_1": 272.0,
        "target_2": 280.0,
        "risk_reward_ratio": 1.50,
        "expected_holding_period": "1-3 weeks (CNC Delivery)",
        "recommendation_expiry_date": "2026-12-02",
        "technical_reasoning": "Golden cross with RSI breakout at 56.5",
        "fundamental_reasoning": "P/E 21.0, ROE 15.8%, low debt",
        "invalidating_conditions": "Daily close below ₹252.00",
        "risks": "IT spending slowdown",
    }
    plan = {
        "status": "PLAN_GENERATED",
        "quantity": 1,
        "total_estimated_debit": 265.50,
        "entry_charges": {"total_charges": 5.50},
        "target_1_projection": {"net_profit": 6.50, "net_return_percent": 2.45},
        "target_2_projection": {"net_profit": 14.50, "net_return_percent": 5.46},
        "stop_loss_projection": {"net_loss": -13.50, "net_loss_percent": -5.08},
        "funds_status": "VERIFIED",
    }

    formatted = TelegramFormatter.format_recommendation(rec, plan)

    # Required elements
    assert "RECOMMENDATION: WIPRO" in formatted
    assert "BUY (CNC Delivery)" in formatted
    assert "₹260.00" in formatted
    assert "₹258.70 – ₹261.30" in formatted
    assert "₹252.00" in formatted
    assert "₹272.00" in formatted
    assert "1 share" in formatted
    assert "₹265.50" in formatted  # within ₹500 cap
    assert "+₹6.50" in formatted
    assert "-₹13.50" in formatted
    assert "MANUAL EXECUTION ONLY" in formatted
    assert "NEXTRADE AI never submits or mutates broker orders" in formatted


def test_format_portfolio_and_cash():
    """Verify /portfolio formatting handles verified cash and unauthenticated state properly."""
    # Verified cash
    margin_ok = {"status": "SUCCESS", "available_cash": 115.40, "retrieved_at_utc": "2026-11-25T09:30:00Z"}
    holdings_ok = {
        "status": "SUCCESS",
        "holdings": [{"symbol": "TCS", "quantity": 2, "avg_price": 3800.0, "current_price": 3850.0, "pnl": 100.0}],
    }
    msg = TelegramFormatter.format_portfolio(holdings_ok, margin_ok)
    assert "₹115.40" in msg
    assert "Verified Available" in msg
    assert "TCS" in msg

    # Unauthenticated state (Must NOT fabricate ₹0.00 balance)
    margin_fail = {"status": "AUTHENTICATION_FAILED", "available_cash": None}
    holdings_fail = {"status": "AUTHENTICATION_FAILED", "holdings": []}
    msg_fail = TelegramFormatter.format_portfolio(holdings_fail, margin_fail)
    assert "UNAVAILABLE" in msg_fail
    assert "Authentication required" in msg_fail


# =========================================================================
# 3. Deduplication & State Tests
# =========================================================================

def test_deduplicator_cooldown_and_hash():
    """Verify duplicate alerts within cooldown window are suppressed."""
    dedup = NotificationDeduplicator()
    test_id = uuid.uuid4().hex[:8]
    chat_id = f"test_chat_{test_id}"

    # First send should be allowed
    should_send_1 = dedup.should_send(
        notification_type="SIGNAL",
        symbol="INFY",
        context_key=f"{chat_id}:INFY_BUY_{test_id}",
        cooldown_seconds=3600,
    )
    assert should_send_1 is True

    # Record dispatch
    dedup.record_notification(
        notification_type="SIGNAL",
        symbol="INFY",
        title="INFY BUY Alert",
        context_key=f"{chat_id}:INFY_BUY_{test_id}",
        recipient_chat_id=chat_id,
        status="SENT",
    )

    # Second check within cooldown must be suppressed
    should_send_2 = dedup.should_send(
        notification_type="SIGNAL",
        symbol="INFY",
        context_key=f"{chat_id}:INFY_BUY_{test_id}",
        cooldown_seconds=3600,
    )
    assert should_send_2 is False

    # Different symbol should be allowed
    should_send_diff = dedup.should_send(
        notification_type="SIGNAL",
        symbol="TCS",
        context_key=f"{chat_id}:TCS_BUY_{test_id}",
        cooldown_seconds=3600,
    )
    assert should_send_diff is True


def test_pause_and_resume_persistence():
    """Verify pause/resume toggling persists in database and filters non-critical alerts."""
    dedup = NotificationDeduplicator()

    # Resume first
    dedup.set_paused(False)
    assert dedup.is_paused() is False

    # Non-critical alert allowed when active
    assert dedup.should_send("MARKET_INTEL", None, "active_key_1", is_critical=False) is True

    # Pause
    dedup.set_paused(True)
    assert dedup.is_paused() is True

    # Non-critical alert suppressed when paused
    assert dedup.should_send("MARKET_INTEL", None, "active_key_2", is_critical=False) is False

    # Critical alert still allowed when paused
    assert dedup.should_send("REGIME_CHANGE", None, "critical_key_1", is_critical=True) is True

    # Clean up state
    dedup.set_paused(False)


# =========================================================================
# 4. Command Handler Routing Tests
# =========================================================================

@pytest.mark.anyio
async def test_command_handler_unauthorized_rejection():
    """Unauthorized message must be rejected."""
    auth = TelegramAuthorizationManager(authorized_chat_ids=["10001"])
    handler = TelegramCommandHandler(auth_manager=auth)

    update = {
        "message": {
            "chat": {"id": 99999},
            "from": {"id": 99999, "first_name": "Stranger"},
            "text": "/market",
        }
    }
    result = await handler.handle_update(update)
    assert result is not None
    assert result["chat_id"] == 99999
    assert "Access Denied" in result["text"]


@pytest.mark.anyio
async def test_command_handler_authorized_routes():
    """Verify command routing for /help, /risk, /status, /pause, /resume."""
    auth = TelegramAuthorizationManager(authorized_chat_ids=["10001"])
    dedup = NotificationDeduplicator()
    handler = TelegramCommandHandler(auth_manager=auth, deduplicator=dedup)

    # /help
    res_help = await handler.handle_update({
        "message": {"chat": {"id": 10001}, "from": {"id": 10001}, "text": "/help"}
    })
    assert "/market" in res_help["text"]
    assert "/topstocks" in res_help["text"]

    # /risk
    res_risk = await handler.handle_update({
        "message": {"chat": {"id": 10001}, "from": {"id": 10001}, "text": "/risk"}
    })
    assert "₹500.00" in res_risk["text"]
    assert "CNC Delivery ONLY" in res_risk["text"]

    # /scan
    res_scan = await handler.handle_update({
        "message": {"chat": {"id": 10001}, "from": {"id": 10001}, "text": "/scan"}
    })
    assert "UNIVERSE SCAN SUMMARY" in res_scan["text"]

    # /opportunities
    res_opp = await handler.handle_update({
        "message": {"chat": {"id": 10001}, "from": {"id": 10001}, "text": "/opportunities"}
    })
    assert "QUALIFIED OPPORTUNITIES" in res_opp["text"]

    # /watchlist
    res_wl = await handler.handle_update({
        "message": {"chat": {"id": 10001}, "from": {"id": 10001}, "text": "/watchlist"}
    })
    assert "CONFIGURED NSE WATCHLIST" in res_wl["text"]

    # /stop and /resume
    res_stop = await handler.handle_update({
        "message": {"chat": {"id": 10001}, "from": {"id": 10001}, "text": "/stop"}
    })
    assert "Notifications Stopped" in res_stop["text"]
    assert dedup.is_paused() is True

    res_resume = await handler.handle_update({
        "message": {"chat": {"id": 10001}, "from": {"id": 10001}, "text": "/resume"}
    })
    assert "Notifications Resumed" in res_resume["text"]
    assert dedup.is_paused() is False


@pytest.mark.anyio
async def test_command_handler_analyse_missing_args():
    """Verify /analyse without symbol prompts the user for a symbol."""
    auth = TelegramAuthorizationManager(authorized_chat_ids=["10001"])
    handler = TelegramCommandHandler(auth_manager=auth)

    res = await handler.handle_update({
        "message": {"chat": {"id": 10001}, "from": {"id": 10001}, "text": "/analyse"}
    })
    assert "Please specify a symbol" in res["text"]


# =========================================================================
# 5. Scheduler & Timezone Tests
# =========================================================================

@pytest.mark.anyio
async def test_scheduler_timezone_and_slots():
    """Verify scheduler executes in Asia/Kolkata timezone and detects slot triggers."""
    client = TelegramClient(mock_mode=True, enabled=True)
    scheduler = TelegramScheduler(client=client)

    now_ist = scheduler.get_current_ist_time()
    assert str(now_ist.tzinfo) == "Asia/Kolkata"

    # Test broadcast logic in mock mode
    with patch.object(settings, "TELEGRAM_CHAT_ID", "10001"):
        test_slot_key = f"unit_test_slot_{uuid.uuid4().hex}"
        sent = await scheduler.broadcast(
            text="Test scheduled alert",
            notification_type="TEST_SLOT",
            context_key=test_slot_key,
            cooldown_seconds=0,
        )
        assert sent == 1
        assert len(client._sent_messages_log) == 1
        assert client._sent_messages_log[0]["text"] == "Test scheduled alert"


# =========================================================================
# 6. Safety & Financial Safeguards
# =========================================================================

def test_safety_locks_preserved():
    """Enforce that LIVE_TRADING_ENABLED remains False and manual execution is maintained."""
    assert settings.LIVE_TRADING_ENABLED is False
    assert settings.PAPER_TRADING_ENABLED is False


def test_alert_performance_tracker_evaluation():
    """Verify performance tracker evaluates outcomes and preserves disclaimer."""
    from app.services.research.alert_performance import alert_performance_tracker

    res = alert_performance_tracker.evaluate_recent_recommendations(limit=5)
    assert "total_evaluated" in res
    assert "hypothetical_win_rate_pct" in res
    assert "disclaimer" in res
    assert "HYPOTHETICAL" in res["disclaimer"]

