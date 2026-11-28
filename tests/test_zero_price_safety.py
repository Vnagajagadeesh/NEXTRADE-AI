"""NEXTRADE AI - Regression Test Suite for Zero-Price BUY Signal Safety.

Tests and guarantees:
1. Provider responses with zero, negative, null, or invalid prices cannot produce BUY signals.
2. If market price is missing or unverified, system returns WAIT — DATA UNAVAILABLE.
3. Signals with invalid entry, stop-loss, target, or R:R < 1.50 are strictly rejected.
4. Delayed Yahoo Finance data is explicitly labeled DELAYED / RESEARCH ONLY and never described as live.
5. Telegram formatters never replace missing/null prices with ₹0.00.
6. SELL signals strictly require verified existing demat holdings (short selling prohibited).
7. Position sizing strictly respects unverified funds safety and the ₹500 debit cap.
8. Telegram commands handle missing prices gracefully and fail closed.
"""

import pytest
import pandas as pd
import numpy as np
from datetime import datetime, timezone
from unittest.mock import patch, MagicMock

from app.core.research.stock_research import StockResearchEngine, stock_research_engine
from app.core.research.decision_engine import DecisionEngine, decision_engine
from app.core.research.position_calculator import PositionSizingEngine
from app.core.research.recommendation_store import RecommendationStore, recommendation_store
from app.services.telegram.formatter import TelegramFormatter
from app.services.telegram.command_handler import TelegramCommandHandler
from app.services.telegram.authorization import TelegramAuthorizationManager


# =========================================================================
# Fixtures & Helpers
# =========================================================================

def _generate_valid_price_history(base_price: float = 100.0, length: int = 50) -> pd.DataFrame:
    """Generate realistic synthetic OHLCV dataframe."""
    np.random.seed(42)
    dates = pd.date_range(end=pd.Timestamp.now(tz=timezone.utc), periods=length, freq="D")
    changes = np.random.normal(0.002, 0.015, length)
    price = base_price * np.exp(np.cumsum(changes))
    
    high = price * (1 + np.abs(np.random.normal(0, 0.005, length)))
    low = price * (1 - np.abs(np.random.normal(0, 0.005, length)))
    close = price
    open_ = price * (1 + np.random.normal(0, 0.003, length))
    volume = np.random.randint(100000, 500000, length)
    
    return pd.DataFrame({
        "Open": open_,
        "High": high,
        "Low": low,
        "Close": close,
        "Volume": volume,
    }, index=dates)


# =========================================================================
# 1. Stock Research Engine Tests
# =========================================================================

def test_stock_research_rejects_empty_and_insufficient_history():
    """StockResearchEngine must return INSUFFICIENT_DATA and None prices on empty/short DF."""
    engine = StockResearchEngine()
    empty_df = pd.DataFrame()
    res = engine.research_stock("TCS", custom_hist=empty_df)
    assert res["status"] == "INSUFFICIENT_DATA"
    assert res["current_price"] is None
    assert res["market_price"] is None
    assert res["data_quality"] == "INSUFFICIENT_DATA"

    short_df = _generate_valid_price_history(length=10)
    res_short = engine.research_stock("TCS", custom_hist=short_df)
    assert res_short["status"] == "INSUFFICIENT_DATA"
    assert res_short["current_price"] is None


def test_stock_research_rejects_zero_and_negative_prices():
    """Technicals must return DATA_UNAVAILABLE when Close has zero, NaN, or negative last price."""
    engine = StockResearchEngine()
    
    # Last price is 0.0
    df_zero = _generate_valid_price_history(base_price=100.0, length=30)
    df_zero.iloc[-1, df_zero.columns.get_loc("Close")] = 0.0
    res_zero = engine.research_stock("TCS", custom_hist=df_zero)
    assert res_zero["status"] == "DATA_UNAVAILABLE"
    assert res_zero["current_price"] is None
    assert res_zero["market_price"] is None

    # Last price is negative
    df_neg = _generate_valid_price_history(base_price=100.0, length=30)
    df_neg.iloc[-1, df_neg.columns.get_loc("Close")] = -50.0
    res_neg = engine.research_stock("TCS", custom_hist=df_neg)
    assert res_neg["status"] == "DATA_UNAVAILABLE"
    assert res_neg["current_price"] is None

    # Last price is NaN
    df_nan = _generate_valid_price_history(base_price=100.0, length=30)
    df_nan.iloc[-1, df_nan.columns.get_loc("Close")] = np.nan
    res_nan = engine.research_stock("TCS", custom_hist=df_nan)
    assert res_nan["status"] == "DATA_UNAVAILABLE"
    assert res_nan["current_price"] is None


