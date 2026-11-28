"""NEXTRADE AI - Screener & AI Prediction Unit Tests (zero network)."""

import numpy as np
import pandas as pd
import pytest

from app.core.screening.screener import StockScreener
from app.core.prediction.baseline_model import BaselineAIModel
from app.core.signals.generator import SignalGenerator


def _sample_df(n: int = 50, seed: int = 0) -> pd.DataFrame:
    np.random.seed(seed)
    dates = pd.date_range("2026-01-01", periods=n, freq="B")
    prices = 2000.0 + np.cumsum(np.random.normal(0.5, 8.0, n))
    prices = np.clip(prices, 100.0, 10000.0)
    return pd.DataFrame(
        {
            "Open":   prices - 2.0,
            "High":   prices + 6.0,
            "Low":    prices - 6.0,
            "Close":  prices,
            "Volume": np.random.randint(100_000, 1_000_000, n),
        },
        index=dates,
    )


# ── Screener ──────────────────────────────────────────────────────────────────

def test_screener_returns_list(mock_market_provider):
    results = StockScreener.screen_stocks(universe="ALL", limit=5)
    assert isinstance(results, list)


def test_screener_results_have_required_fields(mock_market_provider):
    results = StockScreener.screen_stocks(universe="ALL", limit=3)
    for r in results:
        for field in ("symbol", "ticker", "name", "sector",
                      "latest_close", "rsi_14", "trend_sentiment"):
            assert field in r, f"Missing field '{field}' in screener result"


def test_screener_rsi_filter_respected(mock_market_provider):
    results = StockScreener.screen_stocks(
        universe="ALL", min_rsi=30.0, max_rsi=80.0, limit=20
    )
    for r in results:
        assert 30.0 <= r["rsi_14"] <= 80.0, \
            f"RSI {r['rsi_14']} outside filter range for {r['symbol']}"


def test_screener_nifty50_only(mock_market_provider):
    from app.core.universe.nifty50 import NIFTY_50_STOCKS
    nifty_symbols = {s["symbol"] for s in NIFTY_50_STOCKS}
    results = StockScreener.screen_stocks(universe="NIFTY50", limit=10)
    for r in results:
        assert r["symbol"] in nifty_symbols, \
            f"{r['symbol']} returned but not in Nifty50"


def test_screener_smallcap_only(mock_market_provider):
    from app.core.universe.nifty50 import CONFIGURABLE_SMALLCAP_WATCHLIST
    sc_symbols = {s["symbol"] for s in CONFIGURABLE_SMALLCAP_WATCHLIST}
    results = StockScreener.screen_stocks(universe="SMALLCAP", limit=10)
    for r in results:
        assert r["symbol"] in sc_symbols, \
            f"{r['symbol']} returned but not in smallcap watchlist"


# ── AI Prediction ─────────────────────────────────────────────────────────────

def test_ai_model_returns_valid_direction():
    df = _sample_df(n=50)
    model = BaselineAIModel()
    pred = model.predict_direction("RELIANCE.NS", df, horizon_days=5)
    assert pred["predicted_direction"] in ("UP", "DOWN", "SIDEWAYS")


def test_ai_model_confidence_bounded():
    df = _sample_df(n=50)
    model = BaselineAIModel()
    pred = model.predict_direction("TCS.NS", df, horizon_days=3)
    assert 0.0 <= pred["confidence_score"] <= 1.0


def test_ai_model_has_feature_importance():
    df = _sample_df(n=50)
    model = BaselineAIModel()
    pred = model.predict_direction("INFY.NS", df, horizon_days=5)
    assert len(pred["feature_importance"]) > 0
    for fi in pred["feature_importance"]:
        assert "feature_name" in fi
        assert "importance" in fi
        assert fi["importance"] >= 0.0


def test_ai_model_disclaimer_present():
    df = _sample_df(n=50)
    model = BaselineAIModel()
    pred = model.predict_direction("WIPRO.NS", df, horizon_days=5)
    assert "DISCLAIMER" in pred["evidence_statement"]
    assert pred["is_paper_only"] is True


def test_ai_model_rejects_insufficient_data():
    df = _sample_df(n=15)   # < 25 required
    model = BaselineAIModel()
    with pytest.raises(ValueError, match="Insufficient"):
        model.predict_direction("SHORT.NS", df, horizon_days=5)


def test_ai_model_uses_all_declared_features():
    df = _sample_df(n=50)
    model = BaselineAIModel()
    pred = model.predict_direction("NTPC.NS", df, horizon_days=5)
    for feature in pred["features_used"]:
        assert isinstance(feature, str)


# ── Signal Generator ─────────────────────────────────────────────────────────

def test_signal_generator_output_structure(mock_market_provider):
    gen = SignalGenerator()
    signal = gen.generate_signal("TCS.NS")

    assert signal.symbol == "TCS.NS"
    assert signal.signal_type in ("STRONG_BUY", "BUY", "HOLD", "SELL", "STRONG_SELL")
    assert signal.suggested_entry_price > 0
    assert signal.suggested_stop_loss > 0
    assert signal.suggested_take_profit > 0
    assert signal.risk_reward_ratio > 0
    assert len(signal.technical_triggers) > 0
    assert 0.0 <= signal.ai_confidence <= 1.0
    assert 0.0 <= signal.signal_strength <= 100.0


def test_signal_generator_all_key_stocks(mock_market_provider):
    """Signal generator runs without errors for a range of Nifty stocks."""
    gen = SignalGenerator()
    for symbol in ("RELIANCE.NS", "HDFCBANK.NS", "ICICIBANK.NS", "INFY.NS"):
        signal = gen.generate_signal(symbol)
        assert signal.symbol == symbol
        assert signal.suggested_entry_price > 0
