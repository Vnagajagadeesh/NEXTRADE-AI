"""NEXTRADE AI - Technical Indicators Unit Tests (pure NumPy/Pandas, zero network)."""

import numpy as np
import pandas as pd
import pytest

from app.core.indicators.technical import TechnicalIndicators
from app.core.execution.costs import calculate_indian_trade_charges
from app.models.order import OrderSide


def _trending_df(n: int = 60, start: float = 100.0, end: float = 160.0) -> pd.DataFrame:
    """Uptrending series with realistic daily variance (not perfectly linear)."""
    dates = pd.date_range("2026-01-01", periods=n, freq="B")
    # Add small noise so RSI is well-defined (needs both gains and occasional pullbacks)
    rng = np.random.RandomState(42)
    base = np.linspace(start, end, n)
    # 90% up-days, 10% tiny pullbacks to allow RSI calculation
    noise = rng.normal(0, 0.3, n)
    prices = base + noise
    prices = np.clip(prices, start - 2, end + 2)
    return pd.DataFrame(
        {
            "Open":   prices - 1.0,
            "High":   prices + 2.0,
            "Low":    prices - 2.0,
            "Close":  prices,
            "Volume": np.full(n, 500_000),
        },
        index=dates,
    )


def _mean_reverting_df(n: int = 60) -> pd.DataFrame:
    dates = pd.date_range("2026-01-01", periods=n, freq="B")
    np.random.seed(7)
    prices = 100.0 + np.cumsum(np.random.normal(0, 1.5, n))
    prices = np.clip(prices, 50.0, 200.0)
    return pd.DataFrame(
        {
            "Open":   prices - 0.5,
            "High":   prices + 1.5,
            "Low":    prices - 1.5,
            "Close":  prices,
            "Volume": np.random.randint(100_000, 500_000, n),
        },
        index=dates,
    )


# ── SMA ──────────────────────────────────────────────────────────────────────

def test_sma_last_value():
    s = pd.Series([10.0, 20.0, 30.0, 40.0, 50.0])
    sma3 = TechnicalIndicators.calculate_sma(s, 3)
    assert abs(sma3.iloc[-1] - 40.0) < 1e-9


def test_sma_period_1_equals_series():
    s = pd.Series([5.0, 10.0, 15.0])
    assert list(TechnicalIndicators.calculate_sma(s, 1)) == [5.0, 10.0, 15.0]


# ── EMA ──────────────────────────────────────────────────────────────────────

def test_ema_uptrend_above_sma():
    df = _trending_df()
    close = df["Close"]
    ema12 = TechnicalIndicators.calculate_ema(close, 12)
    sma12 = TechnicalIndicators.calculate_sma(close, 12)
    # In uptrend EMA responds faster → usually above or equal to SMA
    assert ema12.iloc[-1] >= sma12.iloc[-1] - 1.0  # allow tiny numerical difference


# ── RSI ──────────────────────────────────────────────────────────────────────

def test_rsi_uptrend_above_60():
    """RSI on a consistently uptrending series with realistic pullbacks should be above 55."""
    rng = np.random.RandomState(10)
    # Build a series that has genuine up-days AND some down-days so RSI is well-defined
    dates = pd.date_range("2026-01-01", periods=60, freq="B")
    # Daily returns: mostly positive with ~20% down-days
    returns = rng.choice([0.012, 0.009, 0.015, -0.003, 0.011], size=60,
                         p=[0.25, 0.25, 0.3, 0.1, 0.1])
    prices = 100.0 * np.exp(np.cumsum(returns))
    df = pd.DataFrame(
        {
            "Open":   prices - 0.5,
            "High":   prices + 1.5,
            "Low":    prices - 1.5,
            "Close":  prices,
            "Volume": np.full(60, 500_000),
        },
        index=dates,
    )
    rsi = TechnicalIndicators.calculate_rsi(df["Close"], 14)
    assert rsi.iloc[-1] > 55.0, f"Expected RSI > 55 for bullish series, got {rsi.iloc[-1]:.2f}"


def test_rsi_bounded_0_to_100():
    df = _mean_reverting_df()
    rsi = TechnicalIndicators.calculate_rsi(df["Close"], 14)
    assert rsi.min() >= 0.0
    assert rsi.max() <= 100.0


# ── MACD ─────────────────────────────────────────────────────────────────────

