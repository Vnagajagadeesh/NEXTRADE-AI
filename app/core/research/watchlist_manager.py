"""NEXTRADE AI - Persistent NSE Watchlist Intelligence Manager.

Manages user watchlist symbols with:
- Strict NSE equity symbol validation
- Duplicate prevention
- SQLite persistence via TelegramBotState (survives Railway restarts)
- Price, trend, and significant-movement monitoring (delayed/research-only labeled)
"""

import json
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from app.services.telegram.deduplicator import NotificationDeduplicator

VALID_NSE_SYMBOL_RE = re.compile(r"^[A-Z0-9&-]{1,20}\.NS$")
WATCHLIST_STATE_KEY = "user_watchlist_symbols"
DEFAULT_WATCHLIST = ["RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "INFY.NS", "ITC.NS"]


class WatchlistManager:
    """Persistent watchlist manager backed by NotificationDeduplicator/TelegramBotState."""

    def __init__(self, deduplicator: Optional[NotificationDeduplicator] = None):
        self.dedup = deduplicator or NotificationDeduplicator()

    @staticmethod
    def normalize_and_validate(raw_symbol: str) -> Tuple[bool, str, str]:
        """Normalize an NSE ticker and validate its format.

        Returns:
            (is_valid, normalized_symbol_with_ns, error_message)
        """
        if not raw_symbol or not isinstance(raw_symbol, str):
            return False, "", "Symbol cannot be empty."
        clean = raw_symbol.strip().upper()
        if clean.startswith("^") or " " in clean:
            return False, "", f"Invalid NSE equity symbol '{raw_symbol}'."
        if not clean.endswith(".NS"):
            clean = f"{clean}.NS"
        if not VALID_NSE_SYMBOL_RE.match(clean):
            return False, "", f"Invalid NSE symbol format: '{raw_symbol}'."
        return True, clean, ""

    def get_symbols(self) -> List[str]:
        """Return persisted watchlist symbols (seeding defaults on first run)."""
        raw = self.dedup.get_state(WATCHLIST_STATE_KEY)
        if raw is None:
            self.dedup.set_state(WATCHLIST_STATE_KEY, json.dumps(DEFAULT_WATCHLIST))
            return list(DEFAULT_WATCHLIST)
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return [str(s) for s in parsed]
        except Exception:
            pass
        return list(DEFAULT_WATCHLIST)

    def add_symbol(self, raw_symbol: str) -> Dict[str, Any]:
        """Validate and add a symbol to the persistent watchlist without duplicates."""
        ok, norm_sym, err = self.normalize_and_validate(raw_symbol)
        if not ok:
            return {"success": False, "status": "INVALID_SYMBOL", "message": err, "symbol": raw_symbol}

        symbols = self.get_symbols()
        if norm_sym in symbols:
            return {
                "success": False,
                "status": "DUPLICATE",
                "message": f"{norm_sym} is already in your watchlist.",
                "symbol": norm_sym,
            }

        symbols.append(norm_sym)
        self.dedup.set_state(WATCHLIST_STATE_KEY, json.dumps(symbols))
        return {
            "success": True,
            "status": "ADDED",
            "message": f"Added {norm_sym} to persistent watchlist.",
            "symbol": norm_sym,
            "count": len(symbols),
        }

    def remove_symbol(self, raw_symbol: str) -> Dict[str, Any]:
        """Remove a symbol from the persistent watchlist."""
        ok, norm_sym, err = self.normalize_and_validate(raw_symbol)
        if not ok:
            return {"success": False, "status": "INVALID_SYMBOL", "message": err, "symbol": raw_symbol}

        symbols = self.get_symbols()
        if norm_sym not in symbols:
            return {
                "success": False,
                "status": "NOT_FOUND",
                "message": f"{norm_sym} is not in your watchlist.",
                "symbol": norm_sym,
            }

        symbols = [s for s in symbols if s != norm_sym]
        self.dedup.set_state(WATCHLIST_STATE_KEY, json.dumps(symbols))
        return {
            "success": True,
            "status": "REMOVED",
            "message": f"Removed {norm_sym} from persistent watchlist.",
            "symbol": norm_sym,
            "count": len(symbols),
        }

    def monitor_watchlist(
        self,
        research_fn: Optional[Callable[[str], Dict[str, Any]]] = None,
    ) -> List[Dict[str, Any]]:
        """Evaluate price, trend, and significant-movement flags for persisted watchlist symbols."""
        if research_fn is None:
            from app.core.research.stock_research import stock_research_engine
            research_fn = stock_research_engine.research_stock

        entries: List[Dict[str, Any]] = []
        for sym in self.get_symbols():
            try:
                res = research_fn(sym)
                cmp_val = res.get("current_price") or res.get("market_price")
                tech = res.get("technical_analysis") or {}
                chg_pct = tech.get("change_percent")
                rel_vol = tech.get("relative_volume")
                trend = tech.get("trend", "UNKNOWN")

                alerts: List[str] = []
                if cmp_val is None or res.get("status") != "SUCCESS":
                    alerts.append("DATA_UNAVAILABLE")
                else:
                    if isinstance(chg_pct, (int, float)) and abs(chg_pct) >= 3.0:
                        alerts.append(f"SIGNIFICANT_MOVE ({chg_pct:+.2f}%)")
                    if isinstance(rel_vol, (int, float)) and rel_vol >= 2.0:
                        alerts.append(f"ABNORMAL_VOLUME ({rel_vol:.1f}x)")

                entries.append({
                    "symbol": sym.replace(".NS", ""),
                    "current_price": cmp_val if res.get("status") == "SUCCESS" else None,
                    "is_live_price": bool(res.get("is_live_price", False)),
                    "data_source": res.get("price_source") or res.get("data_source", "UNAVAILABLE"),
                    "trend": trend,
                    "composite_score": res.get("composite_score"),
                    "alerts": alerts,
                })
            except Exception:
                entries.append({
                    "symbol": sym.replace(".NS", ""),
                    "current_price": None,
                    "is_live_price": False,
                    "data_source": "UNAVAILABLE",
                    "trend": "UNKNOWN",
                    "composite_score": None,
                    "alerts": ["DATA_UNAVAILABLE"],
                })
        return entries
