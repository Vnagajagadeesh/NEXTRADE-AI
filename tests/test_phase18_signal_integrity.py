"""NEXTRADE AI — Phase 18: Signal Integrity & False BUY Elimination Regression Tests.

Covers all 10 mandatory safety gates:
1. Delayed price BUY rejection
2. Stale price rejection
3. Zero price rejection
4. Suspicious ₹500 fallback / synthetic fallback rejection
5. Missing quote rejection
6. Zero affordable quantity rejection (e.g. KOTAKBANK at ₹500 + charges > ₹500)
7. Unauthenticated Groww rejection for funds-dependent sizing
8. Market-closed reporting & delayed data labeling
9. Invalid breadth data & flat advance/decline handling
10. No misleading BUY output in Telegram /signals
"""

from datetime import datetime, timezone, timedelta
from unittest.mock import patch, MagicMock
import pandas as pd
import numpy as np
import pytest

from app.config import settings
from app.core.research.stock_research import stock_research_engine
from app.core.research.decision_engine import DecisionEngine
from app.core.research.position_calculator import PositionSizingEngine
from app.core.research.market_intelligence import MarketIntelligenceEngine
from app.services.telegram.formatter import TelegramFormatter
from app.services.telegram.command_handler import TelegramCommandHandler
from app.services.telegram.authorization import TelegramAuthorizationManager


def _make_ohlcv(days: int = 40, base_price: float = 250.0, end_offset_days: int = 0, flat: bool = False) -> pd.DataFrame:
    end_dt = datetime.now(timezone.utc) - timedelta(days=end_offset_days)
    dates = pd.date_range(end=end_dt, periods=days, freq="B")
    if flat:
        closes = np.full(days, base_price)
    else:
        closes = np.linspace(base_price * 0.9, base_price, days)
    return pd.DataFrame(
        {
            "Open": closes * 0.995,
            "High": closes * 1.01,
            "Low": closes * 0.99,
            "Close": closes,
            "Volume": np.full(days, 500000),
        },
        index=dates,
    )


def test_delayed_price_buy_rejected_in_formatter_and_decision_engine():
    """Delayed yfinance prices must never produce an actionable BUY label."""
    engine = DecisionEngine()
    research = {
        "symbol": "WIPRO.NS",
        "company_name": "Wipro Ltd",
        "status": "SUCCESS",
        "current_price": 260.0,
        "market_price": 260.0,
        "price_source": "YAHOO_FINANCE_DELAYED",
        "data_quality": "DELAYED_RESEARCH_ONLY",
        "is_live_price": False,
        "is_stale": False,
        "composite_score": 82.0,
        "technical_analysis": {
            "technical_score": 85.0,
            "current_price": 260.0,
            "ema_50": 245.0,
            "rsi_14": 58.0,
            "atr_14": 4.0,
            "support_levels": [252.0],
            "resistance_levels": [275.0],
        },
        "fundamental_analysis": {"fundamental_score": 78.0, "balance_sheet_health": "HEALTHY"},
        "news_and_events": {},
    }
    dec = engine.evaluate_stock("WIPRO.NS", research_data=research, market_intel={"regime": "BULLISH"})
    assert dec["is_actionable"] is False
    assert dec["setup_type"] == "RESEARCH_CANDIDATE"

    plan = PositionSizingEngine.calculate_trade_plan(
        symbol="WIPRO.NS",
        entry_price=260.0,
        stop_loss=dec["stop_loss"],
        target_1=dec["target_1"],
        target_2=dec["target_2"],
        available_cash=500.0,
    )
    formatted = TelegramFormatter.format_recommendation(dec, plan)
    assert "BUY (CNC Delivery)" not in formatted
    assert "RESEARCH ONLY" in formatted


