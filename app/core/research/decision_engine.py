"""NEXTRADE AI - Autonomous Opportunity Discovery & Trading Decision Engine.

Core Functionality:
1. Universe Opportunity Scanner:
   - Scans eligible liquid NSE stocks.
   - Ranks stocks by confluence of evidence (Technical + Fundamental + Regime alignment).
   - Rejects illiquid names, conflicting indicators, and unfavorable risk/reward setups.
2. Strict Decision Engine:
   - Every evaluated stock receives exactly one decision: BUY / SELL / HOLD / WAIT.
   - Generates exact levels: Suggested Entry Range, Stop-Loss, Target 1 (1.5R), Target 2 (2.5R+).
   - Risk/Reward Ratio, Expected Holding Period, Invalidation Conditions, and Expiry.
   - Multi-dimensional evidence (Technical, Fundamental, News, Regime).
   - Explicit SELL distinction (Exiting existing demat holdings only; short selling prohibited).
   - Produces WAIT whenever conviction threshold is not met (Never forces daily trades).
"""

from typing import Dict, Any, List, Optional
from datetime import datetime, timezone, timedelta
import logging
import math
import pandas as pd

from app.core.research.market_intelligence import market_intelligence_engine
from app.core.research.stock_research import stock_research_engine
from app.core.universe.nifty50 import get_nifty50_symbols, get_smallcap_watchlist

logger = logging.getLogger(__name__)