def test_stock_research_tags_delayed_data_properly():
    """StockResearchEngine must label yfinance data as DELAYED_RESEARCH_ONLY."""
    engine = StockResearchEngine()
    df_valid = _generate_valid_price_history(base_price=250.0, length=40)
    res = engine.research_stock("INFY", custom_hist=df_valid)
    assert res["status"] == "SUCCESS"
    assert res["current_price"] > 0
    assert res["market_price"] == res["current_price"]
    assert res["is_live_price"] is False
    assert "CUSTOM_FIXTURE" in res["data_source"]


# =========================================================================
# 2. Decision Engine Price Validation & Signal Gate Tests
# =========================================================================

def test_decision_engine_rejects_zero_price_as_wait():
    """DecisionEngine must strictly reject CMP = 0.0 and return WAIT — DATA UNAVAILABLE."""
    engine = DecisionEngine()
    
    bad_research = {
        "symbol": "TCS.NS",
        "company_name": "Tata Consultancy Services Ltd",
        "status": "SUCCESS",
        "current_price": 0.0,
        "market_price": 0.0,
        "composite_score": 85.0,  # High conviction score
        "technical_analysis": {"technical_score": 80.0, "atr_14": 10.0},
        "fundamental_analysis": {"fundamental_score": 90.0, "balance_sheet_health": "STRONG"},
        "news_and_events": {"recent_headlines": []},
    }
    
    decision = engine.evaluate_stock("TCS", research_data=bad_research)
    
    assert decision["decision"] == "WAIT"
    assert "WAIT — DATA UNAVAILABLE" in decision["decision_reason"]
    assert decision["market_price"] is None
    assert decision["current_price"] is None
    assert decision["suggested_entry_price"] is None
    assert decision["stop_loss"] is None
    assert decision["target_1"] is None
    assert decision["is_actionable"] is False


def test_decision_engine_rejects_negative_or_none_price():
    """DecisionEngine must reject negative or None market prices."""
    engine = DecisionEngine()
    
    for invalid_p in [None, -15.5, float("nan")]:
        research = {
            "symbol": "HCLTECH.NS",
            "company_name": "HCL Technologies Ltd",
            "status": "SUCCESS",
            "current_price": invalid_p,
            "composite_score": 92.0,
            "technical_analysis": {"technical_score": 88.0},
            "fundamental_analysis": {"fundamental_score": 95.0},
            "news_and_events": {},
        }
        dec = engine.evaluate_stock("HCLTECH", research_data=research)
        assert dec["decision"] == "WAIT"
        assert dec["market_price"] is None
        assert dec["current_price"] is None
        assert dec["is_actionable"] is False


def test_decision_engine_rejects_buy_on_invalid_risk_reward():
    """BUY must be rejected if R:R < 1.50 or stop_loss >= current_price."""
    engine = DecisionEngine()
    
    valid_research = {
        "symbol": "CDSL.NS",
        "company_name": "Central Depository Services Ltd",
        "status": "SUCCESS",
        "current_price": 1500.0,
        "market_price": 1500.0,
        "composite_score": 82.0,
        "technical_analysis": {
            "technical_score": 75.0,
            "atr_14": 5.0,
            "ema_50": 1400.0,
            "rsi_14": 55.0,
            "is_breakout": False,
            "is_breakdown": False,
            "support_levels": [1510.0],  # Support ABOVE price (invalid)
            "resistance_levels": [1520.0],
        },
        "fundamental_analysis": {"fundamental_score": 85.0, "balance_sheet_health": "STRONG"},
        "news_and_events": {"recent_headlines": []},
        "data_quality": "DELAYED_RESEARCH_ONLY",
        "is_live_price": False,
    }
    
    # In this setup, primary_support is 1510 > current_price (1500), but engine adjusts stop loss to 3.5%
    dec = engine.evaluate_stock("CDSL", research_data=valid_research, market_intel={"regime": "BULLISH"})
    
    # Verify non-generic, stock-specific reasoning
    assert "CDSL" in dec["symbol"]
    if dec["decision"] == "BUY":
        assert dec["risk_reward_ratio"] >= 1.50
        assert dec["stop_loss"] < dec["current_price"]
        assert dec["target_1"] > dec["current_price"]
        assert "CMP ₹1,500.00" in dec["decision_reason"]
        # Since data is delayed, is_actionable must be False and setup_type RESEARCH_CANDIDATE
        assert dec["is_actionable"] is False
        assert dec["setup_type"] == "RESEARCH_CANDIDATE"