def test_stale_price_rejected():
    """Bars older than MAX_CANDLE_AGE_DAYS must be rejected as STALE_DATA -> WAIT."""
    stale_df = _make_ohlcv(days=40, base_price=250.0, end_offset_days=12)
    res = stock_research_engine.research_stock("WIPRO.NS", custom_hist=stale_df)
    assert res["status"] == "DATA_UNAVAILABLE"
    assert res["is_stale"] is True
    assert res["current_price"] is None

    dec = DecisionEngine().evaluate_stock("WIPRO.NS", research_data=res, market_intel={"regime": "BULLISH"})
    assert dec["decision"] == "WAIT"
    assert dec["is_actionable"] is False


def test_zero_price_rejected():
    """Zero close prices must be rejected as DATA_UNAVAILABLE."""
    df = _make_ohlcv(days=40, base_price=250.0)
    df.iloc[-1, df.columns.get_loc("Close")] = 0.0
    res = stock_research_engine.research_stock("WIPRO.NS", custom_hist=df)
    assert res["status"] == "DATA_UNAVAILABLE"
    assert res["current_price"] is None


def test_suspicious_500_fallback_and_synthetic_rejected():
    """Synthetic fallback DataFrames and flat-lined ₹500 fallback prices must be rejected."""
    # Case 1: Synthetic fallback attribute set by YFinanceAdapter
    synth_df = _make_ohlcv(days=40, base_price=500.0)
    synth_df.attrs["is_synthetic_fallback"] = True
    synth_df.attrs["data_source"] = "SYNTHETIC_FALLBACK"
    res_synth = stock_research_engine.research_stock("KOTAKBANK.NS", custom_hist=synth_df)
    assert res_synth["status"] == "DATA_UNAVAILABLE"
    assert res_synth["data_quality"] == "SYNTHETIC_FALLBACK_REJECTED"
    assert res_synth["current_price"] is None

    # Case 2: Flat-lined ₹500 placeholder series
    flat_df = _make_ohlcv(days=40, base_price=500.0, flat=True)
    res_flat = stock_research_engine.research_stock("KOTAKBANK.NS", custom_hist=flat_df)
    assert res_flat["status"] == "DATA_UNAVAILABLE"
    assert res_flat["current_price"] is None


def test_missing_quote_rejected():
    """Empty historical data must return INSUFFICIENT_DATA with None price."""
    res = stock_research_engine.research_stock("TCS.NS", custom_hist=pd.DataFrame())
    assert res["status"] == "INSUFFICIENT_DATA"
    assert res["current_price"] is None


def test_zero_affordable_quantity_rejected():
    """KOTAKBANK at ₹500.00 (+ charges > ₹500 cap) yields 0 affordable shares and blocks BUY."""
    plan = PositionSizingEngine.calculate_trade_plan(
        symbol="KOTAKBANK.NS",
        entry_price=500.0,
        stop_loss=480.0,
        target_1=530.0,
        target_2=550.0,
        available_cash=1000.0,
    )
    assert plan["is_actionable"] is False
    assert "500" in plan["rejection_reason"]

    rec = {
        "symbol": "KOTAKBANK.NS",
        "company_name": "Kotak Mahindra Bank",
        "decision": "BUY",
        "current_price": 500.0,
        "price_source": "NSE_LIVE",
        "is_live_price": True,
        "stop_loss": 480.0,
        "target_1": 530.0,
        "target_2": 550.0,
        "risk_reward_ratio": 1.50,
    }
    formatted = TelegramFormatter.format_recommendation(rec, plan)
    assert "BUY (CNC Delivery)" not in formatted
    assert "NOT AFFORDABLE" in formatted


def test_unauthenticated_groww_rejected_for_funds_sizing():
    """Unauthenticated Groww must fail closed and block actionable BUY formatting."""
    with patch("app.core.research.position_calculator.groww_service") as mock_groww:
        mock_groww.is_configured = False
        mock_groww.is_authenticated = False
        plan = PositionSizingEngine.calculate_trade_plan(
            symbol="WIPRO.NS",
            entry_price=260.0,
            stop_loss=250.0,
            target_1=275.0,
            target_2=285.0,
        )
    assert plan["is_actionable"] is False
    assert plan["funds_status"] == "UNAUTHENTICATED_OR_APPROVAL_REQUIRED"

    rec = {
        "symbol": "WIPRO.NS",
        "company_name": "Wipro Ltd",
        "decision": "BUY",
        "current_price": 260.0,
        "price_source": "NSE_LIVE",
        "is_live_price": True,
        "stop_loss": 250.0,
        "target_1": 275.0,
        "target_2": 285.0,
        "risk_reward_ratio": 1.50,
    }
    formatted = TelegramFormatter.format_recommendation(rec, plan)
    assert "BUY (CNC Delivery)" not in formatted
    assert "FUNDS UNVERIFIED" in formatted


