"""NEXTRADE AI - Advanced Quantitative Strategy Families & Market Regime Classifier.

Implements the 4 distinct strategy families specified in Phase 13:
1. Market Regime Classifier: Trending Bullish, Trending Bearish, Ranging Low-Vol, Ranging High-Vol.
2. Trend Following Family: Multi-timeframe EMA, Supertrend, ADX strength, Donchian Breakout.
3. Mean Reversion Family: RSI extremes with trend filters, Bollinger Band reversion, VWAP Z-score dislocation.
4. Momentum Family: Relative Strength vs NIFTY 50, Volatility Squeeze expansion, Volume-confirmed momentum.

Includes regime-aware strategy routing:
- Prohibits mean reversion in strong directional bear trends.
- Prohibits breakout strategies in low-volume ranging regimes.
"""

from enum import Enum
from typing import Dict, Any, List, Optional, Tuple
import numpy as np
import pandas as pd

from app.core.indicators.technical import TechnicalIndicators
from app.core.indicators.advanced_indicators import AdvancedIndicators


class MarketRegime(str, Enum):
    """Classification of prevailing market structure."""
    TRENDING_BULLISH = "TRENDING_BULLISH"
    TRENDING_BEARISH = "TRENDING_BEARISH"
    RANGING_LOW_VOLATILITY = "RANGING_LOW_VOLATILITY"
    RANGING_HIGH_VOLATILITY = "RANGING_HIGH_VOLATILITY"
    UNKNOWN = "UNKNOWN"


class MarketRegimeClassifier:
    """Classifies market structure dynamically using causal indicators."""

    @classmethod
    def classify_regime(
        cls,
        df: pd.DataFrame,
        benchmark_df: Optional[pd.DataFrame] = None,
    ) -> Dict[str, Any]:
        """Classify current market regime at the latest bar."""
        if len(df) < 30:
            return {
                "regime": MarketRegime.UNKNOWN.value,
                "confidence": 0.5,
                "adx": 0.0,
                "atr_pct": 0.0,
                "ema_alignment": 0.0,
                "notes": "Insufficient data to classify regime",
            }

        close = df["Close"]
        latest_close = float(close.iloc[-1])

        adx_dict = AdvancedIndicators.calculate_adx(df, 14)
        latest_adx = float(adx_dict["adx"].iloc[-1])
        latest_plus_di = float(adx_dict["plus_di"].iloc[-1])
        latest_minus_di = float(adx_dict["minus_di"].iloc[-1])

        atr = TechnicalIndicators.calculate_atr(df, 14)
        latest_atr = float(atr.iloc[-1]) if not pd.isna(atr.iloc[-1]) else (latest_close * 0.015)
        atr_pct = (latest_atr / latest_close) * 100.0

        ema_align = float(AdvancedIndicators.calculate_ema_alignment_score(close).iloc[-1])
        sma50 = float(TechnicalIndicators.calculate_sma(close, 50).iloc[-1])

        # Regime determination rules
        is_trending = latest_adx >= 22.0
        is_high_vol = atr_pct >= 2.0

        if is_trending:
            if ema_align >= 0.25 and latest_close >= sma50 and latest_plus_di > latest_minus_di:
                regime = MarketRegime.TRENDING_BULLISH
                confidence = min(0.95, 0.50 + (latest_adx / 100.0) + (ema_align * 0.25))
            elif ema_align <= -0.25 and latest_close < sma50 and latest_minus_di > latest_plus_di:
                regime = MarketRegime.TRENDING_BEARISH
                confidence = min(0.95, 0.50 + (latest_adx / 100.0) + (abs(ema_align) * 0.25))
            else:
                regime = MarketRegime.TRENDING_BULLISH if latest_close >= sma50 else MarketRegime.TRENDING_BEARISH
                confidence = 0.65
        else:
            if is_high_vol:
                regime = MarketRegime.RANGING_HIGH_VOLATILITY
                confidence = min(0.85, 0.55 + (atr_pct / 10.0))
            else:
                regime = MarketRegime.RANGING_LOW_VOLATILITY
                confidence = min(0.90, 0.60 + ((22.0 - latest_adx) / 50.0))

        return {
            "regime": regime.value,
            "confidence": round(float(confidence), 3),
            "adx": round(latest_adx, 2),
            "atr_pct": round(atr_pct, 2),
            "ema_alignment": round(ema_align, 2),
            "latest_close": round(latest_close, 2),
            "sma_50": round(sma50, 2),
            "is_trending": is_trending,
            "is_high_vol": is_high_vol,
        }


