"""NEXTRADE AI - Stock Screener Engine.

Filters stocks across Nifty 50 and small-caps according to quantitative parameters:
- RSI range (e.g. oversold, overbought, neutral)
- Moving average positioning (Price > SMA20, Price > SMA50)
- MACD histogram momentum
- Sector & Market Cap category
"""

from typing import List, Dict, Any, Optional
from app.core.universe.nifty50 import NIFTY_50_STOCKS, CONFIGURABLE_SMALLCAP_WATCHLIST
from app.core.market_data import get_market_data_provider
from app.core.indicators.technical import TechnicalIndicators


class StockScreener:
    """Quantitative stock screening engine."""

    @classmethod
    def screen_stocks(
        cls,
        universe: str = "ALL",  # NIFTY50, SMALLCAP, or ALL
        min_rsi: Optional[float] = None,
        max_rsi: Optional[float] = None,
        above_sma20: Optional[bool] = None,
        above_sma50: Optional[bool] = None,
        above_ema20: Optional[bool] = None,
        above_ema50: Optional[bool] = None,
        bullish_macd: Optional[bool] = None,
        min_volume_ratio: Optional[float] = None,
        min_volume: Optional[int] = None,
        sector: Optional[str] = None,
        limit: int = 20,
    ) -> List[Dict[str, Any]]:
        """Filter stocks matching technical, momentum, and liquidity criteria."""
        if universe.upper() == "NIFTY50":
            stock_list = NIFTY_50_STOCKS
        elif universe.upper() == "SMALLCAP":
            stock_list = CONFIGURABLE_SMALLCAP_WATCHLIST
        else:
            stock_list = NIFTY_50_STOCKS + CONFIGURABLE_SMALLCAP_WATCHLIST

        market_provider = get_market_data_provider()
        results = []

        for item in stock_list:
            if sector and sector.lower() not in item["sector"].lower():
                continue

            symbol = item["symbol"]
            try:
                hist = market_provider.get_historical_data(symbol, period="3mo", interval="1d")
                if hist.empty or len(hist) < 20:
                    continue

                ind = TechnicalIndicators.compute_all_indicators(hist, symbol=symbol)
                latest_close = ind["latest_close"]
                rsi = ind["rsi_14"]
                sma_20 = ind["sma_20"]
                sma_50 = ind["sma_50"]
                ema_20 = ind["ema_20"]
                ema_50 = ind["ema_50"]
                macd_hist = ind["macd_histogram"]
                vol_info = ind.get("volume_analysis", {})
                vol_ratio = vol_info.get("volume_ratio", 1.0)
                latest_vol = vol_info.get("latest_volume", 0)

                reasons = []

                # Apply filters
                if min_rsi is not None and rsi < min_rsi:
                    continue
                if max_rsi is not None and rsi > max_rsi:
                    continue
                if min_rsi is not None or max_rsi is not None:
                    reasons.append(f"RSI {rsi:.1f} within target range [{min_rsi or 0:.0f}-{max_rsi or 100:.0f}]")

                if above_sma20 is True and latest_close <= sma_20:
                    continue
                if above_sma20 is False and latest_close > sma_20:
                    continue
                if above_sma20 is True:
                    reasons.append(f"Price ₹{latest_close:.2f} above SMA-20 (₹{sma_20:.2f})")

                if above_sma50 is True and (sma_50 is None or latest_close <= sma_50):
                    continue
                if above_sma50 is False and (sma_50 is not None and latest_close > sma_50):
                    continue
                if above_sma50 is True and sma_50:
                    reasons.append(f"Price ₹{latest_close:.2f} above SMA-50 (₹{sma_50:.2f})")

                if above_ema20 is True and (ema_20 is None or latest_close <= ema_20):
                    continue
                if above_ema20 is True and ema_20:
                    reasons.append(f"Price above EMA-20 (₹{ema_20:.2f})")

                if above_ema50 is True and (ema_50 is None or latest_close <= ema_50):
                    continue
                if above_ema50 is True and ema_50:
                    reasons.append(f"Price above EMA-50 (₹{ema_50:.2f})")

                if bullish_macd is True and macd_hist <= 0:
                    continue
                if bullish_macd is False and macd_hist > 0:
                    continue
                if bullish_macd is True:
                    reasons.append(f"Positive MACD Momentum (+{macd_hist:.2f})")

                if min_volume_ratio is not None and vol_ratio < min_volume_ratio:
                    continue
                if min_volume_ratio is not None:
                    reasons.append(f"Volume Surge: {vol_ratio:.2f}x of 20-day average")

                if min_volume is not None and latest_vol < min_volume:
                    continue
                if min_volume is not None:
                    reasons.append(f"High Liquidity: {latest_vol:,} shares traded")

                if not reasons:
                    reasons.append("Matched baseline screener parameters")

                results.append(
                    {
                        "symbol": symbol,
                        "ticker": item["ticker"],
                        "name": item["name"],
                        "sector": item["sector"],
                        "market_cap_category": item["market_cap_category"],
                        "latest_close": latest_close,
                        "rsi_14": rsi,
                        "sma_20": sma_20,
                        "sma_50": sma_50,
                        "ema_20": ema_20,
                        "ema_50": ema_50,
                        "macd_histogram": macd_hist,
                        "volume_ratio": vol_ratio,
                        "latest_volume": latest_vol,
                        "trend_sentiment": ind["trend_sentiment"],
                        "qualifying_reasons": reasons,
                    }
                )

                if len(results) >= limit:
                    break

            except Exception:
                continue

        return results
