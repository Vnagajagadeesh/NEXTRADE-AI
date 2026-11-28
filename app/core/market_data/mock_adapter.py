"""NEXTRADE AI - Synthetic Mock Market Data Provider.

Provides deterministic, realistic OHLCV price series for tests and offline paper trading.
Data is clearly flagged as SIMULATED.
"""

import datetime
from typing import Dict, Any, List
import numpy as np
import pandas as pd

from app.core.market_data.base import MarketDataProvider
from app.core.market_data.validator import MarketDataValidator
from app.core.market_data.session import IST_TZ

# Benchmark baseline prices for key Indian equities
BASELINE_PRICES: Dict[str, float] = {
    "RELIANCE.NS": 2840.0,
    "TCS.NS": 3890.0,
    "HDFCBANK.NS": 1520.0,
    "ICICIBANK.NS": 1120.0,
    "INFY.NS": 1580.0,
    "BHARTIARTL.NS": 1410.0,
    "ITC.NS": 435.0,
    "SBIN.NS": 810.0,
    "LT.NS": 3560.0,
    "HINDUNILVR.NS": 2420.0,
    "BAJFINANCE.NS": 6850.0,
    "MARUTI.NS": 12100.0,
    "KOTAKBANK.NS": 1740.0,
    "TATASTEEL.NS": 150.0,
    "TATAMOTORS.NS": 980.0,
    "KPITTECH.NS": 1620.0,
    "CDSL.NS": 2180.0,
    "ANGELONE.NS": 2650.0,
    "TRENT.NS": 6450.0,
    "BEL.NS": 305.0,
}


class MockMarketDataProvider(MarketDataProvider):
    """Reliable offline synthetic data generator."""

    def __init__(self, seed: int = 42):
        self._seed = seed

    def _get_base_price(self, symbol: str) -> float:
        sym = symbol.strip().upper()
        if not sym.endswith(".NS"):
            sym = f"{sym}.NS"
        if sym.startswith("INVALID") or sym.startswith("UNKNOWN") or sym.startswith("FAKE"):
            return 0.0
        return BASELINE_PRICES.get(sym, 1000.0)

    def get_latest_price(self, symbol: str) -> float:
        base = self._get_base_price(symbol)
        # Small deterministic intraday jitter
        now_minute = datetime.datetime.now(datetime.timezone.utc).minute
        jitter = np.sin(len(symbol) + now_minute) * 0.005
        return round(base * (1 + jitter), 2)

    def get_historical_data(
        self,
        symbol: str,
        period: str = "1mo",
        interval: str = "1d",
    ) -> pd.DataFrame:
        base_price = self._get_base_price(symbol)
        days = 60 if period in ["2mo", "3mo"] else 30
        if period == "1y":
            days = 250

        # Deterministic random walk using symbol hash
        seed = abs(hash(symbol)) % (2**31 - 1)
        rng = np.random.RandomState(seed)

        now_utc = datetime.datetime.now(datetime.timezone.utc)
        dates = pd.date_range(end=now_utc, periods=days, freq="B")
        returns = rng.normal(loc=0.0004, scale=0.015, size=days)
        price_series = base_price * np.exp(np.cumsum(returns))

        highs = price_series * (1 + rng.uniform(0.002, 0.018, size=days))
        lows = price_series * (1 - rng.uniform(0.002, 0.018, size=days))
        opens = price_series * (1 + rng.uniform(-0.008, 0.008, size=days))
        volumes = rng.randint(200000, 5000000, size=days)

        df = pd.DataFrame(
            {
                "Open": np.round(opens, 2),
                "High": np.round(highs, 2),
                "Low": np.round(lows, 2),
                "Close": np.round(price_series, 2),
                "Volume": volumes,
            },
            index=dates,
        )
        clean_df, _ = MarketDataValidator.clean_and_validate_ohlcv(df, symbol=symbol)
        return clean_df

    def get_market_quote(self, symbol: str) -> Dict[str, Any]:
        price = self.get_latest_price(symbol)
        base = self._get_base_price(symbol)
        change = round(price - base, 2)
        change_pct = round((change / base) * 100, 2)
        now_utc = datetime.datetime.now(datetime.timezone.utc)
        now_ist = datetime.datetime.now(IST_TZ)
        now_iso = now_utc.isoformat()
        now_ist_str = now_ist.strftime("%Y-%m-%d %H:%M:%S IST")
        return {
            "symbol": symbol,
            "latest_price": price,
            "change": change,
            "change_percent": change_pct,
            "high": round(price * 1.012, 2),
            "low": round(price * 0.988, 2),
            "volume": 850000,
            "source": "SIMULATED_MOCK_FEED",
            "classification": "SYNTHETIC_OFFLINE",
            "is_simulated": True,
            "is_eligible_for_observation": False,
            "delay_minutes": 0,
            "source_timestamp_utc": now_iso,
            "source_timestamp_ist": now_ist_str,
            "fetch_timestamp_utc": now_iso,
            "fetch_timestamp_ist": now_ist_str,
            "timestamp_utc": now_iso,
            "timestamp_ist": now_ist_str,
            "data_age_seconds": 0.0,
            "data_age_human": "0s (Synthetic)",
            "is_stale": False,
            "staleness_reason": "Synthetic offline simulation feed. Excluded from verified real-market observation.",
            "feed_status": "ONLINE_SYNTHETIC",
            "disclaimer": "SIMULATED DATA: For paper trading and offline testing only. Not live market prices.",
        }

    def get_feed_health(self) -> Dict[str, Any]:
        """Return operational health of synthetic mock adapter."""
        return {
            "provider_name": "MockMarketDataProvider",
            "feed_type": "SYNTHETIC_OFFLINE",
            "classification": "SYNTHETIC_OFFLINE",
            "is_external": False,
            "is_connected": True,
            "is_observation_eligible": False,
            "latency_ms": 0.5,
            "last_checked_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "status": "HEALTHY_SYNTHETIC",
            "disclaimer": "Synthetic engine active. Deterministic simulation for paper-trading observation.",
        }

