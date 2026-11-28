"""NEXTRADE AI - Nifty 50 and Small-Cap Stock Universe.

Contains curated metadata for the Nifty 50 constituents and an Indian small-cap watchlist.
All ticker symbols include the '.NS' suffix for National Stock Exchange (NSE) compatibility.
"""

from typing import List, Dict, Any, Optional

NIFTY_50_STOCKS: List[Dict[str, str]] = [
    {"ticker": "RELIANCE", "symbol": "RELIANCE.NS", "name": "Reliance Industries Ltd", "sector": "Energy / Oil & Gas", "market_cap_category": "Large Cap"},
    {"ticker": "TCS", "symbol": "TCS.NS", "name": "Tata Consultancy Services Ltd", "sector": "Information Technology", "market_cap_category": "Large Cap"},
    {"ticker": "HDFCBANK", "symbol": "HDFCBANK.NS", "name": "HDFC Bank Ltd", "sector": "Financial Services", "market_cap_category": "Large Cap"},
    {"ticker": "ICICIBANK", "symbol": "ICICIBANK.NS", "name": "ICICI Bank Ltd", "sector": "Financial Services", "market_cap_category": "Large Cap"},
    {"ticker": "INFY", "symbol": "INFY.NS", "name": "Infosys Ltd", "sector": "Information Technology", "market_cap_category": "Large Cap"},
    {"ticker": "BHARTIARTL", "symbol": "BHARTIARTL.NS", "name": "Bharti Airtel Ltd", "sector": "Telecommunications", "market_cap_category": "Large Cap"},
    {"ticker": "ITC", "symbol": "ITC.NS", "name": "ITC Ltd", "sector": "Consumer Goods / FMCG", "market_cap_category": "Large Cap"},
    {"ticker": "SBIN", "symbol": "SBIN.NS", "name": "State Bank of India", "sector": "Financial Services", "market_cap_category": "Large Cap"},
    {"ticker": "LT", "symbol": "LT.NS", "name": "Larsen & Toubro Ltd", "sector": "Construction & Engineering", "market_cap_category": "Large Cap"},
    {"ticker": "HINDUNILVR", "symbol": "HINDUNILVR.NS", "name": "Hindustan Unilever Ltd", "sector": "Consumer Goods / FMCG", "market_cap_category": "Large Cap"},
    {"ticker": "BAJFINANCE", "symbol": "BAJFINANCE.NS", "name": "Bajaj Finance Ltd", "sector": "Financial Services", "market_cap_category": "Large Cap"},
    {"ticker": "MARUTI", "symbol": "MARUTI.NS", "name": "Maruti Suzuki India Ltd", "sector": "Automobile", "market_cap_category": "Large Cap"},
    {"ticker": "KOTAKBANK", "symbol": "KOTAKBANK.NS", "name": "Kotak Mahindra Bank Ltd", "sector": "Financial Services", "market_cap_category": "Large Cap"},
    {"ticker": "AXISBANK", "symbol": "AXISBANK.NS", "name": "Axis Bank Ltd", "sector": "Financial Services", "market_cap_category": "Large Cap"},
    {"ticker": "ASIANPAINT", "symbol": "ASIANPAINT.NS", "name": "Asian Paints Ltd", "sector": "Consumer Goods", "market_cap_category": "Large Cap"},
    {"ticker": "HCLTECH", "symbol": "HCLTECH.NS", "name": "HCL Technologies Ltd", "sector": "Information Technology", "market_cap_category": "Large Cap"},
    {"ticker": "TITAN", "symbol": "TITAN.NS", "name": "Titan Company Ltd", "sector": "Consumer Durables", "market_cap_category": "Large Cap"},
    {"ticker": "SUNPHARMA", "symbol": "SUNPHARMA.NS", "name": "Sun Pharmaceutical Industries Ltd", "sector": "Healthcare / Pharma", "market_cap_category": "Large Cap"},
    {"ticker": "TATASTEEL", "symbol": "TATASTEEL.NS", "name": "Tata Steel Ltd", "sector": "Metals & Mining", "market_cap_category": "Large Cap"},
    {"ticker": "NTPC", "symbol": "NTPC.NS", "name": "NTPC Ltd", "sector": "Utilities / Power", "market_cap_category": "Large Cap"},
    {"ticker": "POWERGRID", "symbol": "POWERGRID.NS", "name": "Power Grid Corporation of India", "sector": "Utilities / Power", "market_cap_category": "Large Cap"},
    {"ticker": "M&M", "symbol": "M&M.NS", "name": "Mahindra & Mahindra Ltd", "sector": "Automobile", "market_cap_category": "Large Cap"},
    {"ticker": "ULTRACEMCO", "symbol": "ULTRACEMCO.NS", "name": "UltraTech Cement Ltd", "sector": "Materials / Cement", "market_cap_category": "Large Cap"},
    {"ticker": "ONGC", "symbol": "ONGC.NS", "name": "Oil & Natural Gas Corporation", "sector": "Energy / Oil & Gas", "market_cap_category": "Large Cap"},
    {"ticker": "WIPRO", "symbol": "WIPRO.NS", "name": "Wipro Ltd", "sector": "Information Technology", "market_cap_category": "Large Cap"},
    {"ticker": "BAJAJFINSV", "symbol": "BAJAJFINSV.NS", "name": "Bajaj Finserv Ltd", "sector": "Financial Services", "market_cap_category": "Large Cap"},
    {"ticker": "ADANIENT", "symbol": "ADANIENT.NS", "name": "Adani Enterprises Ltd", "sector": "Conglomerate", "market_cap_category": "Large Cap"},
    {"ticker": "ADANIPORTS", "symbol": "ADANIPORTS.NS", "name": "Adani Ports and SEZ Ltd", "sector": "Infrastructure / Logistics", "market_cap_category": "Large Cap"},
    {"ticker": "COALINDIA", "symbol": "COALINDIA.NS", "name": "Coal India Ltd", "sector": "Metals & Mining", "market_cap_category": "Large Cap"},
    {"ticker": "JSWSTEEL", "symbol": "JSWSTEEL.NS", "name": "JSW Steel Ltd", "sector": "Metals & Mining", "market_cap_category": "Large Cap"},
    {"ticker": "NESTLEIND", "symbol": "NESTLEIND.NS", "name": "Nestle India Ltd", "sector": "Consumer Goods / FMCG", "market_cap_category": "Large Cap"},
    {"ticker": "GRASIM", "symbol": "GRASIM.NS", "name": "Grasim Industries Ltd", "sector": "Materials", "market_cap_category": "Large Cap"},
    {"ticker": "TECHM", "symbol": "TECHM.NS", "name": "Tech Mahindra Ltd", "sector": "Information Technology", "market_cap_category": "Large Cap"},
    {"ticker": "HINDALCO", "symbol": "HINDALCO.NS", "name": "Hindalco Industries Ltd", "sector": "Metals & Mining", "market_cap_category": "Large Cap"},
    {"ticker": "INDUSINDBK", "symbol": "INDUSINDBK.NS", "name": "IndusInd Bank Ltd", "sector": "Financial Services", "market_cap_category": "Large Cap"},
    {"ticker": "CIPLA", "symbol": "CIPLA.NS", "name": "Cipla Ltd", "sector": "Healthcare / Pharma", "market_cap_category": "Large Cap"},
    {"ticker": "DRREDDY", "symbol": "DRREDDY.NS", "name": "Dr. Reddy's Laboratories Ltd", "sector": "Healthcare / Pharma", "market_cap_category": "Large Cap"},
    {"ticker": "EICHERMOT", "symbol": "EICHERMOT.NS", "name": "Eicher Motors Ltd", "sector": "Automobile", "market_cap_category": "Large Cap"},
    {"ticker": "DIVISLAB", "symbol": "DIVISLAB.NS", "name": "Divi's Laboratories Ltd", "sector": "Healthcare / Pharma", "market_cap_category": "Large Cap"},
    {"ticker": "BPCL", "symbol": "BPCL.NS", "name": "Bharat Petroleum Corporation Ltd", "sector": "Energy / Oil & Gas", "market_cap_category": "Large Cap"},
    {"ticker": "BRITANNIA", "symbol": "BRITANNIA.NS", "name": "Britannia Industries Ltd", "sector": "Consumer Goods / FMCG", "market_cap_category": "Large Cap"},
    {"ticker": "APOLLOHOSP", "symbol": "APOLLOHOSP.NS", "name": "Apollo Hospitals Enterprise Ltd", "sector": "Healthcare", "market_cap_category": "Large Cap"},
    {"ticker": "HEROMOTOCO", "symbol": "HEROMOTOCO.NS", "name": "Hero MotoCorp Ltd", "sector": "Automobile", "market_cap_category": "Large Cap"},
    {"ticker": "TATACONSUM", "symbol": "TATACONSUM.NS", "name": "Tata Consumer Products Ltd", "sector": "Consumer Goods / FMCG", "market_cap_category": "Large Cap"},
    {"ticker": "BAJAJ-AUTO", "symbol": "BAJAJ-AUTO.NS", "name": "Bajaj Auto Ltd", "sector": "Automobile", "market_cap_category": "Large Cap"},
    {"ticker": "SHRIRAMFIN", "symbol": "SHRIRAMFIN.NS", "name": "Shriram Finance Ltd", "sector": "Financial Services", "market_cap_category": "Large Cap"},
    {"ticker": "TRENT", "symbol": "TRENT.NS", "name": "Trent Ltd", "sector": "Retail", "market_cap_category": "Large Cap"},
    {"ticker": "BEL", "symbol": "BEL.NS", "name": "Bharat Electronics Ltd", "sector": "Defence / Aerospace", "market_cap_category": "Large Cap"},
    {"ticker": "SBILIFE", "symbol": "SBILIFE.NS", "name": "SBI Life Insurance Company Ltd", "sector": "Financial Services", "market_cap_category": "Large Cap"},
    {"ticker": "HDFCLIFE", "symbol": "HDFCLIFE.NS", "name": "HDFC Life Insurance Company Ltd", "sector": "Financial Services", "market_cap_category": "Large Cap"},
]