class TrendFollowingStrategy:
    """Multi-timeframe Trend Following Strategy Family."""

    @classmethod
    def evaluate(cls, df: pd.DataFrame) -> Dict[str, Any]:
        """Evaluate Trend Following rules: EMA alignment + Supertrend + ADX confirmation."""
        if len(df) < 30:
            return {"signal": "HOLD", "score": 50.0, "reasons": ["Insufficient data"]}

        close = df["Close"]
        latest_close = float(close.iloc[-1])

        adx_res = AdvancedIndicators.calculate_adx(df, 14)
        adx_val = float(adx_res["adx"].iloc[-1])
        plus_di = float(adx_res["plus_di"].iloc[-1])
        minus_di = float(adx_res["minus_di"].iloc[-1])

        st_res = AdvancedIndicators.calculate_supertrend(df, period=10, multiplier=3.0)
        st_dir = int(st_res["direction"].iloc[-1])
        st_val = float(st_res["supertrend"].iloc[-1])

        ema_align = float(AdvancedIndicators.calculate_ema_alignment_score(close).iloc[-1])
        donchian = AdvancedIndicators.calculate_donchian_channels(df, 20)
        donchian_high = float(donchian["upper"].iloc[-2]) if len(donchian["upper"]) > 1 else float(donchian["upper"].iloc[-1])

        score = 50.0
        reasons = []

        # 1. Supertrend Bullish
        if st_dir == 1 and latest_close > st_val:
            score += 15.0
            reasons.append(f"Supertrend Bullish (₹{st_val:.2f})")
        elif st_dir == -1:
            score -= 20.0
            reasons.append(f"Supertrend Bearish (₹{st_val:.2f})")

        # 2. ADX Trend Strength Confirmation
        if adx_val >= 22.0 and plus_di > minus_di:
            score += 15.0
            reasons.append(f"Strong Bullish Trend: ADX {adx_val:.1f} (+DI > -DI)")
        elif adx_val >= 22.0 and minus_di > plus_di:
            score -= 15.0
            reasons.append(f"Strong Bearish Trend: ADX {adx_val:.1f} (-DI > +DI)")

        # 3. EMA Multi-Timeframe Alignment
        if ema_align >= 0.5:
            score += 15.0
            reasons.append(f"Bullish EMA Stack Alignment ({ema_align:+.2f})")
        elif ema_align <= -0.5:
            score -= 15.0
            reasons.append(f"Bearish EMA Stack Alignment ({ema_align:+.2f})")

        # 4. Donchian Channel 20d High Breakout
        if latest_close >= donchian_high:
            score += 10.0
            reasons.append(f"20-Day Donchian Breakout High (₹{donchian_high:.2f})")

        score = max(0.0, min(100.0, score))
        signal = "BUY" if score >= 70.0 else ("SELL" if score <= 30.0 else "HOLD")

        return {
            "family": "TREND_FOLLOWING",
            "signal": signal,
            "score": round(score, 1),
            "reasons": reasons,
            "supertrend_direction": "BULLISH" if st_dir == 1 else "BEARISH",
            "adx": round(adx_val, 1),
            "ema_alignment": round(ema_align, 2),
        }


class MeanReversionStrategy:
    """Mean Reversion Strategy Family with Trend Filters."""

    @classmethod
    def evaluate(cls, df: pd.DataFrame, regime: str = "UNKNOWN") -> Dict[str, Any]:
        """Evaluate Mean Reversion rules: RSI Extremes, Bollinger Band Reversion, VWAP Z-Score."""
        if len(df) < 30:
            return {"signal": "HOLD", "score": 50.0, "reasons": ["Insufficient data"]}

        close = df["Close"]
        latest_close = float(close.iloc[-1])

        rsi = float(TechnicalIndicators.calculate_rsi(close, 14).iloc[-1])
        bb = TechnicalIndicators.calculate_bollinger_bands(close, 20, 2.0)
        bb_lower = float(bb["lower"].iloc[-1])
        bb_upper = float(bb["upper"].iloc[-1])
        bb_mid = float(bb["middle"].iloc[-1])

        vwap_res = AdvancedIndicators.calculate_vwap_and_deviation(df, 20)
        vwap_zscore = float(vwap_res["vwap_deviation_zscore"].iloc[-1])
        vwap_val = float(vwap_res["vwap"].iloc[-1])

        zscore_price = float(AdvancedIndicators.calculate_price_zscore(close, 20).iloc[-1])

        score = 50.0
        reasons = []

        # CRITICAL REGIME FILTER: Prohibit mean-reversion BUY in strong bear trends!
        if regime == MarketRegime.TRENDING_BEARISH.value:
            return {
                "family": "MEAN_REVERSION",
                "signal": "HOLD",
                "score": 35.0,
                "reasons": ["Mean reversion BUY suppressed: Prohibited during TRENDING_BEARISH regime"],
                "rsi": round(rsi, 1),
                "vwap_zscore": round(vwap_zscore, 2),
            }

        # 1. RSI Extremes
        if rsi <= 28.0:
            score += 20.0
            reasons.append(f"RSI Deep Oversold ({rsi:.1f} <= 28)")
        elif rsi >= 72.0:
            score -= 20.0
            reasons.append(f"RSI Overbought ({rsi:.1f} >= 72)")

        # 2. Bollinger Band Reversion
        if latest_close <= bb_lower:
            score += 15.0
            reasons.append(f"Price at Lower Bollinger Band (₹{latest_close:.2f} <= ₹{bb_lower:.2f})")
        elif latest_close >= bb_upper:
            score -= 15.0
            reasons.append(f"Price at Upper Bollinger Band (₹{latest_close:.2f} >= ₹{bb_upper:.2f})")

        # 3. VWAP Z-Score Dislocation
        if vwap_zscore <= -1.8:
            score += 15.0
            reasons.append(f"VWAP Negative Dislocation (Z-Score {vwap_zscore:.2f} <= -1.8)")
        elif vwap_zscore >= 1.8:
            score -= 15.0
            reasons.append(f"VWAP Positive Dislocation (Z-Score {vwap_zscore:.2f} >= 1.8)")

        score = max(0.0, min(100.0, score))
        signal = "BUY" if score >= 70.0 else ("SELL" if score <= 30.0 else "HOLD")

        return {
            "family": "MEAN_REVERSION",
            "signal": signal,
            "score": round(score, 1),
            "reasons": reasons,
            "rsi": round(rsi, 1),
            "vwap_zscore": round(vwap_zscore, 2),
            "price_zscore": round(zscore_price, 2),
        }


