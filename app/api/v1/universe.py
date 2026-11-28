"""NEXTRADE AI - Stock Universe API Endpoints."""

from typing import Optional
from fastapi import APIRouter, Query

from app.core.universe.nifty50 import (
    get_nifty50_symbols,
    get_smallcap_watchlist,
    get_stock_by_symbol,
)
from app.schemas.stock import StockUniverseResponse, StockInfo

router = APIRouter(tags=["Stock Universe"])


@router.get("/universe", response_model=StockUniverseResponse)
@router.get("/stocks", response_model=StockUniverseResponse)
def get_stock_universe(
    category: Optional[str] = Query(
        "ALL",
        description="Filter by category: 'NIFTY50', 'SMALLCAP', or 'ALL'",
    )
):
    """Retrieve curated Indian equity universe (Nifty 50 and small-caps)."""
    cat = (category or "ALL").upper()
    stocks = []

    if cat in ("NIFTY50", "ALL"):
        for item in get_nifty50_symbols():
            stocks.append(
                StockInfo(
                    symbol=item["symbol"],
                    ticker=item["ticker"],
                    name=item["name"],
                    sector=item["sector"],
                    category="NIFTY50",
                    exchange="NSE",
                    market_cap_category=item["market_cap_category"],
                )
            )

    if cat in ("SMALLCAP", "ALL"):
        for item in get_smallcap_watchlist():
            stocks.append(
                StockInfo(
                    symbol=item["symbol"],
                    ticker=item["ticker"],
                    name=item["name"],
                    sector=item["sector"],
                    category="SMALLCAP",
                    exchange="NSE",
                    market_cap_category=item["market_cap_category"],
                )
            )

    return StockUniverseResponse(
        total=len(stocks),
        category=cat,
        stocks=stocks,
    )


@router.get("/stocks/{symbol}", response_model=StockInfo)
def get_single_stock(symbol: str):
    """Lookup stock metadata by symbol."""
    item = get_stock_by_symbol(symbol)
    if not item:
        # Generic fallback
        clean = symbol.strip().upper()
        ticker = clean.replace(".NS", "").replace(".BO", "")
        return StockInfo(
            symbol=f"{ticker}.NS",
            ticker=ticker,
            name=f"{ticker} Equity",
            sector="General Equities",
            category="CUSTOM",
            exchange="NSE",
            market_cap_category="Mid/Small Cap",
        )

    return StockInfo(
        symbol=item["symbol"],
        ticker=item["ticker"],
        name=item["name"],
        sector=item["sector"],
        category=item.get("category", "NIFTY50"),
        exchange="NSE",
        market_cap_category=item["market_cap_category"],
    )
