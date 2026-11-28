"""NEXTRADE AI - Stock Discovery, Ranking, Breakout, Event Calendar, Relative Strength & Opportunity Engine (Phases 36–41).

Unified quantitative research discovery layer:
- Phase 36: Multi-category NSE stock screener with pass/fail explanations
- Phase 37: Deterministic multi-factor ranking (technical, fundamental, sector, overall)
- Phase 38: Breakout & momentum intelligence with false-breakout risk & invalidation
- Phase 39: Earnings & corporate event calendar (announced vs estimated, deduplicated)
- Phase 40: Stock-vs-market (NIFTY 50) and sector relative strength comparison
- Phase 41: Unified research opportunity intelligence (research priority, never auto-BUY)
"""

from datetime import datetime, timezone
import hashlib
import re
from typing import Any, Dict, List, Optional

from app.core.research.explainable_analyst import ExplainableResearchAnalyst
from app.core.research.portfolio_intelligence import PortfolioIntelligenceEngine

NSE_SYMBOL_RE = re.compile(r"^[A-Z0-9&-]{1,20}\.NS$")


class StockDiscoveryEngine:
    """Deterministic NSE stock discovery, ranking, breakout, event, and opportunity engine."""

    # ── Phase 36: Advanced NSE Stock Screener ───────────────────────────────────
    @staticmethod
    def screen_stock(
        research: Dict[str, Any],
        sector_strength: Optional[str] = None,
        criteria: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Screen a single StockResearchEngine result and explain every pass/fail filter."""
        sym = str((research or {}).get("symbol", "")).strip().upper()
        if not NSE_SYMBOL_RE.match(sym):
            return {
                "symbol": sym or "UNKNOWN",
                "category": "Insufficient-data stocks",
                "passed": False,
                "filter_explanations": [f"FAIL: Invalid NSE symbol mapping '{sym}'."],
                "is_buy_signal": False,
            }

        cmp_val = research.get("current_price") or research.get("market_price")
        if (
            research.get("status") in ("INSUFFICIENT_DATA", "DATA_UNAVAILABLE")
            or research.get("is_stale", False)
            or cmp_val is None
            or not isinstance(cmp_val, (int, float))
            or cmp_val <= 0
        ):
            return {
                "symbol": sym,
                "category": "Insufficient-data stocks",
                "passed": False,
                "filter_explanations": ["FAIL: Missing, zero, or stale market price."],
                "is_buy_signal": False,
            }

        tech = research.get("technical_analysis") or {}
        fund = research.get("fundamental_analysis") or {}
        cfg = criteria or {}
        min_rsi = cfg.get("min_rsi", 45.0)
        max_rsi = cfg.get("max_rsi", 70.0)
        min_rvol = cfg.get("min_relative_volume", 1.2)

        ema_20 = tech.get("ema_20")
        ema_50 = tech.get("ema_50")
        rsi = tech.get("rsi_14")
        macd_hist = tech.get("macd_histogram")
        atr_pct = tech.get("atr_pct") or tech.get("atr_percent") or 0.0
        rvol = tech.get("relative_volume") or 1.0
        is_breakout = bool(tech.get("is_breakout", False))
        is_breakdown = bool(tech.get("is_breakdown", False))
        fund_class = fund.get("classification", "Insufficient Data")

        explanations: List[str] = []
        trend_ok = bool(ema_20 and ema_50 and cmp_val > ema_20 > ema_50)
        explanations.append(
            f"{'PASS' if trend_ok else 'FAIL'}: Trend alignment (CMP ₹{cmp_val:,.2f} vs EMA20/EMA50)."
        )
        rsi_ok = bool(rsi is not None and min_rsi <= rsi <= max_rsi)
        explanations.append(
            f"{'PASS' if rsi_ok else 'FAIL'}: RSI(14)={rsi if rsi is not None else 'N/A'} within [{min_rsi}, {max_rsi}]."
        )
        macd_ok = bool(macd_hist is not None and macd_hist > 0)
        explanations.append(
            f"{'PASS' if macd_ok else 'FAIL'}: MACD histogram ({macd_hist if macd_hist is not None else 'N/A'} > 0)."
        )
        vol_ok = bool(rvol >= min_rvol)
        explanations.append(f"{'PASS' if vol_ok else 'FAIL'}: Relative volume ({rvol:.2f}x >= {min_rvol}x).")
        if sector_strength:
            explanations.append(f"INFO: Sector classification = {sector_strength}.")

        # Assign screening category (never BUY)
        if is_breakdown or (ema_50 and cmp_val < ema_50 and (macd_hist or 0) < 0):
            category = "Weakening stocks"
        elif atr_pct >= 2.8:
            category = "High-volatility stocks"
        elif is_breakout and vol_ok:
            category = "Breakout candidates"
        elif trend_ok and rsi_ok and macd_ok:
            category = "Momentum stocks"
        elif ema_50 and cmp_val > ema_50:
            category = "Trend-following stocks"
        elif fund_class == "Fundamentally Strong":
            category = "Fundamentally strong stocks"
        else:
            category = "Trend-following stocks" if (tech.get("technical_score", 0) >= 55) else "Weakening stocks"

        passed = trend_ok and rsi_ok and (macd_ok or fund_class == "Fundamentally Strong")
        return {
            "symbol": sym,
            "category": category,
            "passed": passed,
            "current_price": cmp_val,
            "is_live_price": bool(research.get("is_live_price", False)),
            "filter_explanations": explanations,
            "is_buy_signal": False,  # Screener never emits BUY
        }

    @classmethod
    def screen_universe(
        cls,
        research_items: List[Dict[str, Any]],
        category_filter: Optional[str] = None,
        criteria: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        """Screen a list of StockResearchEngine outputs, excluding invalid items unless requested."""
        screened = [cls.screen_stock(item, criteria=criteria) for item in research_items]
        if category_filter:
            return [s for s in screened if s["category"].lower() == category_filter.lower()]
        return screened

    # ── Phase 37: Intelligent Stock Ranking Engine ──────────────────────────────
    @staticmethod
    def rank_stocks(
        research_items: List[Dict[str, Any]],
        sector_scores_map: Optional[Dict[str, float]] = None,
    ) -> Dict[str, Any]:
        """Produce deterministic, explainable rankings across 4 research dimensions."""
        ranked_entries: List[Dict[str, Any]] = []
        sector_map = sector_scores_map or {}

        for res in research_items:
            sym = res.get("symbol", "UNKNOWN")
            cmp_val = res.get("current_price") or res.get("market_price")
            if (
                res.get("status") in ("INSUFFICIENT_DATA", "DATA_UNAVAILABLE")
                or res.get("is_stale", False)
                or not cmp_val
                or cmp_val <= 0
            ):
                continue  # Missing/unreliable data never receives positive ranking

            tech = res.get("technical_analysis") or {}
            fund = res.get("fundamental_analysis") or {}
            sector = res.get("sector", "Unclassified")
            is_live = bool(res.get("is_live_price", False))

            tech_score = float(tech.get("technical_score") or 0.0)
            # Missing fundamentals must NOT get default 50 positive points
            fund_class = fund.get("classification", "Insufficient Data")
            fund_score = 0.0 if fund_class == "Insufficient Data" else float(fund.get("fundamental_score") or 0.0)

            sec_ret = sector_map.get(sector)
            sector_score = round(max(0.0, min(100.0, 50.0 + (sec_ret * 5.0))), 1) if sec_ret is not None else 0.0

            atr_pct = float(tech.get("atr_pct") or tech.get("atr_percent") or 1.5)
            vol_penalty = round(max(0.0, (atr_pct - 2.5) * 5.0), 1)
            reliability_penalty = 0.0 if is_live else 5.0  # Delayed feed disclosure penalty

            overall = round(
                max(0.0, min(100.0, (tech_score * 0.45) + (fund_score * 0.35) + (sector_score * 0.20) - vol_penalty - reliability_penalty)),
                1,
            )

            ranked_entries.append({
                "symbol": sym,
                "technical_strength": tech_score,
                "fundamental_quality": fund_score,
                "sector_momentum": sector_score,
                "overall_research_quality": overall,
                "score_contributions": {
                    "technical_weighted": round(tech_score * 0.45, 2),
                    "fundamental_weighted": round(fund_score * 0.35, 2),
                    "sector_weighted": round(sector_score * 0.20, 2),
                    "volatility_penalty": -vol_penalty,
                    "delayed_data_penalty": -reliability_penalty,
                },
                "is_live_price": is_live,
                "disclaimer": "Research priority only — not guaranteed returns or a BUY recommendation.",
            })

        return {
            "technical_ranking": sorted(ranked_entries, key=lambda x: x["technical_strength"], reverse=True),
            "fundamental_ranking": sorted(ranked_entries, key=lambda x: x["fundamental_quality"], reverse=True),
            "sector_momentum_ranking": sorted(ranked_entries, key=lambda x: x["sector_momentum"], reverse=True),
            "overall_ranking": sorted(ranked_entries, key=lambda x: x["overall_research_quality"], reverse=True),
            "disclaimer": "Rankings represent deterministic research priority only, not guaranteed returns.",
        }

    # ── Phase 38: Breakout and Momentum Intelligence ────────────────────────────
    @staticmethod
    def analyze_breakout(research: Dict[str, Any]) -> Dict[str, Any]:
        """Classify breakout/breakdown conditions with false-breakout risk & invalidation."""
        sym = research.get("symbol", "UNKNOWN")
        cmp_val = research.get("current_price") or research.get("market_price")
        if (
            research.get("status") in ("INSUFFICIENT_DATA", "DATA_UNAVAILABLE")
            or research.get("is_stale", False)
            or not cmp_val
            or cmp_val <= 0
        ):
            return {
                "symbol": sym,
                "classification": "Insufficient Data",
                "actionable_alert_allowed": False,
                "invalidation_conditions": ["Verified historical bars required."],
                "risk_explanation": "Cannot evaluate breakout without verified price history.",
            }

        tech = research.get("technical_analysis") or {}
        is_live = bool(research.get("is_live_price", False))
        is_bo = bool(tech.get("is_breakout", False))
        is_bd = bool(tech.get("is_breakdown", False))
        rvol = float(tech.get("relative_volume") or 1.0)
        rsi = float(tech.get("rsi_14") or 50.0)
        ema_20 = tech.get("ema_20")
        ema_50 = tech.get("ema_50")
        s1 = (tech.get("support_levels") or [None])[0]
        r1 = (tech.get("resistance_levels") or [None])[0]

        invalidation: List[str] = []
        if s1:
            invalidation.append(f"Invalidated on daily close below support ₹{s1:,.2f}.")
        if ema_20:
            invalidation.append(f"Momentum weakens below 20-EMA (₹{ema_20:,.2f}).")

        if is_bd:
            classification = "Potential Breakdown"
            risk_note = "Downside breakdown risk; watch for accelerated selling if volume expands."
        elif is_bo and rvol >= 1.5 and rsi < 70:
            classification = "Confirmed Historical Breakout"
            risk_note = "Confirmed on historical bar; delayed feed cannot trigger live execution alerts."
        elif is_bo and (rvol < 1.2 or rsi >= 72):
            classification = "Weak Breakout"
            risk_note = "High false-breakout risk due to thin volume or overbought RSI."
        elif r1 and cmp_val >= (r1 * 0.985) and ema_50 and cmp_val > ema_50:
            classification = "Potential Breakout"
            risk_note = "Approaching resistance; await confirmed volume expansion."
        else:
            classification = "No Valid Setup"
            risk_note = "Price is neither breaking out nor breaking down cleanly."

        return {
            "symbol": sym,
            "classification": classification,
            "actionable_alert_allowed": is_live and classification == "Confirmed Historical Breakout",
            "relative_volume": rvol,
            "rsi_14": rsi,
            "invalidation_conditions": invalidation or ["Price structure reversal."],
            "risk_explanation": risk_note,
        }

    # ── Phase 39: Earnings and Corporate Event Calendar ─────────────────────────
    @staticmethod
    def collect_corporate_events(research_items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Aggregate and deduplicate announced/estimated corporate events without inventing dates."""
        seen = set()
        events: List[Dict[str, Any]] = []

        for res in research_items:
            sym = res.get("symbol", "UNKNOWN")
            news_obj = res.get("news_and_events") or {}

            earn_dt = news_obj.get("earnings_calendar_date")
            if earn_dt:
                key = hashlib.sha256(f"{sym}:EARNINGS:{earn_dt}".encode()).hexdigest()[:16]
                if key not in seen:
                    seen.add(key)
                    events.append({
                        "symbol": sym,
                        "event_type": "QUARTERLY_EARNINGS",
                        "event_date": str(earn_dt),
                        "date_status": "ESTIMATED_OR_SCHEDULED",
                        "source": news_obj.get("data_source", "YFINANCE_COMPANY_NEWS"),
                        "url": "",
                        "published_at_utc": news_obj.get("retrieved_at_utc"),
                        "note": "No price direction predicted; monitor volatility around announcement.",
                    })

            ex_div = news_obj.get("ex_dividend_date")
            if ex_div:
                key = hashlib.sha256(f"{sym}:DIV:{ex_div}".encode()).hexdigest()[:16]
                if key not in seen:
                    seen.add(key)
                    events.append({
                        "symbol": sym,
                        "event_type": "EX_DIVIDEND",
                        "event_date": str(ex_div),
                        "date_status": "ANNOUNCED",
                        "source": news_obj.get("data_source", "YFINANCE_COMPANY_NEWS"),
                        "url": "",
                        "published_at_utc": news_obj.get("retrieved_at_utc"),
                        "note": "Ex-dividend price adjustment occurs on exchange.",
                    })

            for h in news_obj.get("recent_headlines") or []:
                title = (h.get("title") or "").strip()
                if not title:
                    continue
                key = hashlib.sha256(f"{sym}:NEWS:{title.lower()}".encode()).hexdigest()[:16]
                if key in seen:
                    continue
                seen.add(key)
                events.append({
                    "symbol": sym,
                    "event_type": h.get("category", "GENERAL_NEWS"),
                    "event_date": h.get("published_at_utc") or "DATE_UNAVAILABLE",
                    "date_status": h.get("confirmation_status", "MEDIA_REPORT_OR_WIRE"),
                    "title": title,
                    "source": h.get("publisher", "News Wire"),
                    "url": h.get("url", ""),
                    "published_at_utc": h.get("published_at_utc"),
                    "note": h.get("market_relevance", "Verify official NSE filing."),
                })

        return events

    # ── Phase 40: Advanced Relative Strength & Market Comparison ────────────────
    @staticmethod
    def compare_relative_strength(
        symbol: str,
        stock_return_pct: Optional[float],
        nifty_return_pct: Optional[float],
        sector_return_pct: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Compare a stock's return over a consistent window against NIFTY 50 & sector."""
        if stock_return_pct is None or nifty_return_pct is None:
            return {
                "symbol": symbol,
                "classification": "Insufficient Data",
                "alpha_vs_nifty_pct": None,
                "alpha_vs_sector_pct": None,
            }

        alpha_nifty = round(stock_return_pct - nifty_return_pct, 2)
        alpha_sector = round(stock_return_pct - sector_return_pct, 2) if sector_return_pct is not None else None

        if alpha_nifty >= 5.0 and (alpha_sector is None or alpha_sector >= 0):
            cls_label = "Market Leader"
        elif alpha_nifty >= 1.5:
            cls_label = "Improving Relative Strength"
        elif -1.5 < alpha_nifty < 1.5:
            cls_label = "Market Performer"
        elif alpha_nifty <= -5.0:
            cls_label = "Weak Relative Structure"
        else:
            cls_label = "Underperformer"

        return {
            "symbol": symbol,
            "classification": cls_label,
            "stock_return_pct": round(stock_return_pct, 2),
            "nifty_return_pct": round(nifty_return_pct, 2),
            "alpha_vs_nifty_pct": alpha_nifty,
            "alpha_vs_sector_pct": alpha_sector,
        }

    # ── Phase 41: Unified Research Opportunity Intelligence ─────────────────────
    @classmethod
    def build_research_opportunities(
        cls,
        research_items: List[Dict[str, Any]],
        market_intel: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        """Unify screener, explainable analysis, breakout, risk, and governance into research priorities."""
        sector_map = {
            s.get("sector"): s.get("average_return_20d")
            for s in ((market_intel or {}).get("sector_rankings") or [])
            if s.get("sector") and s.get("average_return_20d") is not None
        }
        rankings = cls.rank_stocks(research_items, sector_scores_map=sector_map)
        score_by_sym = {r["symbol"]: r for r in rankings["overall_ranking"]}
        opportunities: List[Dict[str, Any]] = []

        for res in research_items:
            sym = res.get("symbol", "UNKNOWN")
            exp = ExplainableResearchAnalyst.analyze(res, market_intel=market_intel)
            if exp["classification"] == "INSUFFICIENT DATA":
                opportunities.append({
                    "symbol": sym,
                    "research_priority": "Insufficient Data",
                    "supporting_evidence": [],
                    "contradictory_evidence": [],
                    "data_quality": res.get("data_quality", "DATA_UNAVAILABLE"),
                    "main_risks": exp["main_risks"],
                    "invalidation_conditions": exp["invalidation_conditions"],
                    "research_timestamp": res.get("retrieved_at_utc") or datetime.now(timezone.utc).isoformat(),
                    "is_actionable_buy": False,
                })
                continue

            tech = res.get("technical_analysis") or {}
            cmp_val = res.get("current_price") or res.get("market_price")
            s1 = (tech.get("support_levels") or [cmp_val * 0.96])[0]
            t1 = (tech.get("resistance_levels") or [cmp_val * 1.06])[0]
            risk = PortfolioIntelligenceEngine.evaluate_opportunity_risk(
                symbol=sym,
                entry_price=cmp_val,
                stop_loss=s1 if s1 < cmp_val else cmp_val * 0.96,
                target_1=t1 if t1 > cmp_val else cmp_val * 1.06,
                atr_pct=tech.get("atr_pct"),
            )
            overall = (score_by_sym.get(sym) or {}).get("overall_research_quality", 0.0)

            if risk["risk_grade"] == "HIGH" or exp["classification"] == "BEARISH":
                priority = "Avoid / High Risk"
            elif exp["classification"] == "BULLISH" and overall >= 65.0:
                priority = "High Research Priority"
            elif overall >= 50.0:
                priority = "Moderate Research Priority"
            else:
                priority = "Low Research Priority"

            opportunities.append({
                "symbol": sym,
                "research_priority": priority,
                "overall_research_score": overall,
                "supporting_evidence": exp["bullish_evidence"],
                "contradictory_evidence": exp["bearish_evidence"],
                "data_quality": res.get("data_quality", "DELAYED_RESEARCH_ONLY"),
                "main_risks": exp["main_risks"] + risk.get("risk_factors", []),
                "invalidation_conditions": exp["invalidation_conditions"],
                "research_timestamp": res.get("retrieved_at_utc") or datetime.now(timezone.utc).isoformat(),
                "is_actionable_buy": False,  # Priority never auto-converts to BUY
            })

        return opportunities
