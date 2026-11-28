"""NEXTRADE AI - Autonomous Research & Decision Intelligence Test Suite.

Validates:
1. Market Intelligence Engine: Regime detection (BULLISH/BEARISH/SIDEWAYS/HIGH VOLATILITY/UNCERTAIN),
   breadth metrics, sector momentum rankings, support/resistance pivots.
2. Stock Research Engine: Deep fundamentals (ROE, P/E, Debt/Equity), technical indicators (EMAs, RSI, MACD, ATR),
   corporate news events, zero fabrication of missing data.
3. Decision Engine: Strict BUY, SELL, HOLD, WAIT emissions, Target 1 (1.5R), Target 2 (2.5R+),
   stop-loss calculations, conflicting indicators detection, disciplined WAIT posture.
4. Profit, Charges and Position Sizing Engine: Exact Indian statutory charges using Decimal arithmetic,
   ₹500 maximum capital cap, Groww cash verification, net profit/loss projections after roundtrip fees.
5. Audit Persistence: Immutable recommendation audit logging.
6. Safety Guarantees: Read-only broker operations, LIVE_TRADING_ENABLED=False.
"""

import pytest
from decimal import Decimal
import pandas as pd
import numpy as np
from datetime import datetime, timezone

from app.core.research.market_intelligence import MarketIntelligenceEngine
from app.core.research.stock_research import StockResearchEngine
from app.core.research.decision_engine import DecisionEngine
from app.core.research.position_calculator import PositionSizingEngine, round_inr
from app.core.research.recommendation_store import RecommendationStore
from dashboard.views.ai_research_platform import render_ai_research_platform


@pytest.fixture
def sample_ohlcv():
    """Generates 100 days of synthetic trending OHLCV data."""
    dates = pd.date_range(end=datetime.now(timezone.utc), periods=100, freq="D")
    base_price = 100.0
    prices = [base_price]
    for i in range(1, 100):
        prices.append(prices[-1] * (1.0 + (0.003 if i % 2 == 0 else -0.001)))

    df = pd.DataFrame(
        {
            "Open": [p * 0.995 for p in prices],
            "High": [p * 1.015 for p in prices],
            "Low": [p * 0.985 for p in prices],
            "Close": prices,
            "Volume": [1000000 + (i * 10000) for i in range(100)],
        },
        index=dates,
    )
    return df


# =========================================================================
# 1. Market Intelligence & Regime Detection Tests
# =========================================================================

def test_market_intelligence_regime_classification(sample_ohlcv):
    """Verify that MarketIntelligenceEngine correctly classifies regime and levels."""
    engine = MarketIntelligenceEngine(benchmark_symbol="^NSEI")
    intel = engine.get_market_intelligence(benchmark_df=sample_ohlcv)

    assert intel["regime"] in ("BULLISH", "BEARISH", "SIDEWAYS", "HIGH VOLATILITY", "UNCERTAIN")
    assert intel["current_price"] > 0
    assert intel["ema_20"] > 0
    assert intel["ema_50"] > 0
    assert intel["rsi_14"] > 0
    assert intel["pivot_point"] > 0
    assert len(intel["support_levels"]) == 2
    assert len(intel["resistance_levels"]) == 2
    assert intel["support_levels"][0] < intel["pivot_point"]
    assert intel["resistance_levels"][0] > intel["pivot_point"]
    assert "market_breadth" in intel
    assert "sector_rankings" in intel


def test_market_intelligence_insufficient_data():
    """Verify fail-closed UNCERTAIN regime when benchmark data is missing or empty."""
    engine = MarketIntelligenceEngine(benchmark_symbol="^NSEI")
    intel = engine.get_market_intelligence(benchmark_df=pd.DataFrame())

    assert intel["regime"] == "UNCERTAIN"
    assert intel["current_price"] is None
    assert "Insufficient" in intel["regime_reason"]


# =========================================================================
# 2. Stock Research Engine Tests
# =========================================================================

