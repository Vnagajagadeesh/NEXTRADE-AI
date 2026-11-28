"""NEXTRADE AI — Phase 23: Portfolio & Watchlist Intelligence Tests.

Covers:
1. Empty portfolio & unauthenticated Groww account
2. Multiple holdings, allocation %, sector concentration, observed risks
3. Missing average price & missing/stale market price (no P&L fabrication)
4. Watchlist validation, duplicate prevention, add/remove, and restart persistence
5. Telegram formatting for /portfolio, /watchlist, /analyse (nested keys), /market (atr_pct)
6. Safety locks preserved
"""

import json
import uuid
from unittest.mock import patch
import pytest

from app.config import settings
from app.core.research.portfolio_intelligence import PortfolioIntelligenceEngine
from app.core.research.watchlist_manager import WatchlistManager, WATCHLIST_STATE_KEY
from app.services.telegram.deduplicator import NotificationDeduplicator
from app.services.telegram.formatter import TelegramFormatter
from app.services.telegram.command_handler import TelegramCommandHandler
from app.services.telegram.authorization import TelegramAuthorizationManager


def test_empty_portfolio_and_unauthenticated_groww():
    """Empty holdings & unauthenticated Groww must never fabricate cash or P&L."""
    holdings_resp = {"status": "AUTHENTICATION_FAILED", "holdings": []}
    margin_resp = {"status": "AUTHENTICATION_FAILED", "clear_cash": None}
    intel = PortfolioIntelligenceEngine.analyze_portfolio(holdings_resp, margin_resp)
    assert intel["cash_verified"] is False
    assert intel["available_cash"] is None
    assert intel["holdings_count"] == 0
    assert intel["total_market_value"] is None
    assert intel["total_unrealized_pnl"] is None

    msg = TelegramFormatter.format_portfolio(holdings_resp, margin_resp, portfolio_intel=intel)
    assert "UNAVAILABLE" in msg
    assert "Authentication required" in msg


def test_multiple_holdings_concentration_and_missing_avg_or_market_price():
    """Verify allocation %, sector concentration, and no P&L fabrication on missing avg/CMP."""
    holdings_resp = {
        "status": "SUCCESS",
        "holdings": [
            {"trading_symbol": "TCS", "quantity": 2, "average_price": 2500.0},
            {"trading_symbol": "INFY", "quantity": 1, "average_price": 0.0},      # missing avg price
            {"trading_symbol": "ITC", "quantity": 1, "average_price": 400.0},     # stale/missing CMP
        ],
    }
    margin_resp = {"status": "SUCCESS", "clear_cash": 450.25, "retrieved_at_utc": "2026-11-28T10:00:00Z"}

    def fake_lookup(sym: str):
        if sym == "TCS":
            return {"status": "SUCCESS", "current_price": 2600.0, "is_live_price": False, "is_stale": False, "technical_analysis": {"atr_14": 40.0, "relative_volume": 1.1}}
        if sym == "INFY":
            return {"status": "SUCCESS", "current_price": 1500.0, "is_live_price": False, "is_stale": False, "technical_analysis": {"atr_14": 20.0, "relative_volume": 1.0}}
        # ITC is stale -> must be rejected
        return {"status": "DATA_UNAVAILABLE", "current_price": None, "is_stale": True}

    intel = PortfolioIntelligenceEngine.analyze_portfolio(holdings_resp, margin_resp, price_lookup=fake_lookup)
    assert intel["cash_verified"] is True
    assert intel["available_cash"] == 450.25
    assert intel["holdings_count"] == 3
    # TCS=5200, INFY=1500, ITC=cost 400 -> total valuation incomplete because ITC price missing
    assert intel["total_market_value"] is None
    assert intel["total_unrealized_pnl"] is None

    by_sym = {h["symbol"]: h for h in intel["holdings"]}
    assert by_sym["TCS"]["unrealized_pnl"] == 200.0
    assert by_sym["INFY"]["unrealized_pnl"] is None  # missing avg price
    assert "MISSING_AVG_PRICE" in by_sym["INFY"]["observed_risk_flags"]
    assert by_sym["ITC"]["current_price"] is None     # stale price rejected
    assert "UNVERIFIED_PRICE" in by_sym["ITC"]["observed_risk_flags"]
    assert any("CONCENTRATION" in r for r in intel["observed_risks"])

    msg = TelegramFormatter.format_portfolio(holdings_resp, margin_resp, portfolio_intel=intel)
    assert "₹450.25" in msg
    assert "Sector Concentration" in msg
    assert "Observed Portfolio Risks" in msg
    assert "CMP UNAVAILABLE" in msg


