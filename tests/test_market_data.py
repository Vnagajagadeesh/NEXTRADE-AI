"""NEXTRADE AI - Stock Universe & Market Data Unit Tests (zero network)."""

from app.core.universe.nifty50 import (
    get_nifty50_symbols,
    get_smallcap_watchlist,
    get_stock_by_symbol,
)
from app.core.market_data.mock_adapter import MockMarketDataProvider


MOCK = MockMarketDataProvider(seed=42)


# ── Universe Tests ────────────────────────────────────────────────────────────

def test_nifty50_has_exactly_50_stocks():
    assert len(get_nifty50_symbols()) == 50


def test_smallcap_watchlist_not_empty():
    assert len(get_smallcap_watchlist()) >= 5


def test_all_nifty50_have_required_fields():
    for s in get_nifty50_symbols():
        for field in ("ticker", "symbol", "name", "sector", "market_cap_category"):
            assert field in s, f"Missing {field} in {s}"


def test_symbol_lookup_by_ticker():
    item = get_stock_by_symbol("TCS")
    assert item is not None
    assert item["ticker"] == "TCS"


def test_symbol_lookup_by_ns_symbol():
    item = get_stock_by_symbol("RELIANCE.NS")
    assert item is not None


def test_symbol_lookup_unknown_returns_none():
    item = get_stock_by_symbol("NONEXISTENT999")
    assert item is None


# ── Mock Market Data Provider Tests ──────────────────────────────────────────

def test_mock_latest_price_positive():
    price = MOCK.get_latest_price("RELIANCE.NS")
    assert price > 0


def test_mock_latest_price_reasonable_reliance():
    price = MOCK.get_latest_price("RELIANCE.NS")
    # Baseline ~2840; allow ±10%
    assert 2500 < price < 3200, f"Unexpected RELIANCE price: {price}"


def test_mock_historical_data_shape():
    df = MOCK.get_historical_data("TCS.NS", period="1mo", interval="1d")
    assert not df.empty
    assert len(df) >= 20
    for col in ("Open", "High", "Low", "Close", "Volume"):
        assert col in df.columns


def test_mock_historical_data_ohlc_integrity():
    df = MOCK.get_historical_data("INFY.NS", period="1mo", interval="1d")
    assert (df["High"] >= df["Low"]).all()
    assert (df["Close"] > 0).all()
    assert (df["Volume"] > 0).all()


def test_mock_market_quote_structure():
    quote = MOCK.get_market_quote("HDFCBANK.NS")
    for key in ("symbol", "latest_price", "change", "change_percent",
                 "source", "is_simulated", "disclaimer"):
        assert key in quote, f"Missing key: {key}"
    assert quote["is_simulated"] is True
    assert "SIMULATED" in quote["disclaimer"].upper()


def test_mock_deterministic_given_same_seed():
    m1 = MockMarketDataProvider(seed=99)
    m2 = MockMarketDataProvider(seed=99)
    assert m1.get_latest_price("TCS.NS") == m2.get_latest_price("TCS.NS")