class MomentumStrategy:
    """Momentum Strategy Family with Volatility Squeeze & Benchmark Relative Strength."""

    @classmethod
    def evaluate(
        cls,
        df: pd.DataFrame,
        benchmark_df: Optional[pd.DataFrame] = None,
        regime: str = "UNKNOWN",
    ) -> Dict[str, Any]:
        """Evaluate Momentum rules: Relative Strength vs NIFTY 50, Volatility Squeeze, Volume Surge."""
        if len(df) < 30:
            return {"signal": "HOLD", "score": 50.0, "reasons": ["Insufficient data"]}

        close = df["Close"]
        vol = df["Volume"].replace(0, 1.0)
        latest_close = float(close.iloc[-1])

        # CRITICAL REGIME FILTER: Avoid breakout strategies in low-volume ranging conditions!
        if regime == MarketRegime.RANGING_LOW_VOLATILITY.value:
            return {
                "family": "MOMENTUM",
                "signal": "HOLD",
                "score": 45.0,
                "reasons": ["Momentum breakout suppressed: Unsuitable low-volume ranging regime"],
                "relative_strength": 0.0,
                "squeeze_on": False,
            }

        score = 50.0
        reasons = []

        # 1. Benchmark Relative Strength vs NIFTY 50
        rs_val = 0.0
        if benchmark_df is not None and not benchmark_df.empty and len(benchmark_df) >= 20:
            rs_series = AdvancedIndicators.calculate_relative_strength(close, benchmark_df["Close"], 20)
            rs_val = float(rs_series.iloc[-1])
            if rs_val >= 0.02:  # Outperforming NIFTY 50 by >= 2% over 20 days
                score += 20.0
                reasons.append(f"Strong Relative Strength vs NIFTY 50 ({rs_val * 100.0:+.2f}% 20d Alpha)")
            elif rs_val <= -0.02:
                score -= 15.0
                reasons.append(f"Lagging Benchmark ({rs_val * 100.0:+.2f}% 20d Alpha)")

        # 2. Volatility Squeeze & Expansion
        squeeze_series = AdvancedIndicators.calculate_squeeze(df)
        is_squeeze = bool(squeeze_series.iloc[-1])
        was_squeeze_prev = bool(squeeze_series.iloc[-2]) if len(squeeze_series) > 1 else False

        if was_squeeze_prev and not is_squeeze:
            # Squeeze Fired / Expansion
            roc5 = float(close.pct_change(5).iloc[-1])
            if roc5 > 0.0:
                score += 15.0
                reasons.append(f"Volatility Squeeze Fired Bullish (5d ROC: {roc5 * 100.0:+.1f}%)")

        # 3. Volume-Confirmed Momentum
        vol_sma20 = float(vol.rolling(20, min_periods=1).mean().iloc[-1])
        latest_vol = float(vol.iloc[-1])
        vol_ratio = latest_vol / vol_sma20 if vol_sma20 > 0 else 1.0

        ret1 = float(close.pct_change(1).iloc[-1])
        if vol_ratio >= 1.5 and ret1 > 0.005:
            score += 15.0
            reasons.append(f"Volume Surge Expansion ({vol_ratio:.1f}x 20d avg with +{ret1 * 100.0:.1f}% gain)")

        score = max(0.0, min(100.0, score))
        signal = "BUY" if score >= 70.0 else ("SELL" if score <= 30.0 else "HOLD")

        return {
            "family": "MOMENTUM",
            "signal": signal,
            "score": round(score, 1),
            "reasons": reasons,
            "relative_strength": round(rs_val * 100.0, 2),
            "vol_ratio": round(vol_ratio, 2),
            "squeeze_on": is_squeeze,
        }