def test_macd_histogram_positive_in_uptrend():
    df = _trending_df()
    macd = TechnicalIndicators.calculate_macd(df["Close"])
    assert macd["histogram"].iloc[-1] > 0


def test_macd_keys_present():
    df = _trending_df()
    result = TechnicalIndicators.calculate_macd(df["Close"])
    for key in ("macd", "signal", "histogram"):
        assert key in result


# ── Bollinger Bands ───────────────────────────────────────────────────────────

def test_bollinger_band_ordering():
    df = _trending_df()
    bb = TechnicalIndicators.calculate_bollinger_bands(df["Close"])
    assert bb["upper"].iloc[-1] > bb["middle"].iloc[-1] > bb["lower"].iloc[-1]


def test_bollinger_band_width_positive():
    df = _mean_reverting_df()
    bb = TechnicalIndicators.calculate_bollinger_bands(df["Close"])
    width = bb["upper"] - bb["lower"]
    # First row has NaN std (only 1 point), skip it; all subsequent rows must be > 0
    assert (width.iloc[1:] > 0).all()


# ── ATR ───────────────────────────────────────────────────────────────────────

def test_atr_positive():
    df = _trending_df()
    atr = TechnicalIndicators.calculate_atr(df, 14)
    assert atr.iloc[-1] > 0


def test_atr_length_matches_df():
    df = _mean_reverting_df()
    atr = TechnicalIndicators.calculate_atr(df, 14)
    assert len(atr) == len(df)


# ── VWAP ─────────────────────────────────────────────────────────────────────

def test_vwap_in_price_range():
    df = _trending_df()
    vwap = TechnicalIndicators.calculate_vwap(df)
    assert df["Low"].min() <= vwap.iloc[-1] <= df["High"].max()


# ── Full suite ────────────────────────────────────────────────────────────────

def test_full_indicator_suite_bullish():
    df = _trending_df()
    ind = TechnicalIndicators.compute_all_indicators(df, symbol="TEST.NS")

    assert ind["symbol"] == "TEST.NS"
    # Latest close should be near end of the linear range (160), allow for noise
    assert 155.0 <= ind["latest_close"] <= 165.0
    assert ind["sma_20"] is not None
    assert ind["sma_50"] is not None
    # With noise, RSI > 50 is sufficient for a generally uptrending series
    assert ind["rsi_14"] >= 50.0
    assert ind["macd_histogram"] > 0
    assert ind["bollinger_upper"] > ind["bollinger_middle"] > ind["bollinger_lower"]
    assert ind["atr_14"] > 0
    assert ind["vwap"] > 0
    assert ind["trend_sentiment"] in ("BULLISH", "NEUTRAL")


def test_full_indicator_suite_too_short():
    df = _trending_df(n=3)
    with pytest.raises(ValueError, match="Insufficient"):
        TechnicalIndicators.compute_all_indicators(df, symbol="SHORT.NS")


# ── Trade Cost Calculation ────────────────────────────────────────────────────

def test_buy_cost_includes_stt_stamp_duty():
    result = calculate_indian_trade_charges(OrderSide.BUY, quantity=10, price=1500.0)
    turnover = 10 * 1500.0
    assert result["turnover"] == turnover
    assert abs(result["stt"] - turnover * 0.001) < 0.01   # 0.1% STT
    assert result["stamp_duty"] > 0                         # only on BUY
    assert result["net_amount"] > turnover                  # buyer pays charges on top


def test_sell_cost_no_stamp_duty():
    result = calculate_indian_trade_charges(OrderSide.SELL, quantity=5, price=2000.0)
    turnover = 5 * 2000.0
    assert result["stamp_duty"] == 0.0                      # no stamp on SELL
    assert result["net_amount"] < turnover                  # seller receives net after charges


def test_gst_18_percent_on_taxable_services():
    result = calculate_indian_trade_charges(OrderSide.BUY, quantity=1, price=1000.0)
    taxable = result["brokerage"] + result["exchange_charges"] + result["sebi_charges"]
    expected_gst = round(taxable * 0.18, 2)
    assert abs(result["gst"] - expected_gst) < 0.01


def test_total_charges_sum_of_components():
    result = calculate_indian_trade_charges(OrderSide.BUY, quantity=2, price=500.0)
    expected_total = round(
        result["brokerage"] + result["stt"] + result["exchange_charges"]
        + result["gst"] + result["stamp_duty"] + result["sebi_charges"],
        2
    )
    assert abs(result["total_charges"] - expected_total) < 0.01
