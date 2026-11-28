"""NEXTRADE AI - Universe Package."""

from app.core.universe.nifty50 import (
    NIFTY_50_STOCKS,
    CONFIGURABLE_SMALLCAP_WATCHLIST,
    get_nifty50_symbols,
    get_smallcap_watchlist,
    get_stock_by_symbol,
)

__all__ = [
    "NIFTY_50_STOCKS",
    "CONFIGURABLE_SMALLCAP_WATCHLIST",
    "get_nifty50_symbols",
    "get_smallcap_watchlist",
    "get_stock_by_symbol",
]
