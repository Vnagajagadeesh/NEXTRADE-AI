"""NEXTRADE AI — Phase 25: Explainable Research Analyst Tests.

Covers:
1. Valid bullish/bearish stock analysis
2. Invalid / missing / stale data -> INSUFFICIENT DATA
3. Contradictory indicators -> NEUTRAL (never forced BUY/SELL)
4. Missing indicators explicitly reported in missing_inputs
5. AI provider failure -> graceful deterministic fallback
6. AI hallucination safeguard (rejects BUY execution or 100% confidence claims)
7. Telegram /analyse formatting with all 8 explainable sections
8. Safety locks preserved
"""

from unittest.mock import patch
import pytest

from app.config import settings
from app.core.research.explainable_analyst import ExplainableResearchAnalyst, VALID_CLASSIFICATIONS
from app.services.telegram.formatter import TelegramFormatter
from app.services.telegram.command_handler import TelegramCommandHandler
from app.services.telegram.authorization import TelegramAuthorizationManager


def _base_research(symbol="TCS.NS", cmp_val=2572.5):
    return {
        "symbol": symbol,
        "company_name": "Tata Consultancy Services Ltd",
        "sector": "Information Technology",
        "status": "SUCCESS",
        "current_price": cmp_val,
        "market_price": cmp_val,
        "is_live_price": False,
        "is_stale": False,
        "price_source": "YAHOO_FINANCE_DELAYED",
        "composite_score": 82.0,
        "retrieved_at_utc": "2026-11-28T16:55:00Z",
        "technical_analysis": {
            "technical_score": 85.0,
            "trend": "UPTREND",
            "ema_20": 2450.0,
            "ema_50": 2380.0,
            "rsi_14": 60.5,
            "macd_histogram": 12.4,
            "atr_percent": 1.4,
            "relative_volume": 1.6,
            "daily_change_pct": 1.2,
            "support_1": 2490.0,
            "resistance_1": 2650.0,
        },
        "fundamental_analysis": {
            "fundamental_score": 78.0,
            "pe_ratio": 25.4,
            "roe_percent": 42.1,
        },
    }


def test_valid_bullish_and_delayed_labeling():
    """Valid bullish research produces BULLISH classification with delayed-data risk disclosure."""
    exp = ExplainableResearchAnalyst.analyze(_base_research(), market_intel={"regime": "BULLISH"})
    assert exp["classification"] == "BULLISH"
    assert exp["classification"] in VALID_CLASSIFICATIONS
    assert exp["is_data_reliable"] is True
    assert len(exp["bullish_evidence"]) >= 3
    assert any("DELAYED/RESEARCH ONLY" in r for r in exp["main_risks"])
    assert len(exp["invalidation_conditions"]) >= 1
    assert exp["analysis_mode"] == "DETERMINISTIC_QUANTITATIVE"


def test_invalid_stale_and_missing_data_returns_insufficient_data():
    """Missing, zero, or stale data must classify as INSUFFICIENT DATA."""
    exp_missing = ExplainableResearchAnalyst.analyze({"symbol": "INVALID.NS", "status": "INSUFFICIENT_DATA"})
    assert exp_missing["classification"] == "INSUFFICIENT DATA"
    assert exp_missing["is_data_reliable"] is False

    stale = _base_research()
    stale["is_stale"] = True
    exp_stale = ExplainableResearchAnalyst.analyze(stale)
    assert exp_stale["classification"] == "INSUFFICIENT DATA"


def test_contradictory_and_missing_indicators_return_neutral():
    """Contradictory technicals (price > 50EMA but overbought RSI + negative MACD) -> NEUTRAL."""
    res = _base_research()
    res["technical_analysis"].update({
        "ema_20": 2600.0,   # price 2572.5 < ema_20, > ema_50 -> +1 bullish
        "rsi_14": 74.0,     # overbought -> bearish
        "macd_histogram": -5.0,  # negative -> bearish
        "relative_volume": 1.0,
    })
    res["fundamental_analysis"] = {}  # missing fundamentals
    exp = ExplainableResearchAnalyst.analyze(res)
    assert exp["classification"] == "NEUTRAL"
    assert "Fundamental ratios (P/E, ROE)" in exp["missing_inputs"]


def test_ai_provider_failure_and_hallucination_safeguards():
    """AI narrator crash or unsafe BUY/100%-confidence text falls back cleanly to deterministic Python."""
    res = _base_research()

    def failing_ai(_facts):
        raise ConnectionError("AI endpoint offline")

    exp_fail = ExplainableResearchAnalyst.analyze(res, ai_narrator=failing_ai)
    assert exp_fail["ai_fallback_used"] is True
    assert exp_fail["analysis_mode"] == "DETERMINISTIC_PYTHON_FALLBACK"
    assert exp_fail["classification"] == "BULLISH"

    def hallucinating_ai(_facts):
        return "EXECUTE BUY NOW! 100% CONFIDENCE GUARANTEED PROFIT!"

    exp_halluc = ExplainableResearchAnalyst.analyze(res, ai_narrator=hallucinating_ai)
    assert exp_halluc["ai_fallback_used"] is True
    assert exp_halluc["analysis_mode"] == "DETERMINISTIC_PYTHON_FALLBACK"
    assert "EXECUTE BUY" not in exp_halluc["narrative_summary"]


@pytest.mark.anyio
async def test_telegram_analyse_command_with_explainable_sections():
    """Telegram /analyse TCS renders overview, evidence, risks, conclusion, and timestamp."""
    auth = TelegramAuthorizationManager(authorized_chat_ids=["10001"])
    handler = TelegramCommandHandler(auth_manager=auth)

    with patch("app.services.telegram.command_handler.stock_research_engine.research_stock", return_value=_base_research()):
        reply = await handler.handle_update({"message": {"chat": {"id": 10001}, "from": {"id": 10001}, "text": "/analyse TCS"}})

    txt = reply["text"]
    assert "STOCK RESEARCH: TCS" in txt
    assert "Bullish Evidence" in txt
    assert "Bearish Evidence" in txt
    assert "Risk & Invalidation" in txt
    assert "Research Conclusion:</b> <b>BULLISH</b>" in txt
    assert "Research Only — Not a BUY/SELL order" in txt
    assert "DELAYED/RESEARCH ONLY" in txt
    assert settings.LIVE_TRADING_ENABLED is False
    assert settings.PAPER_TRADING_ENABLED is False