def test_watchlist_validation_duplicates_and_restart_persistence():
    """Watchlist validates NSE symbols, prevents duplicates, and persists across restarts."""
    dedup = NotificationDeduplicator()
    # Start clean
    dedup.set_state(WATCHLIST_STATE_KEY, json.dumps(["RELIANCE.NS"]))
    wm = WatchlistManager(deduplicator=dedup)

    # Invalid symbols rejected
    assert wm.add_symbol("")["status"] == "INVALID_SYMBOL"
    assert wm.add_symbol("^NSEI")["status"] == "INVALID_SYMBOL"
    assert wm.add_symbol("BAD SYMBOL")["status"] == "INVALID_SYMBOL"

    # Valid add
    res_add = wm.add_symbol("wipro")
    assert res_add["success"] is True
    assert res_add["symbol"] == "WIPRO.NS"

    # Duplicate prevented
    res_dup = wm.add_symbol("WIPRO.NS")
    assert res_dup["success"] is False
    assert res_dup["status"] == "DUPLICATE"

    # Simulate Railway container restart with a fresh WatchlistManager instance
    wm_restarted = WatchlistManager(deduplicator=NotificationDeduplicator())
    assert "WIPRO.NS" in wm_restarted.get_symbols()
    assert "RELIANCE.NS" in wm_restarted.get_symbols()

    # Remove
    res_rm = wm_restarted.remove_symbol("WIPRO")
    assert res_rm["success"] is True
    assert "WIPRO.NS" not in wm_restarted.get_symbols()


def test_formatter_analyse_and_market_nested_keys():
    """Verify /analyse reads nested technical_analysis/fundamental_analysis and /market reads atr_pct."""
    res = {
        "symbol": "TCS.NS",
        "company_name": "Tata Consultancy Services Ltd",
        "sector": "Information Technology",
        "current_price": 2572.5,
        "composite_score": 88.0,
        "is_live_price": False,
        "price_source": "YAHOO_FINANCE_DELAYED",
        "retrieved_at_utc": "2026-11-28T16:55:00Z",
        "technical_analysis": {
            "technical_score": 90.0,
            "trend": "UPTREND",
            "rsi_14": 62.6,
            "ema_20": 2450.0,
            "ema_50": 2380.0,
        },
        "fundamental_analysis": {
            "fundamental_score": 85.0,
            "pe_ratio": 25.4,
            "roe_percent": 42.1,
            "debt_to_equity_ratio": 0.05,
            "profit_margin_percent": 19.2,
        },
    }
    txt = TelegramFormatter.format_stock_research("TCS", res)
    assert "Technicals: 90.0 | Fundamentals: 85.0" in txt
    assert "UPTREND" in txt
    assert "62.6" in txt
    assert "DELAYED/RESEARCH ONLY" in txt

    intel = {
        "regime": "BULLISH",
        "regime_reason": "Above EMAs",
        "benchmark_symbol": "^NSEI",
        "current_price": 25607.2,
        "change_percent": -1.07,
        "rsi_14": 66.0,
        "atr_pct": 1.12,
        "market_session_status": "MARKET_CLOSED",
        "market_session_reason": "Weekend",
        "is_live_price": False,
        "data_source": "YAHOO_FINANCE_DELAYED",
    }
    m_txt = TelegramFormatter.format_market_intelligence(intel)
    assert "1.12%" in m_txt
    assert "MARKET_CLOSED" in m_txt


@pytest.mark.anyio
async def test_telegram_watchlist_add_remove_commands():
    """Verify /watchlist add and remove commands route cleanly without crashing."""
    auth = TelegramAuthorizationManager(authorized_chat_ids=["10001"])
    dedup = NotificationDeduplicator()
    dedup.set_state(WATCHLIST_STATE_KEY, json.dumps(["RELIANCE.NS"]))
    handler = TelegramCommandHandler(auth_manager=auth, deduplicator=dedup)

    add_res = await handler.handle_update({"message": {"chat": {"id": 10001}, "from": {"id": 10001}, "text": "/watchlist add INFY"}})
    assert "Added INFY.NS" in add_res["text"]

    list_res = await handler.handle_update({"message": {"chat": {"id": 10001}, "from": {"id": 10001}, "text": "/watchlist"}})
    assert "CONFIGURED NSE WATCHLIST" in list_res["text"]
    assert "INFY" in list_res["text"]

    rm_res = await handler.handle_update({"message": {"chat": {"id": 10001}, "from": {"id": 10001}, "text": "/watchlist remove INFY"}})
    assert "Removed INFY.NS" in rm_res["text"]

    assert settings.LIVE_TRADING_ENABLED is False
    assert settings.PAPER_TRADING_ENABLED is False
