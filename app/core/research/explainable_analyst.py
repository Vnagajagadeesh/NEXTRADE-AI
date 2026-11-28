"""NEXTRADE AI - Explainable Research Analyst Layer.

Converts validated deterministic market data into structured, beginner-friendly
research explanations:
- Classification: BULLISH | BEARISH | NEUTRAL | INSUFFICIENT DATA (never forces BUY/SELL)
- Strict separation between deterministic quantitative facts and optional AI narrative
- Automatic deterministic fallback if any external AI narrator fails or attempts hallucination
"""

from typing import Any, Callable, Dict, List, Optional
import logging
import re

logger = logging.getLogger(__name__)

VALID_CLASSIFICATIONS = ("BULLISH", "BEARISH", "NEUTRAL", "INSUFFICIENT DATA")


class ExplainableResearchAnalyst:
    """Produces transparent, evidence-backed NSE stock research explanations."""

    @classmethod
    def analyze(
        cls,
        research_data: Dict[str, Any],
        market_intel: Optional[Dict[str, Any]] = None,
        ai_narrator: Optional[Callable[[Dict[str, Any]], str]] = None,
    ) -> Dict[str, Any]:
        """Generate an explainable research assessment from validated StockResearchEngine output."""
        if not research_data or research_data.get("status") in ("INSUFFICIENT_DATA", "DATA_UNAVAILABLE"):
            err = (research_data or {}).get("error", "Market data is unavailable, stale, or insufficient.")
            return {
                "symbol": (research_data or {}).get("symbol", "UNKNOWN"),
                "classification": "INSUFFICIENT DATA",
                "is_data_reliable": False,
                "data_quality_note": f"UNRELIABLE / UNAVAILABLE: {err}",
                "what_is_happening": "Market data could not be verified for this symbol.",
                "why_attracting_attention": "Not applicable — insufficient verified market data.",
                "bullish_evidence": [],
                "bearish_evidence": [],
                "main_risks": ["Missing, stale, or unverified price history prevents quantitative analysis."],
                "invalidation_conditions": ["Await fresh, verified market data before forming any view."],
                "missing_inputs": ["Verified OHLCV price history"],
                "analysis_mode": "DETERMINISTIC_QUANTITATIVE",
                "ai_fallback_used": False,
                "narrative_summary": f"Insufficient verified market data ({err}). No conclusion can be drawn.",
            }

        sym = research_data.get("symbol", "UNKNOWN")
        cmp_val = research_data.get("current_price") or research_data.get("market_price")
        if cmp_val is None or not isinstance(cmp_val, (int, float)) or cmp_val <= 0 or research_data.get("is_stale"):
            return cls.analyze({"symbol": sym, "status": "DATA_UNAVAILABLE", "error": "Missing, zero, or stale price."})

        tech = research_data.get("technical_analysis") or {}
        fund = research_data.get("fundamental_analysis") or {}
        is_live = bool(research_data.get("is_live_price", False))
        data_source = research_data.get("price_source") or research_data.get("data_source", "yfinance")
        regime = (market_intel or {}).get("regime", "UNKNOWN")

        bullish_evidence: List[str] = []
        bearish_evidence: List[str] = []
        missing_inputs: List[str] = []
        main_risks: List[str] = []
        invalidation_conditions: List[str] = []

        ema_20 = tech.get("ema_20")
        ema_50 = tech.get("ema_50")
        rsi_14 = tech.get("rsi_14")
        macd_hist = tech.get("macd_histogram")
        atr_pct = tech.get("atr_percent") or tech.get("atr_pct")
        rvol = tech.get("relative_volume")
        s1 = tech.get("support_1") or (tech.get("support_levels") or [None])[0]
        r1 = tech.get("resistance_1") or (tech.get("resistance_levels") or [None])[0]
        chg_pct = tech.get("daily_change_pct", 0.0)

        # Deterministic Evidence Gathering
        if ema_20 is not None and ema_50 is not None:
            if cmp_val > ema_20 > ema_50:
                bullish_evidence.append(f"Price (₹{cmp_val:,.2f}) is above both 20-EMA (₹{ema_20:,.2f}) and 50-EMA (₹{ema_50:,.2f}), showing an upward trend.")
            elif cmp_val < ema_20 < ema_50:
                bearish_evidence.append(f"Price (₹{cmp_val:,.2f}) is below both 20-EMA (₹{ema_20:,.2f}) and 50-EMA (₹{ema_50:,.2f}), showing a downward trend.")
            elif cmp_val > ema_50:
                bullish_evidence.append(f"Price holds above the 50-EMA (₹{ema_50:,.2f}), supporting medium-term structure.")
            else:
                bearish_evidence.append(f"Price trades below the 50-EMA (₹{ema_50:,.2f}), indicating medium-term weakness.")
        else:
            missing_inputs.append("EMA 20 / EMA 50")

        if rsi_14 is not None:
            if rsi_14 >= 70:
                bearish_evidence.append(f"RSI(14) is overbought at {rsi_14:.1f} (>= 70), raising pullback risk.")
            elif rsi_14 <= 30:
                bullish_evidence.append(f"RSI(14) is oversold at {rsi_14:.1f} (<= 30); watch for stabilization.")
            elif rsi_14 >= 52:
                bullish_evidence.append(f"RSI(14) shows positive momentum at {rsi_14:.1f}.")
            elif rsi_14 <= 48:
                bearish_evidence.append(f"RSI(14) shows soft momentum at {rsi_14:.1f}.")
        else:
            missing_inputs.append("RSI (14)")

        if macd_hist is not None:
            if macd_hist > 0:
                bullish_evidence.append(f"MACD histogram is positive ({macd_hist:+.2f}), confirming upward momentum.")
            elif macd_hist < 0:
                bearish_evidence.append(f"MACD histogram is negative ({macd_hist:+.2f}), indicating downward momentum.")
        else:
            missing_inputs.append("MACD")

        if rvol is not None:
            if rvol >= 1.5 and chg_pct > 0:
                bullish_evidence.append(f"Above-average volume ({rvol:.2f}x) accompanied a positive move ({chg_pct:+.2f}%).")
            elif rvol >= 1.5 and chg_pct < 0:
                bearish_evidence.append(f"Elevated volume ({rvol:.2f}x) occurred on a down day ({chg_pct:+.2f}%), suggesting distribution.")

        if fund.get("pe_ratio") is None and fund.get("roe_percent") is None and fund.get("roe") is None:
            missing_inputs.append("Fundamental ratios (P/E, ROE)")

        if regime == "BULLISH":
            bullish_evidence.append("Broader NIFTY 50 market regime is BULLISH.")
        elif regime == "BEARISH":
            bearish_evidence.append("Broader NIFTY 50 market regime is BEARISH (macro headwind).")

        # Classification (strictly quantitative balance, never forces BUY/SELL)
        if len(bullish_evidence) >= len(bearish_evidence) + 2 and len(bullish_evidence) >= 2:
            classification = "BULLISH"
        elif len(bearish_evidence) >= len(bullish_evidence) + 2 and len(bearish_evidence) >= 2:
            classification = "BEARISH"
        else:
            classification = "NEUTRAL"

        # Risks & Invalidation
        if not is_live:
            main_risks.append(f"Data from {data_source} is DELAYED/RESEARCH ONLY; live Groww execution prices may differ.")
        if atr_pct and atr_pct > 2.5:
            main_risks.append(f"Elevated daily volatility (ATR {atr_pct:.2f}%), increasing stop-loss risk.")
        if missing_inputs:
            main_risks.append(f"Incomplete inputs ({', '.join(missing_inputs)}); verify before any manual decision.")
        if not main_risks:
            main_risks.append("Standard equity market risk and unexpected corporate/macro news.")

        if s1:
            invalidation_conditions.append(f"Bullish view weakens on a daily close below support S1 (₹{s1:,.2f}).")
        if r1:
            invalidation_conditions.append(f"Bearish pressure eases if price breaks above resistance R1 (₹{r1:,.2f}).")
        if ema_50:
            invalidation_conditions.append(f"Trend reassessment triggered if price crosses 50-EMA (₹{ema_50:,.2f}).")

        attention_reasons = []
        if rvol and rvol >= 1.5:
            attention_reasons.append(f"elevated volume ({rvol:.2f}x)")
        if abs(chg_pct) >= 2.0:
            attention_reasons.append(f"notable price move ({chg_pct:+.2f}%)")
        why_attention = (
            f"Showing {', '.join(attention_reasons)}."
            if attention_reasons
            else "Routine universe tracking; no unusual volume or price shock detected."
        )

        what_is_happening = (
            f"{sym.replace('.NS', '')} is trading at ₹{cmp_val:,.2f} ({chg_pct:+.2f}%) with a {classification} "
            f"research profile ({len(bullish_evidence)} bullish vs {len(bearish_evidence)} bearish signals)."
        )

        analysis_mode = "DETERMINISTIC_QUANTITATIVE"
        ai_fallback_used = False
        narrative_summary = what_is_happening

        if ai_narrator is not None:
            try:
                candidate_text = ai_narrator({
                    "symbol": sym,
                    "current_price": cmp_val,
                    "classification": classification,
                    "bullish_evidence": bullish_evidence,
                    "bearish_evidence": bearish_evidence,
                    "is_live_price": is_live,
                })
                # Safeguard: reject AI narrative if it invents BUY/SELL orders or confidence %
                if (
                    not candidate_text
                    or not isinstance(candidate_text, str)
                    or re.search(r"\b(EXECUTE BUY|STRONG BUY|GUARANTEED|100% CONFIDENCE)\b", candidate_text, re.IGNORECASE)
                ):
                    raise ValueError("AI narrator failed safety/hallucination validation.")
                narrative_summary = candidate_text.strip()
                analysis_mode = "AI_ASSISTED_NARRATIVE"
            except Exception as exc:
                logger.warning("AI narrator unavailable or rejected (%s); using deterministic fallback.", exc)
                analysis_mode = "DETERMINISTIC_PYTHON_FALLBACK"
                ai_fallback_used = True

        return {
            "symbol": sym,
            "classification": classification,
            "is_data_reliable": True,
            "data_quality_note": f"{'LIVE' if is_live else 'DELAYED/RESEARCH ONLY'} via {data_source}",
            "what_is_happening": what_is_happening,
            "why_attracting_attention": why_attention,
            "bullish_evidence": bullish_evidence,
            "bearish_evidence": bearish_evidence,
            "main_risks": main_risks,
            "invalidation_conditions": invalidation_conditions,
            "missing_inputs": missing_inputs,
            "analysis_mode": analysis_mode,
            "ai_fallback_used": ai_fallback_used,
            "narrative_summary": narrative_summary,
        }
