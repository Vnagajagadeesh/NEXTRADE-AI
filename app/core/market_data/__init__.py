"""NEXTRADE AI - Market Data Provider Factory."""

import os
from app.config import settings
from app.core.market_data.base import MarketDataProvider
from app.core.market_data.mock_adapter import MockMarketDataProvider
from app.core.market_data.yfinance_adapter import YFinanceAdapter

_data_provider_instance = None


def get_market_data_provider() -> MarketDataProvider:
    """Return the configured market data provider singleton."""
    global _data_provider_instance
    if _data_provider_instance is None:
        provider_name = os.environ.get("DATA_PROVIDER", settings.DATA_PROVIDER).strip().lower()
        if provider_name == "yfinance":
            _data_provider_instance = YFinanceAdapter(cache_ttl=settings.CACHE_TTL_SECONDS)
        else:
            _data_provider_instance = MockMarketDataProvider()
    return _data_provider_instance
