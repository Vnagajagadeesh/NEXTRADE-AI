"""NEXTRADE AI - Telegram Message Formatter.

Generates beautifully formatted, clean HTML messages for Telegram.
Adheres strictly to the comprehensive stock recommendation format:
- Transparent data attribution and timestamps
- Exact levels (Entry, SL, T1, T2)
- ₹500 capital debit cap and statutory charges calculation
- Net profit/loss after all official Groww delivery fees
- No order claims: Explicitly manual execution only.
"""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Dict, Any, List, Optional
import html


def escape_html(text: Any) -> str:
    """Escape special HTML characters."""
    if text is None:
        return ""
    return html.escape(str(text))


class TelegramFormatter:
    """Formats project data models and engine responses into Telegram HTML messages."""

    @staticmethod
    def format_start(authorized: bool, chat_id: str, first_name: str = "Trader") -> str:
        """Format /start response."""
        if not authorized:
            return (
                f"👋 Hello <b>{escape_html(first_name)}</b>!\n\n"
                "⛔ <b>Access Denied: Private Trading Assistant</b>\n\n"
                f"Your Telegram Chat ID is: <code>{chat_id}</code>\n\n"
                "This assistant is configured for private use only. To authorize your account, "
                f"set <code>TELEGRAM_CHAT_ID={chat_id}</code> in your NEXTRADE AI environment."
            )

        return (
            f"👋 Welcome to <b>NEXTRADE AI</b>, {escape_html(first_name)}!\n\n"
            "🤖 <b>Autonomous Research & Trading Decision Assistant</b>\n"
            "I provide real-time NSE market intelligence, quantitative stock research, "
            "risk-managed trade plans, and disciplined execution alerts.\n\n"
            "🛡️ <b>Strict Safety Policy:</b>\n"
            "• Manual execution only through your official Groww app\n"
            "• ₹500.00 maximum first-trade total debit ceiling\n"
            "• NSE equity CNC delivery only (No F&O, leverage, or shorting)\n"
            "• All fees (brokerage, STT, GST, stamp duty) calculated up-front\n\n"
            "<b>Quick Commands:</b>\n"
            "• /status — System health & feeds\n"
            "• /market — NSE regime, pivots & breadth\n"
            "• /scan — Scan configured NSE universe\n"
            "• /opportunities — Qualified setups ranked\n"
            "• /signals — Active buy/sell/wait setups\n"
            "• /portfolio — Real Groww cash & holdings\n"
            "• /risk — Active risk limits & capital safeguards\n"
            "• /analyse WIPRO — Deep-dive stock research\n"
            "• /report — Comprehensive daily intelligence\n"
            "• /help — Full command guide\n\n"
            "<i>Type any command or /help to explore.</i>"
        )

    @staticmethod
    def format_help() -> str:
        """Format /help command guide."""
        return (
            "📖 <b>NEXTRADE AI — Command Guide</b>\n\n"
            "<b>Market & Universe:</b>\n"
            "• <code>/market</code> — NIFTY 50 trend, regime, breadth & pivots\n"
            "• <code>/watchlist</code> — Tracked liquid NSE equities watchlist\n"
            "• <code>/scan</code> — Scan configured NSE universe\n"
            "• <code>/opportunities</code> (or <code>/topstocks</code>) — Current qualified setups ranked by confluence\n"
            "• <code>/analyse SYMBOL</code> — Detailed fundamental & technical research (e.g. <code>/analyse INFY</code>)\n\n"
            "<b>Signals & Decision Support:</b>\n"
            "• <code>/signals</code> — Active recommendations (BUY, SELL, HOLD, WAIT) with exact levels & net charges\n"
            "• <code>/report</code> — Latest comprehensive intelligence & executive summary\n\n"
            "<b>Broker & Financials:</b>\n"
            "• <code>/portfolio</code> — Live Groww wallet balance & demat holdings (Read-Only)\n"
            "• <code>/risk</code> — Active safety rules, ₹500 debit limit & CNC restrictions\n\n"
            "<b>System & Notifications:</b>\n"
            "• <code>/status</code> — System health, data feed & broker session status\n"
            "• <code>/stop</code> — Stop automated notifications\n"
            "• <code>/resume</code> (or <code>/start</code>) — Resume automated notifications\n\n"
            "<i>Note: All trade recommendations are strictly for manual execution in the official Groww app.</i>"
        )

    @staticmethod
    def format_market_intelligence(intel: Dict[str, Any]) -> str:
        """Format /market intelligence output."""
        regime = intel.get("regime", "UNCERTAIN")
        regime_icon = {
            "BULLISH": "🟢",
            "BEARISH": "🔴",
            "SIDEWAYS": "🟡",
            "HIGH VOLATILITY": "⚡",
            "UNCERTAIN": "⚪",
        }.get(regime, "⚪")

        bench = intel.get("benchmark_symbol", "^NSEI")
        cmp = intel.get("current_price")
        chg = intel.get("change_percent", 0.0)
        chg_sign = "+" if chg >= 0 else ""
        chg_icon = "📈" if chg >= 0 else "📉"

        cmp_str = f"₹{cmp:,.2f}" if cmp is not None else "Unavailable"
        rsi = intel.get("rsi_14")
        rsi_str = f"{rsi:.1f}" if rsi is not None else "N/A"
        atr_pct = intel.get("atr_percent")
        if atr_pct is None:
            atr_pct = intel.get("atr_pct")
        atr_str = f"{atr_pct:.2f}%" if atr_pct is not None else "N/A"

        ema_20 = intel.get("ema_20")
        ema_50 = intel.get("ema_50")
        ema_200 = intel.get("ema_200")
        ema_str = f"20: {ema_20:,.0f} | 50: {ema_50:,.0f}" if (ema_20 and ema_50) else "N/A"
        if ema_200:
            ema_str += f" | 200: {ema_200:,.0f}"

        # Pivots
        pivot = intel.get("pivot_point")
        pivot_str = f"₹{pivot:,.1f}" if pivot else "N/A"
        s_levels = intel.get("support_levels", [])
        r_levels = intel.get("resistance_levels", [])
        s_str = ", ".join(f"₹{s:,.0f}" for s in s_levels) if s_levels else "N/A"
        r_str = ", ".join(f"₹{r:,.0f}" for r in r_levels) if r_levels else "N/A"

        # Breadth
        breadth = intel.get("market_breadth", {})
        adv = breadth.get("advances", 0)
        dec = breadth.get("declines", 0)
        unch = breadth.get("unchanged", 0)
        abv_50 = breadth.get("stocks_above_50_ema_pct")
        abv_50_str = f"{abv_50:.1f}%" if abv_50 is not None else "N/A"
        sample_sz = breadth.get("universe_sample_size")

        # Sectors
        sectors = intel.get("sector_rankings", [])
        top_sec = ", ".join(s.get("sector", "") for s in sectors[:2]) if sectors else "N/A"
        lag_sec = ", ".join(s.get("sector", "") for s in sectors[-2:]) if len(sectors) >= 2 else "N/A"

        data_src = intel.get("data_source", "yfinance")
        is_live = bool(intel.get("is_live_price", False))
        feed_tag = "LIVE" if is_live else "DELAYED / EOD (Not real-time)"
        sess_status = intel.get("market_session_status", "UNKNOWN")
        sess_reason = intel.get("market_session_reason", "")
        sess_line = f"{sess_status}" + (f" ({sess_reason})" if sess_reason and sess_status != "OPEN" else "")
        exch_ts = intel.get("exchange_timestamp") or "N/A"
        timestamp = intel.get("retrieved_at_utc", "")
        if timestamp:
            timestamp = timestamp.split(".")[0].replace("T", " ") + " UTC"
        breadth_cnt_str = f" (n={sample_sz})" if sample_sz else ""

        return (
            f"📊 <b>NSE MARKET INTELLIGENCE</b>\n"
            f"━━━━━━━━━━━━━━━━━━━\n"
            f"<b>Session:</b> <b>{escape_html(sess_line)}</b>\n"
            f"<b>Regime:</b> {regime_icon} <b>{regime}</b>\n"
            f"<b>Reason:</b> <i>{escape_html(intel.get('regime_reason', ''))}</i>\n\n"
            f"<b>{bench}:</b> {cmp_str} ({chg_icon} {chg_sign}{chg:.2f}%)\n"
            f"<b>RSI (14):</b> {rsi_str} | <b>ATR:</b> {atr_str}\n"
            f"<b>EMAs:</b> {ema_str}\n\n"
            f"🎯 <b>Key Pivot Levels:</b>\n"
            f"• Pivot: {pivot_str}\n"
            f"• Support: {s_str}\n"
            f"• Resistance: {r_str}\n\n"
            f"📈 <b>Market Breadth{breadth_cnt_str} & Sectors:</b>\n"
            f"• Advances: {adv} | Declines: {dec} | Unchanged: {unch}\n"
            f"• Above 50 EMA: {abv_50_str}\n"
            f"• Leading: {escape_html(top_sec)}\n"
            f"• Lagging: {escape_html(lag_sec)}\n\n"
            f"🔍 <i>Source: {escape_html(data_src)} [{feed_tag}]</i>\n"
            f"🕒 <i>Exchange Bar: {escape_html(str(exch_ts))} | Retrieved: {escape_html(timestamp)}</i>"
        )

    @staticmethod
    def format_top_stocks(opportunities: List[Dict[str, Any]], market_regime: str = "UNKNOWN") -> str:
        """Format /topstocks output."""
        if not opportunities:
            return (
                f"🔍 <b>TOP QUALIFIED OPPORTUNITIES</b>\n"
                f"━━━━━━━━━━━━━━━━━━━\n"
                f"Market Regime: <b>{market_regime}</b>\n\n"
                "ℹ️ No setups currently satisfy strict multi-factor criteria.\n"
                "NEXTRADE AI enforces disciplined filters (Score >= 70, R:R >= 1.5).\n"
                "<i>Action: WAIT for higher-conviction opportunities.</i>"
            )

        lines = [
            "🏆 <b>TOP QUALIFIED OPPORTUNITIES (NSE)</b>",
            "━━━━━━━━━━━━━━━━━━━",
            f"Market Regime: <b>{market_regime}</b>",
            "<i>Ranked by confluence of Technical, Fundamental & Regime evidence</i>\n",
        ]

        for i, opp in enumerate(opportunities[:5], 1):
            sym = opp.get("symbol", "")
            comp = opp.get("company_name", sym)
            score = opp.get("composite_score", 0.0)
            decision = opp.get("decision", "WAIT")
            cmp = opp.get("current_price")
            if cmp is None:
                cmp = opp.get("market_price")

            # CRITICAL SAFETY GATE: Missing/Zero CMP cannot be BUY
            is_live = bool(opp.get("is_live_price", False))
            if cmp is None or not isinstance(cmp, (int, float)) or cmp <= 0:
                cmp_str = "UNAVAILABLE"
                decision = "WAIT"
                badge = "⚪ WAIT (DATA UNAVAILABLE)"
                rr_str = "N/A"
            else:
                cmp_str = f"₹{cmp:,.2f}"
                rr = opp.get("risk_reward_ratio")
                rr_str = f"{rr:.2f}" if (rr is not None and rr > 0) else "N/A"
                from decimal import Decimal
                from app.core.research.position_calculator import PositionSizingEngine, MAX_CAPITAL_CAP_INR

                price_d = Decimal(str(cmp))
                min_debit = price_d + PositionSizingEngine._compute_statutory_charges(price_d, is_buy=True)["total_charges"]
                exceeds_500_cap = min_debit > MAX_CAPITAL_CAP_INR

                if decision == "BUY" and not is_live:
                    badge = "🔬 RESEARCH ONLY (DELAYED)"
                elif decision == "BUY" and exceeds_500_cap:
                    badge = "⚪ WAIT (EXCEEDS ₹500 CAP)"
                elif decision == "BUY":
                    badge = "🟢 BUY"
                elif decision == "SELL":
                    badge = "🔴 SELL"
                else:
                    badge = "⚪ WAIT"

            qual_label = " <i>[LIVE]</i>" if is_live else " <i>[DELAYED/RESEARCH ONLY]</i>"

            lines.append(
                f"<b>{i}. {sym}</b> — {escape_html(comp)}\n"
                f"   • Action: {badge} | Score: <b>{score:.1f}/100</b>\n"
                f"   • CMP: {cmp_str}{qual_label} | R:R: <b>{rr_str}</b>\n"
                f"   • Key Reason: <i>{escape_html(opp.get('decision_reason', ''))}</i>\n"
            )

        lines.append("💡 <i>Use <code>/analyse SYMBOL</code> for complete evidence breakdown.</i>")
        return "\n".join(lines)

    @staticmethod
    def format_stock_research(
        symbol: str,
        res: Dict[str, Any],
        explanation: Optional[Dict[str, Any]] = None,
    ) -> str:
        """Format /analyse SYMBOL research report with explainable evidence and risks."""
        if res.get("status") in ("INSUFFICIENT_DATA", "DATA_UNAVAILABLE"):
            return (
                f"⚠️ <b>RESEARCH REPORT: {escape_html(symbol)}</b>\n\n"
                f"<b>Conclusion:</b> ⚪ <b>INSUFFICIENT DATA</b>\n"
                f"Could not retrieve verified market data for <code>{escape_html(symbol)}</code>.\n"
                "<i>No conclusions or trade setups can be generated without fresh, valid NSE data.</i>"
            )

        comp = res.get("company_name", symbol)
        sector = res.get("sector", "Diversified")
        cmp = res.get("current_price")
        if cmp is None:
            cmp = res.get("market_price")
        cmp_str = f"₹{cmp:,.2f}" if (cmp is not None and isinstance(cmp, (int, float)) and cmp > 0) else "UNAVAILABLE"
        chg = res.get("change_percent", 0.0)
        chg_sign = "+" if chg >= 0 else ""

        # Technicals & Fundamentals (support both nested StockResearchEngine schema and legacy flat schema)
        tech = res.get("technical_analysis") or res.get("technicals") or {}
        fund = res.get("fundamental_analysis") or res.get("fundamentals") or {}
        news_obj = res.get("news_and_events") or {}

        comp_score = res.get("composite_score", 0.0)
        tech_score = res.get("technical_score") if res.get("technical_score") is not None else tech.get("technical_score", 0.0)
        fund_score = res.get("fundamental_score") if res.get("fundamental_score") is not None else fund.get("fundamental_score", 0.0)

        rsi = tech.get("rsi_14")
        rsi_str = f"{rsi:.1f}" if rsi is not None else "N/A"
        trend = tech.get("trend") or tech.get("trend_status") or "UNKNOWN"
        ema_20 = tech.get("ema_20")
        ema_50 = tech.get("ema_50")
        ema_200 = tech.get("ema_200")
        ema_str = f"20: {ema_20:,.1f} | 50: {ema_50:,.1f}" if (ema_20 and ema_50) else "N/A"
        if ema_200:
            ema_str += f" | 200: {ema_200:,.1f}"

        pe = fund.get("pe_ratio")
        pe_str = f"{pe:.1f}" if pe is not None else "N/A"
        pb = fund.get("price_to_book")
        pb_str = f"{pb:.2f}" if pb is not None else "N/A"
        roe_pct = fund.get("roe_percent")
        roe_raw = fund.get("roe")
        roe_str = f"{roe_pct:.1f}%" if roe_pct is not None else (f"{roe_raw * 100:.1f}%" if roe_raw is not None else "N/A")
        de = fund.get("debt_to_equity_ratio") if fund.get("debt_to_equity_ratio") is not None else fund.get("debt_to_equity")
        de_str = f"{de:.1f}" if de is not None else "N/A"
        margin_pct = fund.get("profit_margin_percent")
        margin_raw = fund.get("profit_margins")
        margin_str = f"{margin_pct:.1f}%" if margin_pct is not None else (f"{margin_raw * 100:.1f}%" if margin_raw is not None else "N/A")

        # News
        news_items = news_obj.get("recent_headlines") or res.get("news") or []
        news_str = ""
        if news_items:
            recent_titles = [f"• {escape_html(n.get('title', ''))}" for n in news_items[:2] if n.get("title")]
            if recent_titles:
                news_str = "\n<b>Recent Headlines:</b>\n" + "\n".join(recent_titles) + "\n"

        src = res.get("price_source") or res.get("data_source", "yfinance")
        is_live = bool(res.get("is_live_price", False))
        feed_tag = "LIVE" if is_live else "DELAYED/RESEARCH ONLY"
        timestamp = res.get("retrieved_at_utc", "")
        if timestamp:
            timestamp = timestamp.split(".")[0].replace("T", " ") + " UTC"

        explain_section = ""
        if explanation:
            bull_lines = "\n".join(f"  • {escape_html(b)}" for b in explanation.get("bullish_evidence", [])[:3]) or "  • None identified"
            bear_lines = "\n".join(f"  • {escape_html(b)}" for b in explanation.get("bearish_evidence", [])[:3]) or "  • None identified"
            risk_lines = "\n".join(f"  • {escape_html(r)}" for r in explanation.get("main_risks", [])[:2])
            inv_lines = "\n".join(f"  • {escape_html(i)}" for i in explanation.get("invalidation_conditions", [])[:2])
            cls_badge = explanation.get("classification", "NEUTRAL")
            mode_note = explanation.get("analysis_mode", "DETERMINISTIC_QUANTITATIVE")
            explain_section = (
                f"\n🟢 <b>Bullish Evidence:</b>\n{bull_lines}\n\n"
                f"🔴 <b>Bearish Evidence:</b>\n{bear_lines}\n\n"
                f"⚠️ <b>Risk & Invalidation:</b>\n{risk_lines}\n{inv_lines}\n\n"
                f"🧭 <b>Research Conclusion:</b> <b>{escape_html(cls_badge)}</b> <i>(Research Only — Not a BUY/SELL order)</i>\n"
                f"🤖 <i>Engine: {escape_html(mode_note)}</i>\n"
            )

        return (
            f"🔬 <b>STOCK RESEARCH: {escape_html(symbol)}</b>\n"
            f"<b>Company:</b> {escape_html(comp)} ({escape_html(sector)})\n"
            f"━━━━━━━━━━━━━━━━━━━\n"
            f"<b>CMP:</b> {cmp_str} ({chg_sign}{chg:.2f}%) <i>[{feed_tag}]</i>\n"
            f"<b>Composite Score:</b> <b>{comp_score:.1f}/100</b>\n"
            f"(Technicals: {tech_score:.1f} | Fundamentals: {fund_score:.1f})\n\n"
            f"📈 <b>Technical Indicators:</b>\n"
            f"• Trend: <b>{escape_html(trend)}</b>\n"
            f"• RSI (14): {rsi_str}\n"
            f"• EMAs: {ema_str}\n\n"
            f"🏛️ <b>Fundamental Health:</b>\n"
            f"• P/E Ratio: {pe_str} | P/B Ratio: {pb_str}\n"
            f"• Return on Equity (ROE): {roe_str}\n"
            f"• Debt-to-Equity: {de_str}\n"
            f"• Net Profit Margin: {margin_str}\n"
            f"{news_str}"
            f"{explain_section}\n"
            f"🔍 <i>Data Source: {escape_html(src)} [{feed_tag}] ({escape_html(timestamp)})</i>"
        )

    @staticmethod
    def format_recommendation(rec: Dict[str, Any], plan: Optional[Dict[str, Any]] = None) -> str:
        """Format an actionable stock recommendation complying strictly with Requirement 4."""
        symbol = rec.get("symbol", "")
        comp = rec.get("company_name", symbol)
        decision = rec.get("decision", "WAIT")

        cmp = rec.get("current_price")
        if cmp is None:
            cmp = rec.get("market_price")

        # CRITICAL SAFETY GATE: Missing, zero, or negative price CANNOT form a BUY signal
        if cmp is None or not isinstance(cmp, (int, float)) or cmp <= 0:
            return (
                f"🎯 <b>RECOMMENDATION: {escape_html(symbol)}</b>\n"
                f"<b>Company:</b> {escape_html(comp)}\n"
                f"━━━━━━━━━━━━━━━━━━━\n"
                f"<b>Action:</b> <b>⚪ WAIT — DATA UNAVAILABLE</b>\n"
                f"<b>Status:</b> <i>REJECTED (Missing or Unverified Market Price)</i>\n\n"
                f"• CMP: <b>UNAVAILABLE / UNVERIFIED</b>\n"
                f"• Decision Reason: <i>Trade setup rejected. Real-time market price is unavailable. Fabricating zero or unverified prices is strictly prohibited.</i>\n\n"
                f"⚠️ <b>MANUAL EXECUTION ONLY:</b>\n"
                f"<i>Please verify live market depth directly in your official Groww app. NEXTRADE AI never submits or mutates broker orders.</i>"
            )

        cmp = float(cmp)
        source = rec.get("price_source", "yfinance")
        is_live = bool(rec.get("is_live_price", False) or "live" in str(source).lower())
        feed_label = "🟢 LIVE REAL-TIME" if is_live else "⚠️ DELAYED/EOD (~15m delay)"
        exec_label = "Actionable Setup" if is_live else "RESEARCH ONLY (Check Live Price in Groww)"

        sl = rec.get("stop_loss")
        t1 = rec.get("target_1")
        t2 = rec.get("target_2")
        rr = rec.get("risk_reward_ratio")

        # Levels validation: reject BUY if levels or R:R are invalid
        levels_valid = (
            sl is not None and isinstance(sl, (int, float)) and sl > 0 and sl < cmp
            and t1 is not None and isinstance(t1, (int, float)) and t1 > cmp
            and t2 is not None and isinstance(t2, (int, float)) and t2 > t1
            and rr is not None and isinstance(rr, (int, float)) and rr >= 1.50
        )

        if decision == "BUY" and not levels_valid:
            decision = "WAIT"
            exec_label = "REJECTED (Non-viable Risk/Reward or invalid Stop-Loss)"

        plan_qty = (plan.get("recommended_quantity") if plan and plan.get("recommended_quantity") is not None else (plan.get("quantity", 0) if plan else 0))
        plan_debit = (plan.get("total_estimated_entry_debit") if plan and plan.get("total_estimated_entry_debit") is not None else (plan.get("total_estimated_debit", 9999) if plan else 9999))
        plan_has_result = bool(plan and (plan.get("status") == "PLAN_GENERATED" or (plan.get("is_actionable") is True and plan_qty >= 1)))
        plan_actionable = bool(
            plan_has_result
            and plan.get("is_actionable", True)
            and plan_qty >= 1
            and plan_debit <= 500.0
        )

        # Never emit an actionable BUY label if data is delayed OR sizing is not possible / unaffordable / funds unverified
        if decision == "BUY" and not is_live:
            badge = "⚪ WAIT — RESEARCH ONLY (DELAYED DATA)"
            exec_label = "NOT EXECUTABLE: Delayed Yahoo Finance feed cannot authorize BUY"
        elif decision == "BUY" and not plan_actionable:
            if plan and plan.get("funds_status") not in ("VERIFIED", None):
                badge = "⚪ WAIT — FUNDS UNVERIFIED"
                exec_label = f"BLOCKED: Groww funds unverified ({plan.get('funds_status')})"
            else:
                badge = "⚪ WAIT — NOT AFFORDABLE"
                exec_label = "BLOCKED: 0 shares affordable within ₹500 cap"
        else:
            badge = {
                "BUY": "🟢 BUY (CNC Delivery)",
                "SELL": "🔴 SELL (Exit Existing Holdings Only)",
                "HOLD": "🟡 HOLD",
                "WAIT": "⚪ WAIT",
            }.get(decision, "⚪ WAIT")

        held_qty = rec.get("existing_holding_qty", 0)
        if decision == "SELL" and held_qty > 0:
            badge = f"🔴 SELL (Exit {held_qty} shares held in Demat)"
        elif decision == "SELL":
            badge = "🔴 SELL (Demat Exit Only)"

        ts = rec.get("created_at") or rec.get("created_at_utc") or rec.get("price_timestamp_utc") or ""
        if ts:
            ts = str(ts).split(".")[0].replace("T", " ") + " UTC"

        entry_range = rec.get("suggested_entry_range")
        if (
            entry_range
            and isinstance(entry_range, (list, tuple))
            and len(entry_range) == 2
            and entry_range[0] is not None
            and entry_range[1] is not None
            and entry_range[0] > 0
            and entry_range[1] > 0
        ):
            entry_str = f"₹{entry_range[0]:,.2f} – ₹{entry_range[1]:,.2f}"
        else:
            entry_str = f"₹{cmp:,.2f}"

        sl_str = f"₹{sl:,.2f}" if (sl is not None and sl > 0) else "N/A"
        t1_str = f"₹{t1:,.2f}" if (t1 is not None and t1 > 0) else "N/A"
        t2_str = f"₹{t2:,.2f}" if (t2 is not None and t2 > 0) else "N/A"
        rr_str = f"{rr:.2f}" if (rr is not None and rr > 0) else "N/A"

        holding = rec.get("expected_holding_period", "1-4 weeks (CNC Delivery)")
        expiry = rec.get("recommendation_expiry_date", "End of Week")

        # Plan / Sizing details under ₹500 cap
        qty_str = "0 shares"
        debit_str = "N/A"
        charges_str = "N/A"
        net_t1_str = "N/A"
        net_t2_str = "N/A"
        net_sl_str = "N/A"
        gross_t1_str = "N/A"
        gross_t2_str = "N/A"
        fund_status = "Not evaluated"

        if plan and plan_has_result:
            qty = plan_qty
            qty_str = f"{qty} share{'s' if qty != 1 else ''}"
            debit = plan_debit
            debit_str = f"₹{debit:,.2f}"
            entry_chg = (plan.get("entry_charges_breakdown") or plan.get("entry_charges") or {}).get("total_charges", 0.0)
            charges_str = f"₹{entry_chg:,.2f}"
            t1_proj = plan.get("target_1_projections") or plan.get("target_1_projection") or {}
            t2_proj = plan.get("target_2_projections") or plan.get("target_2_projection") or {}
            sl_proj = plan.get("stop_loss_projections") or plan.get("stop_loss_projection") or {}

            gross_t1 = t1_proj.get("gross_profit", 0.0)
            gross_t2 = t2_proj.get("gross_profit", 0.0)
            gross_t1_str = f"+₹{gross_t1:,.2f}"
            gross_t2_str = f"+₹{gross_t2:,.2f}"

            net_t1 = t1_proj.get("net_profit", 0.0)
            net_t1_pct = t1_proj.get("net_return_percent", 0.0)
            net_t1_str = f"+₹{net_t1:,.2f} (+{net_t1_pct:.1f}%)"

            net_t2 = t2_proj.get("net_profit", 0.0)
            net_t2_pct = t2_proj.get("net_return_percent", 0.0)
            net_t2_str = f"+₹{net_t2:,.2f} (+{net_t2_pct:.1f}%)"

            net_sl = sl_proj.get("net_loss", 0.0)
            net_sl_pct = sl_proj.get("net_loss_percent", 0.0)
            net_sl_str = f"-₹{abs(net_sl):,.2f} ({net_sl_pct:.1f}%)"
            fund_status = plan.get("funds_status", "VERIFIED")
        elif plan and plan.get("status") == "BLOCKED_FUNDS_UNAVAILABLE":
            fund_status = "⚠️ Groww cash unverified — Action blocked"

        # Evidence
        tech_reason = rec.get("technical_reasoning", "Setup meets technical criteria")
        fund_reason = rec.get("fundamental_reasoning", "Adequate financial health")
        invalidating = rec.get("invalidating_conditions", "Daily close below Stop-Loss")
        risks = rec.get("risks", "Broad market correction or unexpected earnings shock")

        output = [
            f"🎯 <b>RECOMMENDATION: {escape_html(symbol)}</b>",
            f"<b>Company:</b> {escape_html(comp)}",
            f"━━━━━━━━━━━━━━━━━━━",
            f"<b>Action:</b> <b>{badge}</b>",
            f"<b>Status:</b> <i>{exec_label}</i>",
            f"<b>CMP:</b> ₹{cmp:,.2f} <i>({feed_label} @ {escape_html(ts)})</i>\n",
            f"📍 <b>Price Levels:</b>",
            f"• Entry Range: <b>{entry_str}</b>",
            f"• Stop-Loss: <b>{sl_str}</b>",
            f"• Target 1 (1.5R): <b>{t1_str}</b>",
            f"• Target 2 (2.5R+): <b>{t2_str}</b>",
            f"• Risk/Reward Ratio: <b>{rr_str}</b>",
            f"• Expected Horizon: {escape_html(holding)}\n",
            f"💰 <b>Capital Sizing & Official Charges (₹500 Cap):</b>",
            f"• Affordable Qty: <b>{qty_str}</b>",
            f"• Estimated Total Debit: <b>{debit_str}</b> (incl. ~{charges_str} statutory fees)",
            f"• Target 1 Profit: Gross {gross_t1_str} | Net <b>{net_t1_str}</b>",
            f"• Target 2 Profit: Gross {gross_t2_str} | Net <b>{net_t2_str}</b>",
            f"• Stop-Loss Loss: Net <b>{net_sl_str}</b>",
            f"• Groww Funds Check: <i>{escape_html(fund_status)}</i>\n",
            f"🔍 <b>Confluence of Evidence:</b>",
            f"• Technical: <i>{escape_html(tech_reason)}</i>",
            f"• Fundamental: <i>{escape_html(fund_reason)}</i>",
            f"• Invalidation: <i>{escape_html(invalidating)}</i>",
            f"• Primary Risks: <i>{escape_html(risks)}</i>",
            f"• Validity Expiry: <i>{escape_html(expiry)}</i>\n",
            f"⚠️ <b>MANUAL EXECUTION ONLY & PRICE STALENESS NOTICE:</b>",
            f"<i>All profit figures are estimates after round-trip fees & slippage. Never execute based solely on delayed prices. Review live market depth in your official Groww app. NEXTRADE AI never submits or mutates broker orders.</i>",
        ]

        return "\n".join(output)

    @staticmethod
    def format_portfolio(
        holdings_resp: Dict[str, Any],
        margin_resp: Dict[str, Any],
        portfolio_intel: Optional[Dict[str, Any]] = None,
    ) -> str:
        """Format /portfolio response from Groww with verified cash, allocation, and observed risk."""
        margin_status = margin_resp.get("status", "UNAUTHENTICATED")
        cash_val = margin_resp.get("clear_cash")
        if cash_val is None:
            cash_val = margin_resp.get("available_cash")
        cash_ts = margin_resp.get("retrieved_at_utc", "")
        if cash_ts:
            cash_ts = cash_ts.split(".")[0].replace("T", " ") + " UTC"

        if margin_status == "SUCCESS" and cash_val is not None:
            cash_str = f"₹{cash_val:,.2f}"
            cash_badge = "✅ Verified Available"
        elif margin_status in ("AUTHENTICATION_FAILED", "TOKEN_EXPIRED"):
            cash_str = "UNAVAILABLE"
            cash_badge = "⚠️ Authentication required / Token expired"
        elif margin_status == "NOT_CONFIGURED":
            cash_str = "NOT CONFIGURED"
            cash_badge = "⚠️ Groww API credentials not set"
        else:
            cash_str = "UNAVAILABLE"
            cash_badge = f"⚠️ Status: {margin_status}"

        holdings_lines: List[str] = []
        extra_sections: List[str] = []

        if portfolio_intel and portfolio_intel.get("holdings"):
            for h in portfolio_intel["holdings"][:10]:
                sym = h["symbol"]
                qty = h["quantity"]
                avg = h.get("average_price")
                cmp_val = h.get("current_price")
                pnl = h.get("unrealized_pnl")
                alloc = h.get("allocation_pct")
                avg_str = f"₹{avg:,.2f}" if avg is not None else "Avg N/A"
                cmp_str = f"₹{cmp_val:,.2f} [DELAYED]" if cmp_val is not None else "CMP UNAVAILABLE"
                pnl_str = f"{'+' if pnl >= 0 else ''}₹{pnl:,.2f}" if pnl is not None else "P&L UNAVAILABLE"
                alloc_str = f" | {alloc:.1f}%" if alloc is not None else ""
                holdings_lines.append(
                    f"• <b>{escape_html(sym)}</b>: {qty:g} sh @ {avg_str} | {cmp_str} | {pnl_str}{alloc_str}"
                )

            sec_alloc = portfolio_intel.get("sector_allocation_pct") or {}
            if sec_alloc:
                sec_parts = [f"{escape_html(k)}: {v:.1f}%" for k, v in sorted(sec_alloc.items(), key=lambda x: x[1], reverse=True)[:4]]
                extra_sections.append(f"\n📊 <b>Sector Concentration:</b> {', '.join(sec_parts)}")

            obs_risks = portfolio_intel.get("observed_risks") or []
            if obs_risks:
                extra_sections.append("\n⚠️ <b>Observed Portfolio Risks:</b>\n" + "\n".join(f"• {escape_html(r)}" for r in obs_risks[:4]))
        else:
            holdings_list = holdings_resp.get("holdings", [])
            h_status = holdings_resp.get("status", "UNKNOWN")
            if holdings_list:
                for h in holdings_list[:10]:
                    sym = h.get("symbol") or h.get("trading_symbol") or "Stock"
                    qty = h.get("quantity", 0)
                    avg = h.get("average_price") if h.get("average_price") is not None else h.get("avg_price")
                    avg_str = f"₹{avg:,.2f}" if (avg is not None and avg > 0) else "Avg UNAVAILABLE"
                    pnl = h.get("pnl")
                    pnl_str = f"{'+' if pnl >= 0 else ''}₹{pnl:,.2f}" if pnl is not None else "P&L UNAVAILABLE"
                    holdings_lines.append(f"• <b>{escape_html(sym)}</b>: {qty} shares @ {avg_str} ({pnl_str})")
            else:
                if h_status == "SUCCESS":
                    holdings_lines.append("<i>No active demat equity holdings found.</i>")
                else:
                    holdings_lines.append(f"<i>Holdings status: {escape_html(h_status)}</i>")

        return (
            f"💼 <b>GROWW PORTFOLIO & CASH (READ-ONLY)</b>\n"
            f"━━━━━━━━━━━━━━━━━━━\n"
            f"<b>Verified Available Cash:</b> <b>{cash_str}</b>\n"
            f"<b>Status:</b> {cash_badge}\n"
            f"<b>Retrieved:</b> {escape_html(cash_ts)}\n\n"
            f"📦 <b>Demat Holdings:</b>\n"
            + "\n".join(holdings_lines)
            + "".join(extra_sections)
            + "\n\n<i>Note: Holdings from Groww Read-Only API; valuations use delayed market data where verified. Manual execution only.</i>"
        )

    @staticmethod
    def format_risk_limits() -> str:
        """Format /risk limits output."""
        return (
            "🛡️ <b>NEXTRADE AI — FINANCIAL RISK & SAFEGUARDS</b>\n"
            "━━━━━━━━━━━━━━━━━━━\n"
            "<b>Strict System Constraints:</b>\n"
            "• <b>First-Trade Total Debit Cap:</b> ₹500.00 max (Capital + Charges)\n"
            "• <b>Broker Margin Check:</b> Freshly verified unencumbered cash required\n"
            "• <b>Product Type:</b> NSE Equity CNC Delivery ONLY\n"
            "• <b>Prohibited:</b> Intraday, Futures & Options, Margin Leverage, Short-Selling\n"
            "• <b>Execution:</b> Strictly manual user execution in official Groww app\n\n"
            "<b>Automated Safeguards:</b>\n"
            "• <b>LIVE_TRADING_ENABLED:</b> False (Hardcoded safety lock)\n"
            "• <b>PAPER_TRADING_ENABLED:</b> False (Simulations decommissioned)\n"
            "• <b>Order Placement API:</b> Permanently disabled / Non-existent\n"
            "• <b>Fail-Closed Policy:</b> Blocks trade plans if prices or funds are unverified"
        )

    @staticmethod
    def format_system_status(status_info: Dict[str, Any]) -> str:
        """Format /status system health output across all 7 reliability dimensions."""
        tg_conf = status_info.get("telegram_configured", False)
        tg_enabled = status_info.get("telegram_enabled", True)
        tg_paused = status_info.get("notifications_paused", False)
        scheduler_running = status_info.get("scheduler_active", True)
        data_provider = status_info.get("data_provider", "yfinance")
        feed_status = status_info.get("feed_status", "UNKNOWN")
        live_quote_cap = status_info.get("live_quote_provider", "NONE (Delayed yfinance only)")
        broker_auth = status_info.get("broker_authenticated", False)
        funds_verified = status_info.get("funds_verified", False)
        funds_status = status_info.get("funds_status", "UNAUTHENTICATED")
        now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

        feed_ok = feed_status in ("HEALTHY_EXTERNAL", "HEALTHY")
        feed_badge = f"🟢 {escape_html(data_provider)} ({escape_html(feed_status)})" if feed_ok else f"🔴 {escape_html(data_provider)} ({escape_html(feed_status)})"

        if not feed_ok:
            summary_note = "⚠️ Market data feed is degraded or unavailable. Actionable signals are blocked."
        elif not broker_auth or not funds_verified:
            summary_note = "ℹ️ Research analytics active (delayed feed). Live execution sizing blocked until Groww auth & funds are verified."
        else:
            summary_note = "✅ Analytics and Groww read-only verification operational. Manual execution only."

        return (
            "⚙️ <b>SYSTEM HEALTH & CONNECTIVITY</b>\n"
            "━━━━━━━━━━━━━━━━━━━\n"
            f"• <b>Telegram Connectivity:</b> {'🟢 CONNECTED' if (tg_conf and tg_enabled) else '🟡 UNCONFIGURED/DISABLED'}\n"
            f"• <b>Scheduler Health:</b> {'🟢 RUNNING' if scheduler_running else '🔴 STOPPED'} ({'⏸️ PAUSED' if tg_paused else '▶️ ACTIVE'})\n"
            f"• <b>Market Data Source:</b> {feed_badge}\n"
            f"• <b>Live Quote Verification:</b> 🟡 {escape_html(live_quote_cap)}\n"
            f"• <b>Groww Authentication:</b> {'🟢 AUTHENTICATED' if broker_auth else '⚪ NOT AUTHENTICATED'}\n"
            f"• <b>Groww Funds Verification:</b> {'🟢 VERIFIED' if funds_verified else f'⚪ {escape_html(funds_status)}'}\n"
            f"• <b>Broker Access Mode:</b> 🔒 READ-ONLY (LIVE=False, PAPER=False)\n"
            f"• <b>App Version:</b> {escape_html(status_info.get('app_version', '1.0.0'))}\n"
            f"• <b>Server Time:</b> {now_utc}\n\n"
            f"<i>{summary_note}</i>"
        )

    @staticmethod
    def format_event_alert(alert_type: str, details: Dict[str, Any]) -> str:
        """Format real-time event alert."""
        icon = "🚨"
        if alert_type == "ENTRY_REACHED":
            icon = "🎯"
            title = "ENTRY RANGE REACHED"
        elif alert_type == "TARGET_REACHED":
            icon = "🎉"
            title = "TARGET LEVEL REACHED"
        elif alert_type == "STOP_LOSS_REACHED":
            icon = "🛑"
            title = "STOP-LOSS HIT"
        elif alert_type == "REGIME_CHANGE":
            icon = "⚠️"
            title = "MARKET REGIME CHANGE"
        elif alert_type == "DATA_WARNING":
            icon = "⚠️"
            title = "DATA PROVIDER WARNING"
        else:
            title = escape_html(alert_type.replace("_", " "))

        symbol = details.get("symbol", "")
        message = details.get("message", "")
        price = details.get("price")
        price_str = f"CMP: ₹{price:,.2f}" if price else ""
        data_source = details.get("data_source", "yfinance")
        ts = details.get("timestamp", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"))
        is_live = bool(details.get("is_live_price", False))
        qual_label = "LIVE" if is_live else "DELAYED/RESEARCH ONLY"
        status_label = details.get("status_label", "RESEARCH ONLY — NOT AN ORDER")
        risks = details.get("risks", "Market volatility and delayed-feed price discrepancy.")

        return (
            f"{icon} <b>EVENT ALERT: {title}</b>\n"
            f"━━━━━━━━━━━━━━━━━━━\n"
            f"{f'<b>Symbol:</b> {escape_html(symbol)} | {price_str}\n' if symbol else ''}"
            f"<b>Classification:</b> {escape_html(qual_label)} ({escape_html(status_label)})\n"
            f"<b>Reason:</b> <i>{escape_html(message)}</i>\n"
            f"<b>Risk Factors:</b> <i>{escape_html(risks)}</i>\n"
            f"<b>Source:</b> {escape_html(data_source)} @ {escape_html(str(ts))}\n\n"
            "<i>Note: Intelligence alert only. No broker orders were created or modified.</i>"
        )