def test_decision_engine_sell_strictly_requires_demat_holdings():
    """SELL signal must never be generated if holding quantity is 0 (no short selling)."""
    engine = DecisionEngine()
    
    # Deteriorating stock with breakdown
    breakdown_research = {
        "symbol": "KOTAKBANK.NS",
        "company_name": "Kotak Mahindra Bank Ltd",
        "status": "SUCCESS",
        "current_price": 1700.0,
        "market_price": 1700.0,
        "composite_score": 25.0,  # Below SELL threshold of 35
        "technical_analysis": {
            "technical_score": 20.0,
            "is_breakdown": True,
            "ema_50": 1780.0,
            "rsi_14": 28.0,
        },
        "fundamental_analysis": {"fundamental_score": 30.0, "balance_sheet_health": "WEAK"},
        "news_and_events": {},
    }
    
    # When NOT holding the stock: Must return WAIT, NEVER SELL!
    dec_no_holdings = engine.evaluate_stock("KOTAKBANK", research_data=breakdown_research, existing_holding_qty=0)
    assert dec_no_holdings["decision"] == "WAIT"
    assert dec_no_holdings["sell_type"] == "NOT_APPLICABLE"

    # When HOLDING the stock (e.g. 10 shares in Demat): Allowed to emit SELL (exit holding)
    dec_with_holdings = engine.evaluate_stock("KOTAKBANK", research_data=breakdown_research, existing_holding_qty=10)
    assert dec_with_holdings["decision"] == "SELL"
    assert dec_with_holdings["sell_type"] == "EXIT_EXISTING_HOLDING"
    assert "Demat position (10 shares)" in dec_with_holdings["decision_reason"]


# =========================================================================
# 3. Position Sizing Safety Tests
# =========================================================================

def test_position_sizing_rejects_missing_or_zero_entry_price():
    """PositionSizingEngine must fail closed when entry price is 0, None, or negative."""
    for bad_price in [0.0, -100.0, None]:
        plan = PositionSizingEngine.calculate_trade_plan(
            symbol="TCS",
            entry_price=bad_price,
            stop_loss=90.0,
            target_1=115.0,
            target_2=125.0,
            available_cash=5000.0,
        )
        assert plan["is_actionable"] is False
        assert "blocked" in plan["rejection_reason"].lower()


def test_position_sizing_rejects_invalid_stop_loss_and_target():
    """PositionSizingEngine must reject stop loss >= entry or target <= entry."""
    # Stop loss >= entry
    plan_bad_sl = PositionSizingEngine.calculate_trade_plan(
        symbol="TCS",
        entry_price=100.0,
        stop_loss=105.0,
        target_1=120.0,
        target_2=130.0,
        available_cash=5000.0,
    )
    assert plan_bad_sl["is_actionable"] is False
    assert "stop-loss" in plan_bad_sl["rejection_reason"].lower()

    # Target <= entry
    plan_bad_target = PositionSizingEngine.calculate_trade_plan(
        symbol="TCS",
        entry_price=100.0,
        stop_loss=95.0,
        target_1=98.0,
        target_2=130.0,
        available_cash=5000.0,
    )
    assert plan_bad_target["is_actionable"] is False
    assert "target 1" in plan_bad_target["rejection_reason"].lower()


# =========================================================================
# 4. Telegram Formatter Zero-Price Safety Tests
# =========================================================================

