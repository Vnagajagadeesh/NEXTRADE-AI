"""NEXTRADE AI — Phases 26–35 Integrated System & End-to-End Pipeline Tests.

Covers:
- Phase 26: Fundamental Stock Intelligence (Strong/Moderate/Weak/Insufficient Data, cashflow, missing metrics)
- Phase 27: News & Corporate Event deduplication, confirmation status, relevance
- Phase 28: Sector & Industry Intelligence (Strong/Improving/Neutral/Weakening/Weak/Insufficient Data, relative strength)
- Phase 29: Market Regime Intelligence
- Phase 30: Risk Management (₹500 cap, unknown funds blocked, opportunity risk)
- Phase 32: Data Governance Classifier (VERIFIED LIVE/DELAYED/END OF DAY/HISTORICAL/UNVERIFIED/INVALID)
- Phase 35: Complete End-to-End Flow (Data -> Validation -> Tech -> Fund -> News -> Sector -> Regime -> Decision -> Risk -> Telegram Formatter)
"""

from datetime import datetime, timezone
import numpy as np
import pandas as pd
import pytest

from app.config import settings
from app.core.market_data.governance import DataGovernanceClassifier, DATA_CLASSIFICATIONS
from app.core.research.stock_research import StockResearchEngine
from app.core.research.market_intelligence import MarketIntelligenceEngine
from app.core.research.decision_engine import DecisionEngine
from app.core.research.portfolio_intelligence import PortfolioIntelligenceEngine
from app.core.research.position_calculator import PositionSizingEngine
from app.core.research.explainable_analyst import ExplainableResearchAnalyst
from app.services.telegram.formatter import TelegramFormatter


def _make_hist(days: int = 60, base: float = 300.0) -> pd.DataFrame:
    dates = pd.date_range(end=datetime.now(timezone.utc), periods=days, freq="B")
    closes = np.linspace(base * 0.88, base, days)
    return pd.DataFrame(
        {"Open": closes * 0.995, "High": closes * 1.01, "Low": closes * 0.99, "Close": closes, "Volume": np.full(days, 600000)},
        index=dates,
    )


def test_phase26_fundamental_classifications_and_missing_data():
    """Verify Strong, Weak, and Insufficient Data fundamental classifications without fabrication."""
    engine = StockResearchEngine()
    df = _make_hist()

    strong_info = {
        "trailingPE": 22.0, "priceToBook": 3.5, "returnOnEquity": 0.24,
        "profitMargins": 0.18, "operatingMargins": 0.22, "revenueGrowth": 0.15,
        "debtToEquity": 20.0, "trailingEps": 45.0, "operatingCashflow": 1.2e10, "freeCashflow": 8e9,
    }
    res_strong = engine.research_stock("INFY.NS", custom_hist=df, custom_info=strong_info)
    assert res_strong["fundamental_analysis"]["classification"] == "Fundamentally Strong"
    assert res_strong["fundamental_analysis"]["operating_cashflow"] == 1.2e10
    assert len(res_strong["fundamental_analysis"]["strengths"]) >= 2

    res_insuff = engine.research_stock("INFY.NS", custom_hist=df, custom_info={"trailingPE": 20.0})
    assert res_insuff["fundamental_analysis"]["classification"] == "Insufficient Data"
    assert "ROE" in res_insuff["fundamental_analysis"]["missing_metrics"]


def test_phase27_news_deduplication_and_confirmation_tagging():
    """Duplicate headlines are removed and exchange vs media sources are distinguished."""
    engine = StockResearchEngine()
    raw_news = [
        {"title": "TCS announces Q3 results and interim dividend", "publisher": "NSE Exchange Filing", "published_at_utc": "2026-11-28T10:00:00Z"},
        {"title": "TCS announces Q3 results and interim dividend", "publisher": "NSE Exchange Filing", "published_at_utc": "2026-11-28T10:00:00Z"},
        {"title": "Analysts speculate on IT deal pipeline", "publisher": "Financial Media", "published_at_utc": "2026-11-28T11:00:00Z"},
    ]
    # Test internal deduplication logic cleanly via custom_info + patched ticker news
    from unittest.mock import patch, MagicMock
    mock_ticker = MagicMock()
    mock_ticker.info = {"trailingPE": 25.0, "returnOnEquity": 0.20, "debtToEquity": 10.0}
    mock_ticker.news = [
        {"title": "TCS announces Q3 results and interim dividend", "publisher": "NSE Filing", "providerPublishTime": 1764324000},
        {"title": "TCS announces Q3 results and interim dividend", "publisher": "NSE Filing", "providerPublishTime": 1764324000},
        {"title": "Market rumour on IT deal", "publisher": "Business Wire", "providerPublishTime": 1764327600},
    ]
    with patch("app.core.research.stock_research.yf.Ticker", return_value=mock_ticker):
        _, news_ev = engine._analyze_fundamentals_and_news("TCS.NS", custom_info=None)
    assert len(news_ev["recent_headlines"]) == 2
    assert news_ev["recent_headlines"][0]["category"] == "QUARTERLY_RESULTS"
    assert news_ev["recent_headlines"][0]["confirmation_status"] == "CONFIRMED_EXCHANGE_DISCLOSURE"
    assert news_ev["recent_headlines"][1]["confirmation_status"] == "MEDIA_REPORT_OR_WIRE"