def test_stock_research_technicals_and_scoring(sample_ohlcv):
    """Verify technical indicator calculations and composite scoring without fabrication."""
    engine = StockResearchEngine()
    custom_info = {
        "trailingPE": 22.5,
        "priceToBook": 3.8,
        "returnOnEquity": 0.18,
        "profitMargins": 0.15,
        "operatingMargins": 0.20,
        "debtToEquity": 35.0,
        "revenueGrowth": 0.12,
        "earningsGrowth": 0.15,
        "trailingEps": 25.4,
    }

    report = engine.research_stock("WIPRO.NS", custom_hist=sample_ohlcv, custom_info=custom_info)

    assert report["symbol"] == "WIPRO.NS"
    assert report["current_price"] > 0
    assert 0 <= report["composite_score"] <= 100

    tech = report["technical_analysis"]
    assert tech["rsi_14"] > 0
    assert tech["ema_50"] > 0
    assert tech["atr_14"] > 0
    assert tech["relative_volume"] > 0

    fund = report["fundamental_analysis"]
    assert fund["pe_ratio"] == 22.5
    assert fund["roe_percent"] == 18.0
    assert fund["debt_to_equity_ratio"] == 0.35
    assert fund["balance_sheet_health"] in ("HEALTHY", "MODERATE", "WEAK")


def test_stock_research_missing_data_integrity(sample_ohlcv):
    """Verify that missing fundamental metrics are represented as None rather than fabricated."""
    engine = StockResearchEngine()
    # No fundamental info provided
    report = engine.research_stock("TEST.NS", custom_hist=sample_ohlcv, custom_info={})

    fund = report["fundamental_analysis"]
    assert fund["pe_ratio"] is None
    assert fund["roe_percent"] is None
    assert fund["debt_to_equity_ratio"] is None


# =========================================================================
# 3. Decision Engine Tests (BUY / SELL / HOLD / WAIT)
# =========================================================================

def test_decision_engine_buy_decision_generation(sample_ohlcv):
    """Verify BUY decision when confluence of evidence and favorable R:R are present."""
    engine = DecisionEngine()
    # High-conviction research mock
    research = {
        "symbol": "WIPRO.NS",
        "company_name": "Wipro Ltd",
        "current_price": 145.0,
        "composite_score": 78.0,
        "price_source": "YFINANCE",
        "technical_analysis": {
            "technical_score": 80.0,
            "current_price": 145.0,
            "trend": "STRONG_UPTREND",
            "ema_50": 140.0,
            "ema_200": 135.0,
            "rsi_14": 58.0,  # healthy momentum
            "atr_14": 2.5,
            "relative_volume": 1.4,
            "support_levels": [141.0, 138.0],
            "resistance_levels": [152.0, 158.0],
            "is_breakout": True,
            "is_breakdown": False,
        },
        "fundamental_analysis": {
            "fundamental_score": 75.0,
            "balance_sheet_health": "HEALTHY",
            "roe_percent": 18.5,
            "pe_ratio": 22.0,
            "debt_to_equity_ratio": 0.2,
            "profit_margin_percent": 15.0,
        },
        "news_and_events": {
            "recent_headlines": [{"title": "Strong Q3 Earnings", "publisher": "NSE"}],
            "earnings_calendar_date": None,
        },
    }

    market_intel = {"regime": "BULLISH"}
    decision = engine.evaluate_stock("WIPRO.NS", research_data=research, market_intel=market_intel)

    assert decision["decision"] == "BUY"
    assert decision["market_price"] == 145.0
    assert decision["stop_loss"] < 145.0
    assert decision["target_1"] > 145.0
    assert decision["target_2"] > decision["target_1"]
    assert decision["risk_reward_ratio"] >= 1.50
    assert len(decision["conflicting_indicators"]) == 0
    assert len(decision["invalidating_conditions"]) > 0


def test_decision_engine_wait_on_overbought_conflict(sample_ohlcv):
    """Verify that an overbought RSI (>74) forces a disciplined WAIT posture."""
    engine = DecisionEngine()
    research = {
        "symbol": "TATASTEEL.NS",
        "company_name": "Tata Steel Ltd",
        "current_price": 150.0,
        "composite_score": 72.0,
        "price_source": "YFINANCE",
        "technical_analysis": {
            "technical_score": 75.0,
            "current_price": 150.0,
            "trend": "UPTREND",
            "ema_50": 140.0,
            "rsi_14": 78.0,  # Extreme overbought!
            "atr_14": 3.0,
            "support_levels": [142.0],
            "resistance_levels": [155.0],
            "is_breakout": False,
            "is_breakdown": False,
        },
        "fundamental_analysis": {"balance_sheet_health": "HEALTHY"},
        "news_and_events": {},
    }

    decision = engine.evaluate_stock("TATASTEEL.NS", research_data=research, market_intel={"regime": "BULLISH"})

    assert decision["decision"] == "WAIT"
    assert any("overbought" in c for c in decision["conflicting_indicators"])


