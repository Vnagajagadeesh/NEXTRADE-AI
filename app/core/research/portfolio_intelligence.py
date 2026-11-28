"""NEXTRADE AI - Portfolio & Concentration Risk Intelligence Engine.

Audits real Groww Demat holdings and cash balances without fabricating missing data:
- Verifies Demat quantity, average buy price, and trustworthy current market price.
- Computes allocation %, sector concentration %, and unrealized P&L only when prices are verified.
- Flags observed risks (excessive concentration, unverified prices, missing avg price, volatility, gaps, abnormal volume).
- Explicitly distinguishes observed risk from predicted risk.
"""

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Callable, Dict, List, Optional
import logging

from app.core.universe.nifty50 import get_stock_by_symbol

logger = logging.getLogger(__name__)


def _r2(val: Decimal) -> float:
    return float(val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


class PortfolioIntelligenceEngine:
    """Computes verified portfolio valuation, sector concentration, and observed risk flags."""

    SINGLE_POSITION_WARN_PCT = 40.0
    SECTOR_CONCENTRATION_WARN_PCT = 50.0

    @classmethod
    def analyze_portfolio(
        cls,
        holdings_resp: Dict[str, Any],
        margin_resp: Dict[str, Any],
        price_lookup: Optional[Callable[[str], Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Build complete portfolio intelligence from Groww responses."""
        now_iso = datetime.now(timezone.utc).isoformat()

        # 1. Verified Available Cash (support both clear_cash and available_cash keys)
        margin_status = margin_resp.get("status", "UNAUTHENTICATED")
        raw_cash = margin_resp.get("clear_cash")
        if raw_cash is None:
            raw_cash = margin_resp.get("available_cash")
        cash_verified = (margin_status == "SUCCESS" and raw_cash is not None)
        available_cash = float(raw_cash) if cash_verified else None

        # 2. Holdings Analysis
        raw_holdings = holdings_resp.get("holdings", []) or []
        h_status = holdings_resp.get("status", "UNKNOWN")

        if price_lookup is None and raw_holdings:
            from app.core.research.stock_research import stock_research_engine
            price_lookup = stock_research_engine.research_stock

        enriched: List[Dict[str, Any]] = []
        observed_risks: List[str] = []
        sector_values: Dict[str, Decimal] = {}
        total_market_value = Decimal("0.00")
        total_cost_basis = Decimal("0.00")
        all_prices_verified = True
        all_avg_prices_valid = True

        for h in raw_holdings:
            sym = str(h.get("trading_symbol") or h.get("symbol") or "").strip().upper()
            bare_sym = sym.replace(".NS", "")
            qty = float(h.get("quantity") or 0)
            if qty <= 0 or not bare_sym:
                continue

            raw_avg = h.get("average_price")
            if raw_avg is None:
                raw_avg = h.get("avg_price")
            avg_price = float(raw_avg) if (raw_avg is not None and float(raw_avg) > 0) else None
            if avg_price is None:
                all_avg_prices_valid = False

            meta = get_stock_by_symbol(f"{bare_sym}.NS") or {}
            sector = meta.get("sector", "Unclassified")

            # Fetch trustworthy price (never fabricate)
            cmp_val: Optional[float] = None
            price_source = "UNAVAILABLE"
            is_live_price = False
            price_ts = None
            tech_info: Dict[str, Any] = {}

            if price_lookup is not None:
                try:
                    res = price_lookup(bare_sym)
                    raw_cmp = res.get("current_price") or res.get("market_price")
                    if (
                        res.get("status") == "SUCCESS"
                        and raw_cmp is not None
                        and isinstance(raw_cmp, (int, float))
                        and raw_cmp > 0
                        and not res.get("is_stale", False)
                    ):
                        cmp_val = float(raw_cmp)
                        price_source = res.get("price_source") or res.get("data_source", "yfinance")
                        is_live_price = bool(res.get("is_live_price", False))
                        price_ts = res.get("exchange_timestamp") or res.get("retrieved_at_utc")
                        tech_info = res.get("technical_analysis") or {}
                except Exception as exc:
                    logger.warning("Portfolio price lookup failed for %s: %s", bare_sym, exc)

            if cmp_val is None:
                all_prices_verified = False

            qty_d = Decimal(str(qty))
            cost_basis_d = (Decimal(str(avg_price)) * qty_d) if avg_price is not None else None
            mkt_val_d = (Decimal(str(cmp_val)) * qty_d) if cmp_val is not None else None

            if cost_basis_d is not None:
                total_cost_basis += cost_basis_d
            if mkt_val_d is not None:
                total_market_value += mkt_val_d
                sector_values[sector] = sector_values.get(sector, Decimal("0.00")) + mkt_val_d
            elif cost_basis_d is not None:
                sector_values[sector] = sector_values.get(sector, Decimal("0.00")) + cost_basis_d

            unrealized_pnl: Optional[float] = None
            unrealized_pnl_pct: Optional[float] = None
            if mkt_val_d is not None and cost_basis_d is not None and cost_basis_d > 0:
                pnl_d = mkt_val_d - cost_basis_d
                unrealized_pnl = _r2(pnl_d)
                unrealized_pnl_pct = _r2((pnl_d / cost_basis_d) * Decimal("100"))

            # Position-level observed risk signals
            pos_risks: List[str] = []
            if cmp_val is None:
                pos_risks.append("UNVERIFIED_PRICE")
            if avg_price is None:
                pos_risks.append("MISSING_AVG_PRICE")
            atr = tech_info.get("atr_14")
            if atr and cmp_val and (atr / cmp_val) * 100 > 3.0:
                pos_risks.append("HIGH_VOLATILITY")
            rel_vol = tech_info.get("relative_volume")
            if rel_vol and rel_vol >= 2.0:
                pos_risks.append("ABNORMAL_VOLUME")

            enriched.append({
                "symbol": bare_sym,
                "sector": sector,
                "quantity": qty,
                "average_price": avg_price,
                "current_price": cmp_val,
                "price_source": price_source,
                "is_live_price": is_live_price,
                "price_timestamp": price_ts,
                "cost_basis": _r2(cost_basis_d) if cost_basis_d is not None else None,
                "market_value": _r2(mkt_val_d) if mkt_val_d is not None else None,
                "unrealized_pnl": unrealized_pnl,
                "unrealized_pnl_pct": unrealized_pnl_pct,
                "allocation_pct": None,
                "observed_risk_flags": pos_risks,
            })

        # 3. Allocation % & Concentration Checks
        denom = total_market_value if total_market_value > 0 else total_cost_basis
        if denom > 0:
            for item in enriched:
                basis = item["market_value"] if item["market_value"] is not None else item["cost_basis"]
                if basis is not None:
                    alloc = _r2((Decimal(str(basis)) / denom) * Decimal("100"))
                    item["allocation_pct"] = alloc
                    if alloc >= cls.SINGLE_POSITION_WARN_PCT and len(enriched) > 1:
                        observed_risks.append(f"CONCENTRATION: {item['symbol']} represents {alloc:.1f}% of portfolio (>= {cls.SINGLE_POSITION_WARN_PCT:.0f}%).")

        sector_allocation: Dict[str, float] = {}
        if denom > 0:
            for sec, val in sector_values.items():
                sec_pct = _r2((val / denom) * Decimal("100"))
                sector_allocation[sec] = sec_pct
                if sec_pct >= cls.SECTOR_CONCENTRATION_WARN_PCT and len(sector_values) > 1:
                    observed_risks.append(f"SECTOR_CONCENTRATION: {sec} accounts for {sec_pct:.1f}% of holdings.")

        if enriched and not all_prices_verified:
            observed_risks.append("UNVERIFIED_PRICES: One or more holdings lack a trustworthy current price; total valuation/P&L marked incomplete.")
        if enriched and not all_avg_prices_valid:
            observed_risks.append("MISSING_AVG_PRICE: One or more holdings have missing/zero average buy price; P&L cannot be computed for them.")

        total_unrealized_pnl: Optional[float] = None
        if enriched and all_prices_verified and all_avg_prices_valid and total_cost_basis > 0:
            total_unrealized_pnl = _r2(total_market_value - total_cost_basis)

        return {
            "holdings_status": h_status,
            "margin_status": margin_status,
            "cash_verified": cash_verified,
            "available_cash": available_cash,
            "cash_retrieved_at_utc": margin_resp.get("retrieved_at_utc"),
            "holdings_count": len(enriched),
            "holdings": enriched,
            "total_market_value": _r2(total_market_value) if (enriched and all_prices_verified) else None,
            "total_cost_basis": _r2(total_cost_basis) if (enriched and all_avg_prices_valid) else None,
            "total_unrealized_pnl": total_unrealized_pnl,
            "sector_allocation_pct": sector_allocation,
            "observed_risks": observed_risks,
            "risk_classification_note": "Observed risks reflect verified holdings, concentration, and historical price/volume metrics (not predicted future returns).",
            "evaluated_at_utc": now_iso,
        }

    @staticmethod
    def evaluate_opportunity_risk(
        symbol: str,
        entry_price: Optional[float],
        stop_loss: Optional[float],
        target_1: Optional[float],
        atr_pct: Optional[float] = None,
        avg_volume: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Evaluate opportunity-level risk under the ₹500 cap without bypassing Groww funds."""
        from app.core.research.position_calculator import PositionSizingEngine, MAX_CAPITAL_CAP_INR

        if not entry_price or entry_price <= 0 or not stop_loss or stop_loss <= 0 or stop_loss >= entry_price:
            return {
                "symbol": symbol,
                "risk_grade": "UNVERIFIED",
                "affordable_under_500_cap": False,
                "risk_factors": ["Missing or invalid entry/stop-loss levels."],
            }

        price_d = Decimal(str(entry_price))
        charges = PositionSizingEngine._compute_statutory_charges(price_d, is_buy=True)["total_charges"]
        min_debit = float(price_d + charges)
        affordable = min_debit <= float(MAX_CAPITAL_CAP_INR)
        sl_dist_pct = round(((entry_price - stop_loss) / entry_price) * 100, 2)
        rr = round((target_1 - entry_price) / (entry_price - stop_loss), 2) if (target_1 and target_1 > entry_price) else None

        factors: List[str] = []
        if not affordable:
            factors.append(f"1-share total debit (₹{min_debit:,.2f}) exceeds ₹500.00 first-trade cap.")
        if atr_pct and atr_pct > 2.5:
            factors.append(f"Elevated volatility (ATR {atr_pct:.2f}%).")
        if avg_volume is not None and avg_volume < 100000:
            factors.append(f"Thin liquidity (20d avg volume {avg_volume:,.0f} < 100k).")
        if sl_dist_pct > 6.0:
            factors.append(f"Wide stop-loss distance ({sl_dist_pct:.2f}%).")

        return {
            "symbol": symbol,
            "min_1_share_debit_inr": round(min_debit, 2),
            "affordable_under_500_cap": affordable,
            "stop_loss_distance_pct": sl_dist_pct,
            "risk_reward_ratio": rr,
            "risk_grade": "HIGH" if len(factors) >= 2 else ("MODERATE" if factors else "CONTROLLED"),
            "risk_factors": factors,
        }