CONFIGURABLE_SMALLCAP_WATCHLIST: List[Dict[str, str]] = [
    {"ticker": "KPITTECH", "symbol": "KPITTECH.NS", "name": "KPIT Technologies Ltd", "sector": "IT / Automotive Software", "market_cap_category": "Small/Mid Cap"},
    {"ticker": "TATAELXSI", "symbol": "TATAELXSI.NS", "name": "Tata Elxsi Ltd", "sector": "Technology / Design", "market_cap_category": "Small/Mid Cap"},
    {"ticker": "CDSL", "symbol": "CDSL.NS", "name": "Central Depository Services Ltd", "sector": "Financial Market Infrastructure", "market_cap_category": "Small/Mid Cap"},
    {"ticker": "HAPPSTMNDS", "symbol": "HAPPSTMNDS.NS", "name": "Happiest Minds Technologies", "sector": "Information Technology", "market_cap_category": "Small Cap"},
    {"ticker": "ROUTE", "symbol": "ROUTE.NS", "name": "Route Mobile Ltd", "sector": "Cloud Communications", "market_cap_category": "Small Cap"},
    {"ticker": "ANGELONE", "symbol": "ANGELONE.NS", "name": "Angel One Ltd", "sector": "Fintech / Brokerage", "market_cap_category": "Small/Mid Cap"},
    {"ticker": "CAMS", "symbol": "CAMS.NS", "name": "Computer Age Management Services", "sector": "Financial Infrastructure", "market_cap_category": "Small/Mid Cap"},
    {"ticker": "CLEAN", "symbol": "CLEAN.NS", "name": "Clean Science and Technology", "sector": "Specialty Chemicals", "market_cap_category": "Small/Mid Cap"},
    {"ticker": "MAPMYINDIA", "symbol": "MAPMYINDIA.NS", "name": "CE Info Systems Ltd", "sector": "Geospatial / Tech", "market_cap_category": "Small Cap"},
    {"ticker": "LATENTVIEW", "symbol": "LATENTVIEW.NS", "name": "Latent View Analytics Ltd", "sector": "Data Analytics / AI", "market_cap_category": "Small Cap"},
]