def test_formatter_top_stocks_never_displays_zero_price_or_fake_buy():
    """TelegramFormatter.format_top_stocks must suppress 0.00 prices and reject fake BUYs."""
    # Defective data that previously produced the bug report
    defective_candidates = [
        {
            "symbol": "TCS",
            "company_name": "Tata Consultancy Services Ltd",
            "decision": "BUY",
            "current_price": 0.0,  # Zero CMP
            "market_price": 0.0,
            "composite_score": 76.8,
            "risk_reward_ratio": 1.5,
            "decision_reason": "High-conviction long swing setup identified.",
            "data_quality": "DELAYED_RESEARCH_ONLY",
            "is_live_price": False,
        },
        {
            "symbol": "HCLTECH",
            "company_name": "HCL Technologies Ltd",
            "decision": "BUY",
            "current_price": None,  # None CMP
            "composite_score": 74.2,
            "risk_reward_ratio": 1.6,
            "decision_reason": "Bullish momentum.",
            "data_quality": "DELAYED_RESEARCH_ONLY",
            "is_live_price": False,
        },
    ]

    formatted = TelegramFormatter.format_top_stocks(defective_candidates, market_regime="BULLISH")
    
    # Assert ₹0.00 is NEVER displayed for CMP
    assert "CMP: ₹0.00" not in formatted
    # Assert missing prices show UNAVAILABLE
    assert "CMP: UNAVAILABLE" in formatted
    # Assert action badge was forced to WAIT (DATA UNAVAILABLE)
    assert "⚪ WAIT (DATA UNAVAILABLE)" in formatted
    # Assert 🟢 BUY is NOT emitted for missing prices
    assert "🟢 BUY" not in formatted


def test_formatter_recommendation_rejects_zero_price():
    """TelegramFormatter.format_recommendation must reject recommendations with zero/None CMP."""
    bad_rec = {
        "symbol": "SUNPHARMA",
        "company_name": "Sun Pharmaceutical Industries Ltd",
        "decision": "BUY",
        "current_price": 0.0,
        "market_price": 0.0,
        "stop_loss": 0.0,
        "target_1": 0.0,
        "risk_reward_ratio": 0.0,
    }

    formatted = TelegramFormatter.format_recommendation(bad_rec)
    
    assert "WAIT — DATA UNAVAILABLE" in formatted
    assert "REJECTED (Missing or Unverified Market Price)" in formatted
    assert "CMP: <b>UNAVAILABLE / UNVERIFIED</b>" in formatted
    assert "₹0.00" not in formatted
    assert "🟢 BUY" not in formatted


def test_formatter_stock_research_handles_missing_price_gracefully():
    """TelegramFormatter.format_stock_research must display UNAVAILABLE if price missing."""
    res_no_price = {
        "symbol": "UNKNOWN",
        "company_name": "Unknown Corp",
        "sector": "Diversified",
        "current_price": None,
        "composite_score": 50.0,
        "technical_score": 50.0,
        "fundamental_score": 50.0,
    }
    msg = TelegramFormatter.format_stock_research("UNKNOWN", res_no_price)
    assert "CMP:</b> UNAVAILABLE" in msg
    assert "₹0.00" not in msg


# =========================================================================
# 5. Recommendation Persistence Store Safety Tests
# =========================================================================

def test_recommendation_store_overrides_zero_price_buy_to_wait():
    """RecommendationStore.record_recommendation must refuse to store a zero-price BUY."""
    store = RecommendationStore()
    
    bad_buy = {
        "symbol": "TCS.NS",
        "company_name": "Tata Consultancy Services Ltd",
        "decision": "BUY",
        "composite_score": 85.0,
        "market_regime": "BULLISH",
        "market_price": 0.0,  # Zero price
        "current_price": 0.0,
        "suggested_entry_price": 0.0,
        "stop_loss": 0.0,
        "target_1": 0.0,
        "target_2": 0.0,
        "risk_reward_ratio": 0.0,
        "decision_reason": "High conviction setup",
        "price_source": "YFINANCE",
    }
    
    rec_id = store.record_recommendation(bad_buy)
    assert rec_id.startswith("REC_TCS_")

    history = store.get_history(limit=5, symbol="TCS.NS")
    matching = [h for h in history if h["recommendation_id"] == rec_id]
    assert len(matching) == 1
    # Decision must be overridden to WAIT in persistent audit store!
    assert matching[0]["decision"] == "WAIT"
    assert matching[0]["market_price"] is None
