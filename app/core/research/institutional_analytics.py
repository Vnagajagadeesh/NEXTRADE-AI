"""NEXTRADE AI - Institutional Research, Macro, Portfolio Allocation, Stress-Testing,
Price Action, Uncertainty & Comparison Engine (Phases 46–52).

All monetary sensitivity calculations use Decimal arithmetic.
Never fabricates order-book depth, live quotes, balances, or guaranteed profits.
"""

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import math
from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd


def _r2(val: Decimal) -> float:
    return float(val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


class InstitutionalAnalyticsEngine:
    """Unified quantitative research engine for Phases 46–52."""

    # ── Phase 46: Market Microstructure Intelligence ────────────────────────────
    @staticmethod
    def analyze_microstructure(
        df: Optional[pd.DataFrame],
        symbol: str,
        is_live: bool = False,
    ) -> Dict[str, Any]:
        """Analyze observable OHLCV microstructure without fabricating L2 order-book depth."""
        if df is None or df.empty or len(df) < 20 or "Close" not in df.columns:
            return {
                "symbol": symbol,
                "status": "INSUFFICIENT_DATA",
                "order_book_depth": "UNAVAILABLE (No L2 market-depth feed)",
                "bid_ask_spread": "UNAVAILABLE",
                "institutional_flow": "UNAVAILABLE",
                "abnormal_observations": ["Insufficient OHLCV history for microstructure analysis."],
            }

        close = df["Close"].dropna()
        open_s = df["Open"] if "Open" in df.columns else close
        high = df["High"] if "High" in df.columns else close
        low = df["Low"] if "Low" in df.columns else close
        vol = df["Volume"] if "Volume" in df.columns else pd.Series(dtype=float)

        # Price gaps: |Open_t - Close_{t-1}| / Close_{t-1}
        prev_close = close.shift(1)
        gaps_pct = ((open_s - prev_close).abs() / prev_close.replace(0, np.nan)) * 100.0
        latest_gap_pct = round(float(gaps_pct.iloc[-1]), 2) if not pd.isna(gaps_pct.iloc[-1]) else 0.0
        max_gap_20d = round(float(gaps_pct.tail(20).max()), 2) if not gaps_pct.tail(20).isna().all() else 0.0

        # Volatility expansion: 5-day true range mean vs 20-day true range mean
        tr = (high - low).abs()
        tr_5 = float(tr.tail(5).mean()) if len(tr) >= 5 else 0.0
        tr_20 = float(tr.tail(20).mean()) if len(tr) >= 20 else 0.0
        vol_expansion_ratio = round(tr_5 / tr_20, 2) if tr_20 > 0 else 1.0

        # Directional efficiency (net move / sum of absolute daily moves over 10 bars)
        diffs = close.diff().tail(10).dropna()
        net_move = abs(float(close.iloc[-1] - close.iloc[-min(11, len(close))]))
        sum_abs = float(diffs.abs().sum())
        consistency = round(net_move / sum_abs, 2) if sum_abs > 0 else 0.0

        avg_vol_20 = float(vol.tail(20).mean()) if not vol.empty else 0.0
        cur_vol = float(vol.iloc[-1]) if not vol.empty else 0.0
        rvol = round(cur_vol / avg_vol_20, 2) if avg_vol_20 > 0 else None

        abnormal: List[str] = []
        if latest_gap_pct >= 2.0:
            abnormal.append(f"Large opening gap observed ({latest_gap_pct:.2f}%).")
        if rvol is not None and rvol >= 2.0:
            abnormal.append(f"Abnormal volume spike ({rvol:.2f}x 20-day average).")
        if vol_expansion_ratio >= 1.5:
            abnormal.append(f"Short-term volatility expansion ({vol_expansion_ratio:.2f}x 20-day range).")

        liquidity_grade = (
            "UNAVAILABLE" if avg_vol_20 <= 0
            else ("HIGH" if avg_vol_20 >= 500000 else ("MODERATE" if avg_vol_20 >= 100000 else "THIN_LIQUIDITY"))
        )

        return {
            "symbol": symbol,
            "status": "SUCCESS",
            "data_classification": "LIVE" if is_live else "DELAYED_OR_EOD",
            "observed_metrics": {
                "latest_volume": int(cur_vol) if not vol.empty else None,
                "avg_volume_20d": int(avg_vol_20) if not vol.empty else None,
                "relative_volume": rvol,
                "latest_gap_pct": latest_gap_pct,
                "max_gap_20d_pct": max_gap_20d,
                "volatility_expansion_ratio": vol_expansion_ratio,
                "price_movement_consistency": consistency,
                "liquidity_grade": liquidity_grade,
            },
            "unavailable_depth_fields": {
                "order_book_depth": "UNAVAILABLE (No L2 market-depth feed)",
                "bid_ask_spread": "UNAVAILABLE",
                "institutional_flow": "UNAVAILABLE",
            },
            "abnormal_observations": abnormal,
            "distinction_note": "Observed OHLCV metrics only; order-book depth and institutional flows are unavailable.",
        }

    # ── Phase 47: Macroeconomic Intelligence ──────────────────────────────────
    @staticmethod
    def analyze_macro_context(macro_observations: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
        """Structure verified macroeconomic observations, separating facts from interpretation."""
        now_iso = datetime.now(timezone.utc).isoformat()
        if not macro_observations:
            return {
                "status": "NO_LIVE_MACRO_FEED",
                "observations": [],
                "missing_indicators": ["RBI Repo Rate", "CPI Inflation", "GDP Growth", "USD/INR", "Brent Crude"],
                "implication_note": "No verified external macro feed supplied; macro causality is not inferred.",
                "retrieved_at_utc": now_iso,
            }

        structured: List[Dict[str, Any]] = []
        for obs in macro_observations:
            structured.append({
                "topic": obs.get("topic", "MACRO"),
                "confirmed_fact": obs.get("fact", "Unavailable"),
                "source": obs.get("source", "UNSPECIFIED"),
                "published_at_utc": obs.get("published_at_utc", now_iso),
                "possible_nse_implication": obs.get("implication", "Potential sector sentiment impact; not deterministic causality."),
                "is_confirmed_fact": bool(obs.get("confirmed", True)),
            })
        return {
            "status": "SUCCESS",
            "observations": structured,
            "missing_indicators": [],
            "implication_note": "Interpretations reflect general market sensitivity, not guaranteed causal outcomes.",
            "retrieved_at_utc": now_iso,
        }

    # ── Phase 48: Advanced Portfolio Allocation Research ──────────────────────
    @staticmethod
    def analyze_portfolio_allocation(
        portfolio_intel: Dict[str, Any],
        price_histories: Optional[Dict[str, pd.Series]] = None,
    ) -> Dict[str, Any]:
        """Compute diversification, correlation, volatility, and drawdown exposure from verified holdings."""
        holdings = portfolio_intel.get("holdings") or []
        if not holdings:
            return {
                "status": "EMPTY_OR_UNVERIFIED_PORTFOLIO",
                "holdings_count": 0,
                "diversification_status": "UNAVAILABLE",
                "correlation_matrix": None,
                "portfolio_annualized_volatility_pct": None,
                "limitations": ["No verified Demat holdings available; balances are never fabricated."],
                "auto_rebalance_enabled": False,
            }

        n_pos = len(holdings)
        sectors = portfolio_intel.get("sector_allocation_pct") or {}
        hhi_alloc = sum(((h.get("allocation_pct") or 0.0) / 100.0) ** 2 for h in holdings if h.get("allocation_pct") is not None)
        div_status = "CONCENTRATED" if (n_pos < 3 or hhi_alloc > 0.40) else "MODERATELY_DIVERSIFIED"

        corr_dict = None
        port_vol_pct = None
        max_hist_dd_pct = None
        limitations = ["Historical correlation/volatility does not predict future returns; ₹500 first-trade cap unchanged."]

        if price_histories and len(price_histories) >= 2:
            norm_hist = {}
            for sym_k, ser in price_histories.items():
                s_copy = ser.copy()
                if isinstance(s_copy.index, pd.DatetimeIndex):
                    s_copy.index = s_copy.index.tz_localize(None).normalize() if s_copy.index.tz is not None else s_copy.index.normalize()
                norm_hist[sym_k] = s_copy
            aligned = pd.DataFrame(norm_hist).dropna()
            if len(aligned) >= 10:
                rets = aligned.pct_change().dropna()
                corr_dict = rets.corr().round(2).to_dict()
                # Equal-weight or allocation-weighted proxy volatility
                port_ret = rets.mean(axis=1)
                port_vol_pct = round(float(port_ret.std() * np.sqrt(252) * 100.0), 2)
                cum = (1 + port_ret).cumprod()
                dd = (cum / cum.cummax()) - 1.0
                max_hist_dd_pct = round(float(dd.min() * 100.0), 2)
            else:
                limitations.append("Insufficient overlapping historical bars (<10) for correlation.")
        else:
            limitations.append("Historical price series not supplied for cross-holding correlation.")

        return {
            "status": "SUCCESS",
            "holdings_count": n_pos,
            "sector_count": len(sectors),
            "diversification_status": div_status,
            "herfindahl_concentration_index": round(hhi_alloc, 3),
            "correlation_matrix": corr_dict,
            "portfolio_annualized_volatility_pct": port_vol_pct,
            "historical_max_drawdown_pct": max_hist_dd_pct,
            "limitations": limitations,
            "auto_rebalance_enabled": False,
        }

    # ── Phase 49: Scenario and Stress-Testing Engine ──────────────────────────
    @staticmethod
    def run_stress_scenarios(
        portfolio_intel: Dict[str, Any],
        custom_scenarios: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Run hypothetical downside sensitivity scenarios using Decimal arithmetic."""
        total_val = portfolio_intel.get("total_market_value")
        if total_val is None or total_val <= 0:
            return {
                "status": "UNAVAILABLE",
                "is_hypothetical": True,
                "scenarios": [],
                "reason": "Verified portfolio market value is unavailable; stress sensitivity cannot be computed.",
            }

        val_d = Decimal(str(total_val))
        scenarios = custom_scenarios or [
            {"name": "Market Decline (-10%)", "shock_pct": -10.0, "assumption": "Broad NIFTY 50 beta ~1.0 drawdown"},
            {"name": "Sector Weakness (-15%)", "shock_pct": -15.0, "assumption": "Concentrated sector selloff"},
            {"name": "Volatility / Gap Shock (-12%)", "shock_pct": -12.0, "assumption": "Overnight macro or earnings gap"},
            {"name": "Rate / Crude / FX Shock (-8%)", "shock_pct": -8.0, "assumption": "RBI rate hike, crude spike, or INR depreciation"},
        ]

        results: List[Dict[str, Any]] = []
        for sc in scenarios:
            shock_d = Decimal(str(sc["shock_pct"]))
            impact_d = (val_d * shock_d) / Decimal("100")
            stressed_d = max(Decimal("0.00"), val_d + impact_d)
            results.append({
                "scenario": sc["name"],
                "hypothetical_shock_pct": sc["shock_pct"],
                "estimated_pnl_impact_inr": _r2(impact_d),
                "stressed_portfolio_value_inr": _r2(stressed_d),
                "assumption": sc.get("assumption", "Hypothetical uniform shock"),
            })

        return {
            "status": "SUCCESS",
            "is_hypothetical": True,
            "baseline_market_value_inr": _r2(val_d),
            "scenarios": results,
            "disclaimer": "HYPOTHETICAL_STRESS_TEST — NOT A FORECAST OR GUARANTEE.",
        }

    # ── Phase 50: Advanced Price Action Intelligence ──────────────────────────
    @staticmethod
    def analyze_price_action(
        df: Optional[pd.DataFrame],
        symbol: str,
        is_live: bool = False,
    ) -> Dict[str, Any]:
        """Detect documented candlestick and volatility contraction/expansion patterns without look-ahead."""
        if df is None or df.empty or len(df) < 20:
            return {"symbol": symbol, "status": "INSUFFICIENT_DATA", "patterns": [], "data_label": "UNAVAILABLE"}

        o = float(df["Open"].iloc[-1])
        h = float(df["High"].iloc[-1])
        l = float(df["Low"].iloc[-1])
        c = float(df["Close"].iloc[-1])
        po = float(df["Open"].iloc[-2])
        pc = float(df["Close"].iloc[-2])

        rng = max(0.01, h - l)
        body = abs(c - o)
        lower_wick = min(o, c) - l
        upper_wick = h - max(o, c)

        patterns: List[str] = []
        if body <= rng * 0.15:
            patterns.append("Doji (Indecision / potential equilibrium)")
        if lower_wick >= body * 2.0 and upper_wick <= body * 0.5 and body > 0:
            patterns.append("Hammer / Lower-wick rejection")
        if pc < po and c > o and c >= po and o <= pc:
            patterns.append("Bullish Engulfing")
        elif pc > po and c < o and c <= po and o >= pc:
            patterns.append("Bearish Engulfing")

        # Volatility contraction (NR7-style: latest range < 70% of 20d avg range)
        avg_rng_20 = float((df["High"] - df["Low"]).tail(20).mean())
        contraction = bool(avg_rng_20 > 0 and rng < (avg_rng_20 * 0.7))
        if contraction:
            patterns.append("Price Compression (Volatility Contraction)")

        return {
            "symbol": symbol,
            "status": "SUCCESS",
            "data_label": "LIVE" if is_live else "DELAYED / EOD ANALYSIS",
            "patterns": patterns or ["No major candlestick pattern detected"],
            "volatility_contraction": contraction,
            "false_signal_warning": "Individual candlestick patterns are probabilistic context only, never standalone certainty.",
        }

    # ── Phase 51: Research Confidence and Uncertainty Engine ──────────────────
    @staticmethod
    def assess_research_uncertainty(
        research_data: Dict[str, Any],
        market_intel: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Quantify data completeness and research uncertainty (never probability of profit)."""
        if not research_data or research_data.get("status") in ("INSUFFICIENT_DATA", "DATA_UNAVAILABLE"):
            return {
                "evidence_quality": "INSUFFICIENT",
                "data_completeness_pct": 0.0,
                "uncertainty_classification": "CRITICAL_UNCERTAINTY",
                "missing_warnings": ["Verified market price and OHLCV history missing."],
                "formula_note": "Completeness = (available_checks / 6) * 100; measures input availability, NOT profit probability.",
            }

        tech = research_data.get("technical_analysis") or {}
        fund = research_data.get("fundamental_analysis") or {}
        news = research_data.get("news_and_events") or {}

        checks = {
            "valid_price": bool((research_data.get("current_price") or 0) > 0 and not research_data.get("is_stale")),
            "live_feed": bool(research_data.get("is_live_price", False)),
            "technical_indicators": bool(tech.get("rsi_14") is not None and tech.get("ema_50") is not None),
            "fundamental_coverage": fund.get("classification", "Insufficient Data") != "Insufficient Data",
            "news_coverage": len(news.get("recent_headlines") or []) > 0,
            "market_regime_context": bool((market_intel or {}).get("regime") not in (None, "UNCERTAIN")),
        }

        passed = sum(1 for v in checks.values() if v)
        completeness = round((passed / len(checks)) * 100.0, 1)
        missing_warnings = [k for k, v in checks.items() if not v]

        if not checks["valid_price"]:
            uncert = "CRITICAL_UNCERTAINTY"
            ev_qual = "INSUFFICIENT"
        elif completeness >= 80.0 and checks["live_feed"]:
            uncert = "LOW_UNCERTAINTY"
            ev_qual = "HIGH"
        elif completeness >= 50.0:
            uncert = "MODERATE_UNCERTAINTY"
            ev_qual = "MODERATE"
        else:
            uncert = "HIGH_UNCERTAINTY"
            ev_qual = "LOW"

        return {
            "evidence_quality": ev_qual,
            "data_completeness_pct": completeness,
            "uncertainty_classification": uncert,
            "missing_warnings": missing_warnings,
            "formula_note": "Completeness = (available_checks / 6) * 100; measures input availability, NOT profit probability.",
        }

    # ── Phase 52: Advanced Research Comparison Engine ─────────────────────────
    @staticmethod
    def compare_stocks(
        res_a: Dict[str, Any],
        res_b: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Compare two NSE stocks across technicals, fundamentals, volatility, and data quality."""
        sym_a = (res_a or {}).get("symbol", "STOCK_A")
        sym_b = (res_b or {}).get("symbol", "STOCK_B")
        if (
            not res_a or not res_b
            or res_a.get("status") in ("INSUFFICIENT_DATA", "DATA_UNAVAILABLE")
            or res_b.get("status") in ("INSUFFICIENT_DATA", "DATA_UNAVAILABLE")
        ):
            return {
                "symbols": [sym_a, sym_b],
                "status": "INSUFFICIENT_DATA",
                "conclusion": "Neutral — insufficient verified data on one or both stocks for valid comparison.",
            }

        ta, tb = res_a.get("technical_analysis") or {}, res_b.get("technical_analysis") or {}
        fa, fb = res_a.get("fundamental_analysis") or {}, res_b.get("fundamental_analysis") or {}

        metrics = {
            "current_price": [res_a.get("current_price"), res_b.get("current_price")],
            "composite_score": [res_a.get("composite_score"), res_b.get("composite_score")],
            "rsi_14": [ta.get("rsi_14"), tb.get("rsi_14")],
            "atr_pct": [ta.get("atr_pct"), tb.get("atr_pct")],
            "pe_ratio": [fa.get("pe_ratio"), fb.get("pe_ratio")],
            "roe_percent": [fa.get("roe_percent"), fb.get("roe_percent")],
            "fundamental_class": [fa.get("classification", "Insufficient Data"), fb.get("classification", "Insufficient Data")],
            "data_sources": [res_a.get("price_source"), res_b.get("price_source")],
            "timestamps": [res_a.get("exchange_timestamp"), res_b.get("exchange_timestamp")],
        }

        sa = res_a.get("composite_score") or 0.0
        sb = res_b.get("composite_score") or 0.0
        if abs(sa - sb) < 5.0:
            conclusion = f"Neutral — {sym_a} ({sa:.1f}) and {sym_b} ({sb:.1f}) have comparable research profiles."
        elif sa > sb:
            conclusion = f"{sym_a} ({sa:.1f}) ranks higher on composite research evidence than {sym_b} ({sb:.1f}) [Research Only]."
        else:
            conclusion = f"{sym_b} ({sb:.1f}) ranks higher on composite research evidence than {sym_a} ({sa:.1f}) [Research Only]."

        return {
            "symbols": [sym_a, sym_b],
            "status": "SUCCESS",
            "metrics": metrics,
            "conclusion": conclusion,
            "is_live_comparison": bool(res_a.get("is_live_price") and res_b.get("is_live_price")),
        }