def get_nifty50_symbols() -> List[Dict[str, str]]:
    """Return all 50 Nifty 50 constituent stocks."""
    return NIFTY_50_STOCKS


def get_smallcap_watchlist() -> List[Dict[str, str]]:
    """Return configurable small-cap watchlist."""
    return CONFIGURABLE_SMALLCAP_WATCHLIST


def get_stock_by_symbol(symbol: str) -> Optional[Dict[str, str]]:
    """Lookup stock metadata by NSE symbol or ticker."""
    clean_sym = symbol.strip().upper()
    all_stocks = NIFTY_50_STOCKS + CONFIGURABLE_SMALLCAP_WATCHLIST
    for item in all_stocks:
        if item["symbol"] == clean_sym or item["ticker"] == clean_sym or item["symbol"].startswith(clean_sym + "."):
            return item
    return None


class NSEUniverseManager:
    """Advanced NSE Equity Universe Manager (Phase 59)."""

    DELISTED_OR_INVALID_YAHOO = frozenset({"TATAMOTORS.NS"})
    UNSUPPORTED_PREFIXES = ("^", "BTC", "ETH", "NIFTY_FUT", "BANKNIFTY_FUT")

    @classmethod
    def validate_equity_symbol(cls, raw_symbol: str) -> Dict[str, Any]:
        import re
        if not raw_symbol or not isinstance(raw_symbol, str):
            return {"is_valid": False, "symbol": "", "reason": "Empty symbol."}
        clean = raw_symbol.strip().upper()
        if any(clean.startswith(p) for p in cls.UNSUPPORTED_PREFIXES) or any(x in clean for x in ("CE", "PE", "FUT")):
            if clean.endswith(("CE", "PE", "FUT")) or clean.startswith("^"):
                return {"is_valid": False, "symbol": clean, "reason": "Unsupported derivative, index, or crypto instrument."}
        if not clean.endswith(".NS"):
            clean = f"{clean}.NS"
        if clean in cls.DELISTED_OR_INVALID_YAHOO:
            return {"is_valid": False, "symbol": clean, "reason": f"{clean} flagged as delisted/invalid on Yahoo Finance."}
        if not re.match(r"^[A-Z0-9&-]{1,20}\.NS$", clean):
            return {"is_valid": False, "symbol": clean, "reason": f"Invalid NSE equity format: {raw_symbol}"}
        return {"is_valid": True, "symbol": clean, "reason": "Valid NSE equity symbol."}

    @classmethod
    def audit_universe(cls) -> Dict[str, Any]:
        seen = set()
        duplicates = []
        valid_symbols = []
        for s in NIFTY_50_STOCKS + CONFIGURABLE_SMALLCAP_WATCHLIST:
            sym = s["symbol"]
            if sym in seen:
                duplicates.append(sym)
            seen.add(sym)
            if cls.validate_equity_symbol(sym)["is_valid"]:
                valid_symbols.append(sym)
        return {
            "total_configured": len(NIFTY_50_STOCKS) + len(CONFIGURABLE_SMALLCAP_WATCHLIST),
            "valid_equities": len(valid_symbols),
            "duplicates": duplicates,
            "delisted_excluded": sorted(cls.DELISTED_OR_INVALID_YAHOO),
            "source": "NEXTRADE_CURATED_NSE_UNIVERSE",
        }