def test_market_closed_reporting_and_delayed_banner():
    """Market intelligence must report MARKET_CLOSED and DELAYED/EOD status clearly."""
    bench_df = _make_ohlcv(days=60, base_price=24000.0)
    with patch("app.core.research.market_intelligence.is_nse_market_open", return_value=(False, "Weekend / Closed")):
        intel = MarketIntelligenceEngine().get_market_intelligence(benchmark_df=bench_df, universe_dfs={})
    assert intel["market_session_status"] == "MARKET_CLOSED"
    assert intel["is_live_price"] is False
    msg = TelegramFormatter.format_market_intelligence(intel)
    assert "MARKET_CLOSED" in msg
    assert "DELAYED / EOD" in msg


def test_invalid_breadth_data_and_unchanged_handling():
    """Synthetic breadth frames are rejected and flat cur==prev is counted as unchanged, not advance."""
    synth_df = _make_ohlcv(days=30, base_price=1000.0)
    synth_df.attrs["is_synthetic_fallback"] = True
    flat_df = _make_ohlcv(days=30, base_price=500.0, flat=True)
    universe_dfs = {"RELIANCE.NS": synth_df, "TCS.NS": flat_df}
    breadth, _ = MarketIntelligenceEngine()._compute_breadth_and_sectors(universe_dfs, provider=MagicMock())
    # RELIANCE rejected (synthetic), TCS has cur == prev -> unchanged=1, advances=0
    assert breadth["universe_sample_size"] == 1
    assert breadth["advances"] == 0
    assert breadth["unchanged"] == 1


@pytest.mark.anyio
async def test_no_misleading_buy_in_telegram_signals_for_tcs_kotakbank():
    """Telegram /signals must never show actionable BUY for delayed/unaffordable TCS or KOTAKBANK."""
    auth = TelegramAuthorizationManager(authorized_chat_ids=["10001"])
    handler = TelegramCommandHandler(auth_manager=auth)

    fake_opps = [
        {
            "symbol": "TCS.NS",
            "company_name": "Tata Consultancy Services",
            "decision": "BUY",
            "is_actionable": False,
            "is_live_price": False,
            "current_price": 3890.0,
            "market_price": 3890.0,
            "price_source": "YAHOO_FINANCE_DELAYED",
            "stop_loss": 3750.0,
            "target_1": 4100.0,
            "target_2": 4250.0,
            "risk_reward_ratio": 1.50,
            "composite_score": 78.0,
        },
        {
            "symbol": "KOTAKBANK.NS",
            "company_name": "Kotak Mahindra Bank",
            "decision": "BUY",
            "is_actionable": False,
            "is_live_price": False,
            "current_price": 500.0,
            "market_price": 500.0,
            "price_source": "YAHOO_FINANCE_DELAYED",
            "stop_loss": 480.0,
            "target_1": 530.0,
            "target_2": 550.0,
            "risk_reward_ratio": 1.50,
            "composite_score": 76.0,
        },
    ]

    with (
        patch("app.services.telegram.command_handler.recommendation_store.get_latest_recommendations", return_value=[]),
        patch("app.services.telegram.command_handler.decision_engine.scan_universe", return_value=fake_opps),
    ):
        res = await handler.handle_update({
            "message": {"chat": {"id": 10001}, "from": {"id": 10001}, "text": "/signals"}
        })

    text = res["text"]
    assert "BUY (CNC Delivery)" not in text
    assert "RESEARCH ONLY" in text or "WAIT" in text
    assert settings.LIVE_TRADING_ENABLED is False
    assert settings.PAPER_TRADING_ENABLED is False
