"""NEXTRADE AI - Technical Indicators Engine.

Mathematical calculations for technical indicators using Pandas and NumPy:
- Simple Moving Averages (SMA 20, 50, 200)
- Exponential Moving Averages (EMA 12, 26)
- Relative Strength Index (RSI 14)
- Moving Average Convergence Divergence (MACD 12, 26, 9)
- Bollinger Bands (20, 2)
- Average True Range (ATR 14)
- Volume Weighted Average Price (VWAP)
- Multi-indicator Trend Synthesis
"""

from typing import Dict, Any, Optional
import numpy as np
import pandas as pd


class TechnicalIndicators:
    """Calculates quantitative technical indicators on OHLCV DataFrames."""

    @staticmethod
    def calculate_sma(series: pd.Series, period: int) -> pd.Series:
        """Simple Moving Average."""
        return series.rolling(window=period, min_periods=1).mean()

    @staticmethod
    def calculate_ema(series: pd.Series, period: int) -> pd.Series:
        """Exponential Moving Average."""
        return series.ewm(span=period, adjust=False).mean()

    @staticmethod
    def calculate_rsi(series: pd.Series, period: int = 14) -> pd.Series:
        """Relative Strength Index (RSI)."""
        delta = series.diff()
        gain = delta.clip(lower=0)
        loss = -delta.clip(upper=0)

        # Exponential moving average of gains and losses
        avg_gain = gain.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
        avg_loss = loss.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()

        rs = avg_gain / avg_loss.replace(0, np.nan)
        rsi = 100 - (100 / (1 + rs))
        return rsi.fillna(50.0)

    @classmethod
    def calculate_macd(
        cls,
        series: pd.Series,
        fast_period: int = 12,
        slow_period: int = 26,
        signal_period: int = 9,
    ) -> Dict[str, pd.Series]:
        """Moving Average Convergence Divergence (MACD)."""
        ema_fast = cls.calculate_ema(series, fast_period)
        ema_slow = cls.calculate_ema(series, slow_period)
        macd_line = ema_fast - ema_slow
        signal_line = macd_line.ewm(span=signal_period, adjust=False).mean()
        histogram = macd_line - signal_line

        return {
            "macd": macd_line,
            "signal": signal_line,
            "histogram": histogram,
        }

    @classmethod
    def calculate_bollinger_bands(
        cls,
        series: pd.Series,
        period: int = 20,
        num_std: float = 2.0,
    ) -> Dict[str, pd.Series]:
        """Bollinger Bands."""
        middle = cls.calculate_sma(series, period)
        std = series.rolling(window=period, min_periods=1).std()
        upper = middle + (std * num_std)
        lower = middle - (std * num_std)
        return {
            "upper": upper,
            "middle": middle,
            "lower": lower,
        }

    @staticmethod
    def calculate_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
        """Average True Range (ATR)."""
        high = df["High"]
        low = df["Low"]
        close = df["Close"]
        prev_close = close.shift(1)

        tr1 = high - low
        tr2 = (high - prev_close).abs()
        tr3 = (low - prev_close).abs()

        true_range = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        atr = true_range.rolling(window=period, min_periods=1).mean()
        return atr

    @staticmethod
    def calculate_vwap(df: pd.DataFrame) -> pd.Series:
        """Volume Weighted Average Price (VWAP)."""
        typical_price = (df["High"] + df["Low"] + df["Close"]) / 3.0
        cum_vol_price = (typical_price * df["Volume"]).cumsum()
        cum_volume = df["Volume"].cumsum()
        vwap = cum_vol_price / cum_volume.replace(0, np.nan)
        return vwap.fillna(typical_price)

    @classmethod
    def calculate_volume_analysis(cls, df: pd.DataFrame, period: int = 20) -> Dict[str, Any]:
        """Perform quantitative volume analysis including 20-day Volume SMA, Volume Ratio, and OBV."""
        vol = df["Volume"]
        close = df["Close"]

        vol_sma20 = vol.rolling(window=period, min_periods=1).mean()
        latest_vol = float(vol.iloc[-1])
        latest_vol_sma = float(vol_sma20.iloc[-1])
        vol_ratio = round(latest_vol / latest_vol_sma, 2) if latest_vol_sma > 0 else 1.0

        # On-Balance Volume (OBV)
        direction = np.sign(close.diff()).fillna(0)
        obv = (direction * vol).cumsum()

        return {
            "latest_volume": int(latest_vol),
            "volume_sma_20": round(latest_vol_sma, 2),
            "volume_ratio": vol_ratio,
            "is_volume_surge": bool(vol_ratio >= 1.5),
            "obv": float(obv.iloc[-1]),
        }

    @classmethod
    def calculate_support_resistance(cls, df: pd.DataFrame, period: int = 20) -> Dict[str, float]:
        """Compute classic pivot levels and swing highs/lows without look-ahead bias."""
        # Use previous completed bar for standard pivot point calculation
        ref_bar = df.iloc[-2] if len(df) >= 2 else df.iloc[-1]
        h = float(ref_bar["High"])
        l = float(ref_bar["Low"])
        c = float(ref_bar["Close"])

        pivot = (h + l + c) / 3.0
        r1 = (2 * pivot) - l
        s1 = (2 * pivot) - h
        r2 = pivot + (h - l)
        s2 = pivot - (h - l)

        # 20-period swing high / low
        window = df.iloc[-min(period, len(df)):]
        swing_high = float(window["High"].max())
        swing_low = float(window["Low"].min())

        return {
            "pivot": round(pivot, 2),
            "resistance_1": round(r1, 2),
            "support_1": round(s1, 2),
            "resistance_2": round(r2, 2),
            "support_2": round(s2, 2),
            "swing_high_20d": round(swing_high, 2),
            "swing_low_20d": round(swing_low, 2),
        }

    @classmethod
    def compute_all_indicators(cls, df: pd.DataFrame, symbol: str = "") -> Dict[str, Any]:
        """Compute full suite of indicators on an OHLCV DataFrame."""
        if df.empty or len(df) < 5:
            raise ValueError(f"Insufficient historical data ({len(df)} candles) to compute indicators.")

        close = df["Close"]
        sma_20 = cls.calculate_sma(close, 20)
        sma_50 = cls.calculate_sma(close, 50)
        sma_200 = cls.calculate_sma(close, 200)

        ema_12 = cls.calculate_ema(close, 12)
        ema_20 = cls.calculate_ema(close, 20)
        ema_26 = cls.calculate_ema(close, 26)
        ema_50 = cls.calculate_ema(close, 50)
        ema_200 = cls.calculate_ema(close, 200)

        rsi = cls.calculate_rsi(close, 14)
        macd = cls.calculate_macd(close)
        bb = cls.calculate_bollinger_bands(close)
        atr = cls.calculate_atr(df)
        vwap = cls.calculate_vwap(df)
        vol_analysis = cls.calculate_volume_analysis(df)
        sup_res = cls.calculate_support_resistance(df)

        latest_idx = df.index[-1]
        latest_close = float(close.iloc[-1])

        # Multi-factor Trend Sentiment
        bullish_votes = 0
        bearish_votes = 0

        # SMA & EMA check
        if latest_close > float(sma_20.iloc[-1]):
            bullish_votes += 1
        else:
            bearish_votes += 1

        if len(df) >= 50 and latest_close > float(sma_50.iloc[-1]):
            bullish_votes += 1
        elif len(df) >= 50:
            bearish_votes += 1

        if float(ema_20.iloc[-1]) > float(ema_50.iloc[-1]):
            bullish_votes += 1
        else:
            bearish_votes += 1

        # RSI check
        latest_rsi = float(rsi.iloc[-1])
        if 40 <= latest_rsi <= 65:
            if latest_rsi > 50:
                bullish_votes += 1
            else:
                bearish_votes += 1
        elif latest_rsi > 65:
            bullish_votes += 1
        elif latest_rsi < 35:
            bearish_votes += 1

        # MACD histogram check
        latest_hist = float(macd["histogram"].iloc[-1])
        if latest_hist > 0:
            bullish_votes += 1
        else:
            bearish_votes += 1

        if bullish_votes >= 4:
            sentiment = "BULLISH"
        elif bearish_votes >= 4:
            sentiment = "BEARISH"
        else:
            sentiment = "NEUTRAL"

        return {
            "symbol": symbol,
            "timestamp": str(latest_idx),
            "latest_close": round(latest_close, 2),
            "sma_20": round(float(sma_20.iloc[-1]), 2),
            "sma_50": round(float(sma_50.iloc[-1]), 2) if len(df) >= 50 else None,
            "sma_200": round(float(sma_200.iloc[-1]), 2) if len(df) >= 200 else None,
            "ema_12": round(float(ema_12.iloc[-1]), 2),
            "ema_20": round(float(ema_20.iloc[-1]), 2),
            "ema_26": round(float(ema_26.iloc[-1]), 2),
            "ema_50": round(float(ema_50.iloc[-1]), 2) if len(df) >= 50 else None,
            "ema_200": round(float(ema_200.iloc[-1]), 2) if len(df) >= 200 else None,
            "rsi_14": round(latest_rsi, 2),
            "macd": round(float(macd["macd"].iloc[-1]), 2),
            "macd_signal": round(float(macd["signal"].iloc[-1]), 2),
            "macd_histogram": round(latest_hist, 2),
            "bollinger_upper": round(float(bb["upper"].iloc[-1]), 2),
            "bollinger_middle": round(float(bb["middle"].iloc[-1]), 2),
            "bollinger_lower": round(float(bb["lower"].iloc[-1]), 2),
            "atr_14": round(float(atr.iloc[-1]), 2),
            "vwap": round(float(vwap.iloc[-1]), 2),
            "volume_analysis": vol_analysis,
            "support_resistance": sup_res,
            "trend_sentiment": sentiment,
        }
