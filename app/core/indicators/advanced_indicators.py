"""NEXTRADE AI - Advanced Quantitative Technical Indicators.

Calculates mathematically rigorous, causal technical features on OHLCV series:
- Average Directional Index (ADX) & Directional Movement (+DI / -DI)
- Supertrend with ATR volatility bands
- Donchian Channel High/Low breakouts
- Keltner Channels & Volatility Squeeze detection (Bollinger Band inside Keltner)
- Volume-Weighted Average Price (VWAP) & Z-score deviation bands
- Relative Strength against benchmark (e.g. NIFTY 50)
- Multi-timeframe EMA alignment (EMA 9, 21, 50, 200)
- Price Dislocation Z-Score
"""

from typing import Dict, Any, Optional
import numpy as np
import pandas as pd


class AdvancedIndicators:
    """Quantitative indicators for advanced algorithmic trading strategies."""

    @staticmethod
    def calculate_adx(df: pd.DataFrame, period: int = 14) -> Dict[str, pd.Series]:
        """Average Directional Index (ADX) and Directional Movement Indicators (+DI, -DI)."""
        high = df["High"]
        low = df["Low"]
        close = df["Close"]

        prev_high = high.shift(1)
        prev_low = low.shift(1)
        prev_close = close.shift(1)

        # Directional Movement
        up_move = high - prev_high
        down_move = prev_low - low

        plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
        minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)

        # True Range
        tr1 = high - low
        tr2 = (high - prev_close).abs()
        tr3 = (low - prev_close).abs()
        true_range = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)

        # Smoothed series using Wilder's EMA (alpha = 1/period)
        atr_smooth = true_range.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
        plus_dm_smooth = pd.Series(plus_dm, index=df.index).ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
        minus_dm_smooth = pd.Series(minus_dm, index=df.index).ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()

        safe_atr = atr_smooth.replace(0, np.nan)
        plus_di = 100.0 * (plus_dm_smooth / safe_atr)
        minus_di = 100.0 * (minus_dm_smooth / safe_atr)

        di_sum = (plus_di + minus_di).replace(0, np.nan)
        dx = 100.0 * ((plus_di - minus_di).abs() / di_sum)
        adx = dx.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()

        return {
            "adx": adx.fillna(0.0),
            "plus_di": plus_di.fillna(0.0),
            "minus_di": minus_di.fillna(0.0),
        }

    @staticmethod
    def calculate_supertrend(
        df: pd.DataFrame,
        period: int = 10,
        multiplier: float = 3.0,
    ) -> Dict[str, pd.Series]:
        """Supertrend indicator with directional trend flip detection."""
        high = df["High"]
        low = df["Low"]
        close = df["Close"]
        prev_close = close.shift(1)

        tr1 = high - low
        tr2 = (high - prev_close).abs()
        tr3 = (low - prev_close).abs()
        tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        atr = tr.rolling(window=period, min_periods=1).mean()

        hl2 = (high + low) / 2.0
        basic_upper = hl2 + (multiplier * atr)
        basic_lower = hl2 - (multiplier * atr)

        n = len(df)
        final_upper = pd.Series(float(basic_upper.iloc[0]), index=df.index)
        final_lower = pd.Series(float(basic_lower.iloc[0]), index=df.index)
        supertrend = pd.Series(float(basic_lower.iloc[0]), index=df.index)
        direction = pd.Series(1, index=df.index)  # 1 = Bullish, -1 = Bearish

        for i in range(1, n):
            # Final Upper Band
            if basic_upper.iloc[i] < final_upper.iloc[i - 1] or close.iloc[i - 1] > final_upper.iloc[i - 1]:
                final_upper.iloc[i] = basic_upper.iloc[i]
            else:
                final_upper.iloc[i] = final_upper.iloc[i - 1]

            # Final Lower Band
            if basic_lower.iloc[i] > final_lower.iloc[i - 1] or close.iloc[i - 1] < final_lower.iloc[i - 1]:
                final_lower.iloc[i] = basic_lower.iloc[i]
            else:
                final_lower.iloc[i] = final_lower.iloc[i - 1]

            # Supertrend value & direction
            prev_dir = direction.iloc[i - 1]
            if prev_dir == 1:
                if close.iloc[i] < final_lower.iloc[i]:
                    direction.iloc[i] = -1
                    supertrend.iloc[i] = final_upper.iloc[i]
                else:
                    direction.iloc[i] = 1
                    supertrend.iloc[i] = final_lower.iloc[i]
            else:
                if close.iloc[i] > final_upper.iloc[i]:
                    direction.iloc[i] = 1
                    supertrend.iloc[i] = final_lower.iloc[i]
                else:
                    direction.iloc[i] = -1
                    supertrend.iloc[i] = final_upper.iloc[i]

        return {
            "supertrend": supertrend,
            "direction": direction,
            "upper_band": final_upper,
            "lower_band": final_lower,
        }

    @staticmethod
    def calculate_donchian_channels(df: pd.DataFrame, period: int = 20) -> Dict[str, pd.Series]:
        """Donchian Channels (20-day breakout bands)."""
        high = df["High"]
        low = df["Low"]

        upper = high.rolling(window=period, min_periods=1).max()
        lower = low.rolling(window=period, min_periods=1).min()
        middle = (upper + lower) / 2.0

        return {
            "upper": upper,
            "middle": middle,
            "lower": lower,
        }

    @staticmethod
    def calculate_keltner_channels(
        df: pd.DataFrame,
        ema_period: int = 20,
        atr_period: int = 10,
        multiplier: float = 1.5,
    ) -> Dict[str, pd.Series]:
        """Keltner Channels using EMA of close and ATR."""
        close = df["Close"]
        high = df["High"]
        low = df["Low"]
        prev_close = close.shift(1)

        tr = pd.concat([high - low, (high - prev_close).abs(), (low - prev_close).abs()], axis=1).max(axis=1)
        atr = tr.rolling(window=atr_period, min_periods=1).mean()
        middle = close.ewm(span=ema_period, adjust=False).mean()

        upper = middle + (multiplier * atr)
        lower = middle - (multiplier * atr)

        return {
            "upper": upper,
            "middle": middle,
            "lower": lower,
        }

    @classmethod
    def calculate_squeeze(cls, df: pd.DataFrame) -> pd.Series:
        """John Carter Squeeze: True when Bollinger Bands contract INSIDE Keltner Channels."""
        close = df["Close"]
        sma20 = close.rolling(window=20, min_periods=1).mean()
        std20 = close.rolling(window=20, min_periods=1).std()
        bb_upper = sma20 + (2.0 * std20)
        bb_lower = sma20 - (2.0 * std20)

        kc = cls.calculate_keltner_channels(df, ema_period=20, atr_period=10, multiplier=1.5)
        # Squeeze is on when BB is completely within KC
        squeeze_on = (bb_lower > kc["lower"]) & (bb_upper < kc["upper"])
        return squeeze_on

    @staticmethod
    def calculate_vwap_and_deviation(df: pd.DataFrame, window: int = 20) -> Dict[str, pd.Series]:
        """Rolling VWAP and Z-score deviation."""
        close = df["Close"]
        high = df["High"]
        low = df["Low"]
        vol = df["Volume"].replace(0, 1.0)

        typical_price = (high + low + close) / 3.0
        pv = typical_price * vol

        rolling_pv = pv.rolling(window=window, min_periods=1).sum()
        rolling_vol = vol.rolling(window=window, min_periods=1).sum().replace(0, 1.0)
        vwap = rolling_pv / rolling_vol

        # Rolling standard deviation from VWAP
        diff = close - vwap
        std = diff.rolling(window=window, min_periods=1).std().replace(0, np.nan)
        zscore = (diff / std).fillna(0.0)

        return {
            "vwap": vwap,
            "vwap_deviation_zscore": zscore.clip(-4.0, 4.0),
        }

    @staticmethod
    def calculate_price_zscore(close: pd.Series, period: int = 20) -> pd.Series:
        """Z-Score of price dislocation relative to rolling mean."""
        mean = close.rolling(window=period, min_periods=1).mean()
        std = close.rolling(window=period, min_periods=1).std().replace(0, np.nan)
        z = (close - mean) / std
        return z.fillna(0.0).clip(-4.0, 4.0)

    @staticmethod
    def calculate_relative_strength(
        stock_close: pd.Series,
        benchmark_close: pd.Series,
        period: int = 20,
    ) -> pd.Series:
        """Relative strength of stock return vs benchmark index return over lookback period."""
        stock_ret = stock_close.pct_change(period).fillna(0.0)
        bench_ret = benchmark_close.pct_change(period).fillna(0.0)
        rs = stock_ret - bench_ret
        return rs.fillna(0.0)

    @staticmethod
    def calculate_ema_alignment_score(close: pd.Series) -> pd.Series:
        """Multi-timeframe EMA alignment score across EMA 9, 21, 50, 200.
        
        Returns float from +1.0 (Full Bullish Stack: 9 > 21 > 50 > 200) to -1.0 (Full Bearish Stack).
        """
        ema9 = close.ewm(span=9, adjust=False).mean()
        ema21 = close.ewm(span=21, adjust=False).mean()
        ema50 = close.ewm(span=50, adjust=False).mean()
        ema200 = close.ewm(span=200, adjust=False).mean()

        score = pd.Series(0.0, index=close.index)

        # Bullish points
        score += np.where(ema9 > ema21, 0.25, -0.25)
        score += np.where(ema21 > ema50, 0.25, -0.25)
        score += np.where(ema50 > ema200, 0.25, -0.25)
        score += np.where(close > ema9, 0.25, -0.25)

        return score.clip(-1.0, 1.0)
