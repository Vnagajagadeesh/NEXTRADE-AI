"""NEXTRADE AI - Base Market Data Provider Interface.

Defines the contract for market data adapters.
Decouples application logic from specific data providers.
"""

from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional
import datetime
import pandas as pd


class MarketDataProvider(ABC):
    """Abstract provider for Indian equity market data."""

    @property
    def is_eod_finalized(self) -> bool:
        """Indicate whether the daily EOD candle is confirmed finalized.
        
        Fail-closed default: False. Must be explicitly True on verified providers.
        """
        return False

    @property
    def has_finalization_evidence(self) -> bool:
        """Indicate whether provider possesses official exchange finalization evidence.
        
        Fail-closed default: False. Must be explicitly True on verified providers.
        """
        return False

    def get_eod_finalization_evidence(
        self,
        target_date: Optional[datetime.date] = None,
        symbols: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Return date- and symbol-specific exchange settlement finalization evidence.
        
        Fail-closed default implementation returns has_evidence=False.
        """
        return {
            "target_date": target_date,
            "is_finalized": False,
            "has_evidence": False,
            "evidence_source": self.__class__.__name__,
            "symbols_evidence": {sym: False for sym in (symbols or [])},
            "rejection_reason": (
                f"Provider {self.__class__.__name__} does not supply official exchange EOD finalization evidence."
            ),
        }

    @abstractmethod
    def get_latest_price(self, symbol: str) -> float:
        """Fetch the latest known price for a symbol in INR."""
        pass

    @abstractmethod
    def get_historical_data(
        self,
        symbol: str,
        period: str = "1mo",
        interval: str = "1d",
    ) -> pd.DataFrame:
        """Fetch historical OHLCV data as a pandas DataFrame.

        DataFrame columns must include: ['Open', 'High', 'Low', 'Close', 'Volume']
        with a DatetimeIndex.
        """
        pass

    @abstractmethod
    def get_market_quote(self, symbol: str) -> Dict[str, Any]:
        """Fetch summary quote including day high, low, volume, and change."""
        pass

    @abstractmethod
    def get_feed_health(self) -> Dict[str, Any]:
        """Return operational health, latency, provider identity, and data freshness."""
        pass