class DecisionEngine:
    """Evaluates stock opportunities and emits disciplined BUY / SELL / HOLD / WAIT decisions."""

    MIN_RISK_REWARD_RATIO = 1.50
    CONVICTION_THRESHOLD_BUY = 70.0  # composite score needed for BUY
    CONVICTION_THRESHOLD_SELL = 35.0  # composite score threshold for SELL

    def __init__(self):
        pass

    def evaluate_stock(
        self,
        symbol: str,
        research_data: Optional[Dict[str, Any]] = None,
        market_intel: Optional[Dict[str, Any]] = None,
        existing_holding_qty: int = 0,
    ) -> Dict[str, Any]:
        """Generate comprehensive decision (BUY, SELL, HOLD, or WAIT) for a single stock."""
        clean_sym = symbol.strip().upper()
        now_utc = datetime.now(timezone.utc)
        now_iso = now_utc.isoformat()

        # 1. Obtain Research & Market Intelligence
        if research_data is None:
            research_data = stock_research_engine.research_stock(clean_sym)

        if (
            not research_data
            or research_data.get("status") in ("INSUFFICIENT_DATA", "DATA_UNAVAILABLE")
            or research_data.get("is_stale", False)
            or research_data.get("data_quality") in ("STALE_DATA", "SYNTHETIC_FALLBACK_REJECTED", "DATA_UNAVAILABLE", "INSUFFICIENT_DATA")
        ):
            return self._build_wait_decision(
                symbol=clean_sym,
                company_name=research_data.get("company_name", clean_sym) if research_data else clean_sym,
                current_price=None,
                reason=f"WAIT — DATA UNAVAILABLE: {research_data.get('error', 'Insufficient, stale, or unverified market data.') if research_data else 'No data'}",
                invalidating_conditions=["Need reliable, fresh, non-zero historical and market price data."],
                now_iso=now_iso,
                price_source=research_data.get("data_source", "UNAVAILABLE") if research_data else "UNAVAILABLE",
                data_quality=research_data.get("data_quality", "DATA_UNAVAILABLE") if research_data else "DATA_UNAVAILABLE",
            )

        current_price = research_data.get("current_price")
        if current_price is None:
            current_price = research_data.get("market_price")

        # CRITICAL SAFETY GATE: Price must be positive float
        if (
            current_price is None
            or not isinstance(current_price, (int, float))
            or math.isnan(current_price)
            or math.isinf(current_price)
            or current_price <= 0
        ):
            return self._build_wait_decision(
                symbol=clean_sym,
                company_name=research_data.get("company_name", clean_sym),
                current_price=None,
                reason="WAIT — DATA UNAVAILABLE: Reliable market price is missing, zero, or unverified.",
                invalidating_conditions=["Valid positive market price required for research and decision generation."],
                now_iso=now_iso,
                price_source=research_data.get("data_source", "UNAVAILABLE"),
                data_quality="DATA_UNAVAILABLE",
            )

        current_price = float(current_price)

        if market_intel is None:
            market_intel = market_intelligence_engine.get_market_intelligence()

        # 2. Extract Key Analytical Signals
        tech = research_data.get("technical_analysis") or {}
        fund = research_data.get("fundamental_analysis") or {}
        news = research_data.get("news_and_events") or {}
        regime = market_intel.get("regime", "UNCERTAIN")

        tech_score = tech.get("technical_score", 50.0)
        fund_score = fund.get("fundamental_score", 50.0)
        composite_score = research_data.get("composite_score", 50.0)

        atr = tech.get("atr_14", current_price * 0.02)
        ema_50 = tech.get("ema_50", current_price)
        ema_200 = tech.get("ema_200", current_price)
        rsi_14 = tech.get("rsi_14", 50.0)
        is_breakout = tech.get("is_breakout", False)
        is_breakdown = tech.get("is_breakdown", False)
        support_levels = tech.get("support_levels", [round(current_price * 0.97, 2)])
        resistance_levels = tech.get("resistance_levels", [round(current_price * 1.05, 2)])

        # 3. Detect Conflicts & Disqualifiers
        conflicts: List[str] = []
        if rsi_14 > 74.0:
            conflicts.append(f"RSI is severely overbought ({rsi_14:.1f} > 74); high risk of immediate pullback.")
        if rsi_14 < 32.0:
            conflicts.append(f"RSI exhibits steep oversold momentum ({rsi_14:.1f} < 32); bottom not yet confirmed.")
        if regime == "BEARISH":
            conflicts.append("Broader market (NIFTY 50) is in a BEARISH regime; headwinds for fresh long swing setups.")
        if regime == "HIGH VOLATILITY":
            conflicts.append("Elevated market volatility; wide stop-loss buffer required which degrades risk-reward.")
        if fund.get("balance_sheet_health") == "WEAK":
            conflicts.append("Weak fundamental health (high leverage or declining margins).")

        # 4. Compute Structured Swing Trade Levels
        # Stop loss placed below primary support with an ATR buffer
        primary_support = support_levels[0] if support_levels else (current_price - (atr * 1.5))
        stop_loss = round(min(primary_support - (atr * 0.5), current_price - (atr * 1.2)), 2)
        # Guard against non-positive or inverted stop loss
        if stop_loss >= current_price or stop_loss <= 0:
            stop_loss = round(current_price * 0.965, 2)  # default 3.5% risk

        risk_amount = round(current_price - stop_loss, 2)
        risk_pct = round((risk_amount / current_price) * 100, 2)

        # Target 1: Conservative 1.5R swing target
        target_1 = round(current_price + (risk_amount * 1.50), 2)
        # Target 2: Extended 2.5R runner target
        target_2 = round(current_price + (risk_amount * 2.50), 2)

        reward_amount_t1 = round(target_1 - current_price, 2)
        rr_ratio = round(reward_amount_t1 / max(0.01, risk_amount), 2)

        # Validation of calculated levels
        levels_valid = (
            current_price > 0
            and stop_loss > 0
            and stop_loss < current_price
            and target_1 > current_price
            and target_2 > target_1
            and rr_ratio >= self.MIN_RISK_REWARD_RATIO
        )

        # Entry Range
        entry_low = round(current_price * 0.995, 2)
        entry_high = round(current_price * 1.005, 2)

        # Recommendation Expiry (5 trading days from now)
        expiry_date = (now_utc + timedelta(days=7)).strftime("%Y-%m-%d")

        # Data Freshness & Provenance
        data_source = research_data.get("price_source") or research_data.get("data_source", "YFINANCE")
        data_quality = research_data.get("data_quality", "DELAYED_RESEARCH_ONLY")
        is_live = bool(research_data.get("is_live_price", False))
        exchange_ts = research_data.get("exchange_timestamp")

        # 5. Decision Rules
        decision: str = "WAIT"
        decision_reason: str = ""
        technical_reasoning = (
            f"Trend: {tech.get('trend', 'CONSOLIDATION')}. Price ₹{current_price:,.2f} vs 50 EMA ₹{ema_50:,.2f}. "
            f"RSI(14): {rsi_14:.1f}, Relative Volume: {tech.get('relative_volume', 1.0)}x. "
            f"{'Breakout confirmed with volume accumulation.' if is_breakout else 'Consolidating near pivot levels.'}"
        )
        fundamental_reasoning = (
            f"Financial Health: {fund.get('balance_sheet_health', 'STABLE')}. ROE: {fund.get('roe_percent') or 'N/A'}%, "
            f"P/E: {fund.get('pe_ratio') or 'N/A'}, Debt/Equity: {fund.get('debt_to_equity_ratio') or 'N/A'}. "
            f"Profit Margin: {fund.get('profit_margin_percent') or 'N/A'}%."
        )
        news_reasoning = (
            f"Headlines: {len(news.get('recent_headlines', []))} recent announcements reviewed. "
            f"Upcoming Earnings: {news.get('earnings_calendar_date') or 'None scheduled within 10 days'}."
        )

        invalidating_conditions: List[str] = [
            f"Price breaks decisively below Stop-Loss ₹{stop_loss:,.2f} on a closing basis.",
            "NIFTY 50 breaks key psychological support triggering market-wide selloff.",
            "Material adverse corporate announcement or sudden management divergence.",
        ]

        # Case A: Exit existing position if breakdown or severe deterioration
        # STRICT RULE: SELL signals apply ONLY to verified existing holdings. Short selling prohibited.
        if existing_holding_qty > 0 and (is_breakdown or composite_score < self.CONVICTION_THRESHOLD_SELL):
            decision = "SELL"
            decision_reason = (
                f"EXIT HOLDING RECOMMENDATION: Demat position ({existing_holding_qty} shares) shows breakdown or deteriorating score "
                f"({composite_score:.1f} < {self.CONVICTION_THRESHOLD_SELL}). Current price ₹{current_price:,.2f} vs 50-EMA ₹{ema_50:,.2f}."
            )
            sell_type = "EXIT_EXISTING_HOLDING"

        # Case B: BUY Recommendation (Strict confluence: valid levels, score >= 70, tech >= 65, R:R >= 1.50)
        elif (
            levels_valid
            and composite_score >= self.CONVICTION_THRESHOLD_BUY
            and tech_score >= 65.0
            and not is_breakdown
            and len(conflicts) == 0
            and regime in ("BULLISH", "SIDEWAYS")
        ):
            decision = "BUY"
            vol_status = tech.get("volume_trend", "NORMAL")
            decision_reason = (
                f"High-conviction swing setup: CMP ₹{current_price:,.2f} holding above 50-EMA (₹{ema_50:,.2f}) with RSI {rsi_14:.1f} "
                f"and {vol_status.lower()} volume structure. Strict R:R of {rr_ratio:.2f}:1 (Target 1: ₹{target_1:,.2f}, Stop-Loss: ₹{stop_loss:,.2f}). "
                f"Composite Score: {composite_score:.1f}/100."
            )
            sell_type = "NOT_APPLICABLE"

        # Case C: HOLD if already holding and setup is constructive but not fresh entry
        elif existing_holding_qty > 0 and composite_score >= 45.0:
            decision = "HOLD"
            decision_reason = (
                f"HOLD DEMAT POSITION ({existing_holding_qty} shares): Composite score ({composite_score:.1f}/100) is constructive. "
                f"Trail stop-loss at ₹{stop_loss:,.2f} towards Target 1 (₹{target_1:,.2f})."
            )
            sell_type = "HOLD_EXISTING_HOLDING"

        # Case D: WAIT (Default disciplined posture)
        else:
            decision = "WAIT"
            sell_type = "NOT_APPLICABLE"
            if not levels_valid:
                decision_reason = f"WAIT: Invalid price levels or risk/reward profile (R:R {rr_ratio:.2f} < {self.MIN_RISK_REWARD_RATIO}:1 or non-viable levels)."
            elif len(conflicts) > 0:
                decision_reason = f"WAIT: Setup invalidated by conflicting factors: {'; '.join(conflicts)}"
            elif rr_ratio < self.MIN_RISK_REWARD_RATIO:
                decision_reason = f"WAIT: Inadequate Risk/Reward ratio ({rr_ratio:.2f}:1 < {self.MIN_RISK_REWARD_RATIO}:1 minimum threshold)."
            elif composite_score < self.CONVICTION_THRESHOLD_BUY:
                decision_reason = f"WAIT: Conviction score ({composite_score:.1f}/100) does not meet the strict {self.CONVICTION_THRESHOLD_BUY} threshold required for capital allocation."
            else:
                decision_reason = f"WAIT: Current structure does not offer an asymmetric risk/reward entry at ₹{current_price:,.2f}."

        # Setup categorization: Actionable vs Research Candidate
        # Delayed prices or 1-share total debit > ₹500 cap (incl. statutory charges) are NEVER actionable BUY setups
        from decimal import Decimal
        from app.core.research.position_calculator import PositionSizingEngine, MAX_CAPITAL_CAP_INR

        price_d = Decimal(str(current_price))
        min_charges = PositionSizingEngine._compute_statutory_charges(price_d, is_buy=True)["total_charges"]
        affordable_under_500 = (price_d + min_charges) <= MAX_CAPITAL_CAP_INR
        is_actionable = bool(
            is_live
            and (
                (decision == "BUY" and affordable_under_500)
                or (decision == "SELL" and existing_holding_qty > 0)
            )
        )
        setup_type = "ACTIONABLE_SETUP" if is_actionable else "RESEARCH_CANDIDATE"

        return {
            "symbol": clean_sym,
            "company_name": research_data.get("company_name", clean_sym),
            "decision": decision,
            "decision_reason": decision_reason,
            "sell_type": sell_type,
            "composite_score": composite_score,
            "technical_score": tech_score,
            "fundamental_score": fund_score,
            "market_price": current_price,
            "current_price": current_price,
            "price_source": data_source,
            "data_quality": data_quality,
            "is_live_price": is_live,
            "setup_type": setup_type,
            "is_actionable": is_actionable,
            "exchange_timestamp": exchange_ts,
            "price_timestamp_utc": now_iso,
            "suggested_entry_range": [entry_low, entry_high],
            "suggested_entry_price": current_price,
            "stop_loss": stop_loss,
            "risk_amount_per_share": risk_amount,
            "risk_percent": risk_pct,
            "target_1": target_1,
            "target_2": target_2,
            "expected_holding_period": "5 to 15 trading days (CNC Delivery Swing)",
            "risk_reward_ratio": rr_ratio,
            "technical_reasoning": technical_reasoning,
            "fundamental_reasoning": fundamental_reasoning,
            "news_and_event_reasoning": news_reasoning,
            "market_regime": regime,
            "conflicting_indicators": conflicts,
            "key_risks": [
                f"Price volatility exceeding historical ATR of ₹{atr:,.2f}.",
                "Broader index pullback dragging down sector peers.",
                "Earnings announcement risk or unforeseen corporate development.",
            ],
            "invalidating_conditions": invalidating_conditions,
            "recommendation_expiry_date": expiry_date,
            "retrieved_at_utc": now_iso,
        }

    def scan_opportunities(
        self,
        universe: Optional[List[Dict[str, str]]] = None,
        max_candidates: int = 15,
    ) -> Dict[str, Any]:
        """Scan eligible universe and return ranked opportunities and recommendations."""
        now_iso = datetime.now(timezone.utc).isoformat()
        market_intel = market_intelligence_engine.get_market_intelligence()

        # Check real Groww holdings map so SELL decisions only apply to actual Demat holdings
        holdings_map: Dict[str, int] = {}
        try:
            from app.core.broker.groww_service import groww_service
            holdings_resp = groww_service.get_holdings()
            if holdings_resp.get("status") == "SUCCESS":
                for h in holdings_resp.get("holdings", []):
                    sym_clean = str(h.get("symbol") or h.get("trading_symbol") or "").upper().replace(".NS", "")
                    holdings_map[sym_clean] = int(h.get("quantity", 0))
        except Exception as h_err:
            logger.debug("Could not retrieve Groww holdings for scan: %s", h_err)

        if universe is None:
            # Curate universe: 25 liquid large caps + 5 top small/mid caps
            nifty_stocks = get_nifty50_symbols()[:25]
            smallcap = get_smallcap_watchlist()[:5]
            universe = nifty_stocks + smallcap

        evaluated_candidates = []
        buy_recommendations = []
        sell_recommendations = []
        wait_count = 0

        for stock in universe:
            sym = stock["symbol"]
            sym_bare = sym.upper().replace(".NS", "")
            held_qty = holdings_map.get(sym_bare, 0)
            try:
                research = stock_research_engine.research_stock(sym)
                decision = self.evaluate_stock(
                    sym,
                    research_data=research,
                    market_intel=market_intel,
                    existing_holding_qty=held_qty,
                )
                evaluated_candidates.append(decision)

                if decision["decision"] == "BUY" and decision.get("is_actionable", False):
                    buy_recommendations.append(decision)
                elif decision["decision"] == "SELL" and decision.get("is_actionable", False):
                    sell_recommendations.append(decision)
                else:
                    wait_count += 1
            except Exception as e:
                logger.warning("Error evaluating stock %s during opportunity scan: %s", sym, e)
                continue

        # Exclude invalid/zero-price/stale candidates from qualified rankings
        valid_candidates = [
            c for c in evaluated_candidates
            if c.get("current_price") is not None
            and isinstance(c.get("current_price"), (int, float))
            and c.get("current_price", 0) > 0
            and c.get("data_quality") not in ("DATA_UNAVAILABLE", "INSUFFICIENT_DATA", "STALE_DATA", "SYNTHETIC_FALLBACK_REJECTED")
        ]

        # Rank valid candidates by composite evidence score
        valid_candidates.sort(key=lambda x: x.get("composite_score", 0), reverse=True)
        buy_recommendations.sort(key=lambda x: x.get("composite_score", 0), reverse=True)

        top_opportunities = buy_recommendations[:max_candidates] if buy_recommendations else valid_candidates[:max_candidates]
        has_actionable_setup = len(buy_recommendations) > 0

        return {
            "scanned_at_utc": now_iso,
            "total_stocks_scanned": len(evaluated_candidates),
            "market_regime": market_intel.get("regime", "UNCERTAIN"),
            "has_actionable_setup_today": has_actionable_setup,
            "buy_opportunities_count": len(buy_recommendations),
            "sell_alerts_count": len(sell_recommendations),
            "wait_count": wait_count,
            "top_opportunities": top_opportunities,
            "all_evaluated_candidates": evaluated_candidates[:30],
        }

    def scan_universe(
        self,
        universe: Optional[List[Dict[str, str]]] = None,
        max_candidates: int = 15,
    ) -> List[Dict[str, Any]]:
        """Convenience method returning flat list of all evaluated candidate decisions."""
        res = self.scan_opportunities(universe=universe, max_candidates=max_candidates)
        return res.get("all_evaluated_candidates", [])

    @staticmethod
    def _build_wait_decision(
        symbol: str,
        company_name: str,
        current_price: Optional[float],
        reason: str,
        invalidating_conditions: List[str],
        now_iso: str,
        price_source: str = "YFINANCE",
        data_quality: str = "DATA_UNAVAILABLE",
    ) -> Dict[str, Any]:
        """Utility to construct a safe, well-structured WAIT recommendation."""
        price_val = current_price if (current_price is not None and isinstance(current_price, (int, float)) and current_price > 0) else None
        return {
            "symbol": symbol,
            "company_name": company_name,
            "decision": "WAIT",
            "decision_reason": reason,
            "sell_type": "NOT_APPLICABLE",
            "composite_score": 0.0,
            "technical_score": 0.0,
            "fundamental_score": 0.0,
            "market_price": price_val,
            "current_price": price_val,
            "price_source": price_source,
            "data_quality": data_quality if price_val is None else "DELAYED_RESEARCH_ONLY",
            "is_live_price": False,
            "setup_type": "RESEARCH_CANDIDATE",
            "is_actionable": False,
            "exchange_timestamp": None,
            "price_timestamp_utc": now_iso,
            "suggested_entry_range": [price_val, price_val] if price_val else None,
            "suggested_entry_price": price_val,
            "stop_loss": None,
            "risk_amount_per_share": None,
            "risk_percent": None,
            "target_1": None,
            "target_2": None,
            "expected_holding_period": "None (No Action)",
            "risk_reward_ratio": None,
            "technical_reasoning": "No valid technical setup or market price unavailable.",
            "fundamental_reasoning": "Fundamentals could not be verified or data incomplete.",
            "news_and_event_reasoning": "No material positive catalyst.",
            "market_regime": "UNCERTAIN",
            "conflicting_indicators": ["Data unavailable or unverified."],
            "key_risks": ["Trading on unverified or missing price is prohibited."],
            "invalidating_conditions": invalidating_conditions,
            "recommendation_expiry_date": now_iso[:10],
            "retrieved_at_utc": now_iso,
        }


decision_engine = DecisionEngine()