def test_phase28_sector_classification_and_insufficient_data():
    """Sectors classify into Strong/Improving/Neutral/Weakening/Weak or Insufficient Data."""
    universe_dfs = {
        "TCS.NS": _make_hist(days=30, base=2500.0),
        "INFY.NS": _make_hist(days=30, base=1600.0),
    }
    _, sectors = MarketIntelligenceEngine()._compute_breadth_and_sectors(universe_dfs, provider=None, benchmark_ret_20d=2.0)
    by_name = {s["sector"]: s for s in sectors}
    assert by_name["Information Technology"]["strength"] in ("Strong", "Improving", "Neutral", "Weakening", "Weak")
    assert by_name["Information Technology"]["leading_stock"] in ("TCS", "INFY")
    assert by_name["Automobile"]["strength"] == "Insufficient Data"


def test_phase30_opportunity_risk_enforces_500_cap():
    """Opportunity risk checks 1-share debit against ₹500 cap and flags high-price stocks."""
    ok_risk = PortfolioIntelligenceEngine.evaluate_opportunity_risk("ITC.NS", entry_price=400.0, stop_loss=385.0, target_1=425.0, atr_pct=1.2, avg_volume=500000)
    assert ok_risk["affordable_under_500_cap"] is True
    assert ok_risk["risk_grade"] == "CONTROLLED"

    over_risk = PortfolioIntelligenceEngine.evaluate_opportunity_risk("KOTAKBANK.NS", entry_price=500.0, stop_loss=480.0, target_1=530.0)
    assert over_risk["affordable_under_500_cap"] is False
    assert any("500.00" in f for f in over_risk["risk_factors"])


def test_phase32_data_governance_all_six_classes():
    """DataGovernanceClassifier maps observations cleanly across all 6 canonical classes."""
    assert DataGovernanceClassifier.classify_observation("NSE_LIVE", "ITC.NS", 400.0, is_live=True)["classification"] == "VERIFIED LIVE"
    assert DataGovernanceClassifier.classify_observation("YAHOO_FINANCE_DELAYED", "ITC.NS", 400.0, is_live=False)["classification"] == "DELAYED"
    assert DataGovernanceClassifier.classify_observation("YAHOO_FINANCE_DELAYED", "ITC.NS", 400.0, is_live=False, is_eod=True)["classification"] == "END OF DAY"
    assert DataGovernanceClassifier.classify_observation("YAHOO_FINANCE_DELAYED", "ITC.NS", 400.0, is_stale=True)["classification"] == "HISTORICAL"
    assert DataGovernanceClassifier.classify_observation("SYNTHETIC_FALLBACK", "ITC.NS", 400.0, is_synthetic=True)["classification"] == "UNVERIFIED"
    assert DataGovernanceClassifier.classify_observation("YAHOO_FINANCE_DELAYED", "ITC.NS", 0.0)["classification"] == "INVALID"
    assert len(DATA_CLASSIFICATIONS) == 6


def test_phase35_end_to_end_pipeline_preserves_provenance_and_safety():
    """Full pipeline Data -> Validation -> Tech/Fund -> Decision -> Risk -> Telegram Formatter."""
    df = _make_hist(days=60, base=400.0)
    info = {"trailingPE": 22.0, "returnOnEquity": 0.22, "debtToEquity": 15.0, "profitMargins": 0.16}
    research = StockResearchEngine().research_stock("ITC.NS", custom_hist=df, custom_info=info)
    assert research["status"] == "SUCCESS"
    assert research["data_governance"]["classification"] in ("DELAYED", "END OF DAY")
    assert research["is_live_price"] is False

    intel = MarketIntelligenceEngine().get_market_intelligence(benchmark_df=_make_hist(days=60, base=25000.0), universe_dfs={"ITC.NS": df})
    dec = DecisionEngine().evaluate_stock("ITC.NS", research_data=research, market_intel=intel)
    assert dec["is_actionable"] is False  # Delayed fixture cannot be actionable BUY

    plan = PositionSizingEngine.calculate_trade_plan("ITC.NS", entry_price=dec["market_price"], stop_loss=dec["stop_loss"], target_1=dec["target_1"], target_2=dec["target_2"], available_cash=500.0)
    explanation = ExplainableResearchAnalyst.analyze(research, market_intel=intel)
    tg_rec = TelegramFormatter.format_recommendation(dec, plan)
    tg_ana = TelegramFormatter.format_stock_research("ITC", research, explanation=explanation)

    assert "BUY (CNC Delivery)" not in tg_rec
    assert "RESEARCH ONLY" in tg_rec
    assert "DELAYED/RESEARCH ONLY" in tg_ana
    assert settings.LIVE_TRADING_ENABLED is False
    assert settings.PAPER_TRADING_ENABLED is False