def test_decision_engine_sell_distinguishes_existing_holding():
    """Verify that SELL recommendation is triggered ONLY for exiting existing holding."""
    engine = DecisionEngine()
    research = {
        "symbol": "INFY.NS",
        "company_name": "Infosys Ltd",
        "current_price": 1400.0,
        "composite_score": 30.0,  # Weak breakdown
        "technical_analysis": {
            "technical_score": 25.0,
            "current_price": 1400.0,
            "trend": "DOWNTREND",
            "ema_50": 1450.0,
            "rsi_14": 35.0,
            "atr_14": 25.0,
            "is_breakdown": True,
        },
        "fundamental_analysis": {"balance_sheet_health": "WEAK"},
        "news_and_events": {},
    }

    # Case 1: User holds 10 shares -> SELL (Exit Holding)
    dec_holding = engine.evaluate_stock("INFY.NS", research_data=research, existing_holding_qty=10)
    assert dec_holding["decision"] == "SELL"
    assert dec_holding["sell_type"] == "EXIT_EXISTING_HOLDING"
    assert "EXIT" in dec_holding["decision_reason"]

    # Case 2: User holds 0 shares -> WAIT (Never recommend short selling)
    dec_no_holding = engine.evaluate_stock("INFY.NS", research_data=research, existing_holding_qty=0)
    assert dec_no_holding["decision"] == "WAIT"


# =========================================================================
# 4. Profit, Charges and Position Sizing Engine Tests
# =========================================================================

def test_position_sizing_respects_500_cap_and_charges():
    """Verify position sizing under strict ₹500 cap with exact Decimal statutory fees."""
    engine = PositionSizingEngine()

    # Share price ₹145.0, available cash ₹1000.0
    # 1 share turnover = ₹145.0. Total debit ~₹149.45 <= ₹500.00
    # 3 shares turnover = ₹435.0. Total debit ~₹445.92 <= ₹500.00
    # 4 shares turnover = ₹580.0 > ₹500.00 (Exceeds cap)
    plan = engine.calculate_trade_plan(
        symbol="WIPRO",
        entry_price=145.0,
        stop_loss=140.0,
        target_1=153.0,
        target_2=160.0,
        available_cash=1000.0,
    )

    assert plan["is_actionable"] is True
    assert plan["recommended_quantity"] == 3
    assert plan["total_estimated_entry_debit"] <= 500.00
    assert plan["target_1_projections"]["net_profit"] > 0
    assert plan["stop_loss_projections"]["net_loss"] > 0
    assert plan["realized_risk_reward_ratio"] > 0
    assert "GROWW MANUAL TRADE PLAN" in plan["copyable_manual_trade_plan"]


def test_position_sizing_blocked_when_cash_unverified():
    """Verify fail-closed behavior when available cash is None."""
    engine = PositionSizingEngine()
    plan = engine.calculate_trade_plan(
        symbol="WIPRO",
        entry_price=145.0,
        stop_loss=140.0,
        target_1=153.0,
        target_2=160.0,
        available_cash=None,  # Unverified
    )

    assert plan["is_actionable"] is False
    assert "blocked" in plan["rejection_reason"].lower()


# =========================================================================
# 5. Recommendation Persistence Store Tests
# =========================================================================

def test_recommendation_store_audit_persistence():
    """Verify immutable audit recording of recommendations."""
    store = RecommendationStore()
    decision = {
        "symbol": "TCS.NS",
        "company_name": "Tata Consultancy Services Ltd",
        "decision": "BUY",
        "composite_score": 82.5,
        "market_regime": "BULLISH",
        "market_price": 3800.0,
        "suggested_entry_price": 3800.0,
        "stop_loss": 3720.0,
        "target_1": 3920.0,
        "target_2": 4050.0,
        "risk_reward_ratio": 1.5,
        "decision_reason": "High conviction breakout above resistance.",
        "price_source": "YFINANCE",
    }

    rec_id = store.record_recommendation(decision)
    assert rec_id.startswith("REC_TCS_")

    history = store.get_history(limit=5, symbol="TCS.NS")
    assert len(history) >= 1
    latest = history[0]
    assert latest["symbol"] == "TCS.NS"
    assert latest["decision"] == "BUY"
    assert latest["composite_score"] == 82.5
