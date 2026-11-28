"""NEXTRADE AI - Autonomous Research, Decision Intelligence & Executive Overview.

First-Screen Core Communications:
1. Current Market Condition (NIFTY 50 Regime, Sector Trends, Breadth).
2. Definitive Status: Whether there is a valid trading setup today.
3. Best Research Opportunities (Ranked candidates with R:R, Stop-Loss, Targets).
4. Stocks to Avoid (Breakdowns, overbought extremes, fragile fundamentals).
5. Important Risks & Active Safety Controls.
6. Real Groww broker wallet cash and Demat holdings accounting.
"""

import streamlit as st
import pandas as pd
from datetime import datetime, timezone, timedelta
from dashboard.utils import DashboardClient
from dashboard.components.charts import create_asset_allocation_chart


def _format_utc_to_ist(iso_str: str) -> str:
    """Format ISO UTC timestamp string to readable IST display."""
    if not iso_str:
        return "N/A"
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        ist = timezone(timedelta(hours=5, minutes=30))
        return dt.astimezone(ist).strftime("%Y-%m-%d %H:%M:%S IST")
    except Exception:
        return str(iso_str)[:19]


def render_overview():
    st.subheader("🌐 Autonomous Market Intelligence & Executive Decision Hub")

    # 1. Broker & Telemetry Status
    groww_status = DashboardClient.get_groww_status()
    is_auth = groww_status.get("is_authenticated", False)
    is_cfg = groww_status.get("is_configured", False)
    token_st = groww_status.get("token_status", "UNKNOWN")
    session = DashboardClient.get_market_session()

    is_open = session.get("is_open", False)
    status_label = session.get("status", "CLOSED")
    ist_time = session.get("current_time_ist", "")

    if is_auth:
        broker_badge = "🟢 Groww Connected"
    elif token_st == "DAILY_APPROVAL_REQUIRED":
        broker_badge = "🟡 Groww (Daily Approval Required)"
    elif is_cfg:
        broker_badge = f"🟡 Groww ({token_st})"
    else:
        broker_badge = "🔴 Disconnected"

    st.info(
        f"🔗 **Broker:** {broker_badge} | "
        f"**Market:** {'🟢 ' + status_label if is_open else '⚪ ' + status_label} | "
        f"**IST Time:** {ist_time} | "
        f"**Platform Mode:** Autonomous Research & Decision Intelligence | "
        f"**Execution Lock:** 🔒 `LIVE_TRADING_ENABLED=False` (Assisted Manual in Groww App)"
    )

    if token_st == "DAILY_APPROVAL_REQUIRED":
        st.warning(
            "🟡 **GROWW DAILY API APPROVAL REQUIRED (HTTP 403):** "
            "Groww requires a mandatory daily approval via the official Groww mobile app or website each morning. "
            "Please approve the pending API connection in your Groww app and refresh."
        )

    # 2. Market Intelligence & Regime Detection
    market_intel = DashboardClient.get_market_intelligence()
    regime = str(market_intel.get("regime", "UNCERTAIN"))
    regime_colors = {
        "BULLISH": ("#10B981", "🟢"),
        "BEARISH": ("#EF4444", "🔴"),
        "SIDEWAYS": ("#3B82F6", "🔵"),
        "HIGH VOLATILITY": ("#F59E0B", "🟡"),
        "UNCERTAIN": ("#94A3B8", "⚪"),
    }
    r_color, r_icon = regime_colors.get(regime, ("#94A3B8", "⚪"))

    try:
        cur_p = market_intel.get("current_price")
        nifty_price_str = f"₹{float(cur_p):,.2f}" if cur_p is not None else "N/A"
    except (ValueError, TypeError):
        nifty_price_str = "N/A"

    try:
        chg_p = market_intel.get("change_percent")
        nifty_chg_str = f"({float(chg_p):+.2f}%)" if chg_p is not None else ""
    except (ValueError, TypeError):
        nifty_chg_str = ""

    # 3. Opportunity Scanner Quick Evaluation
    scan_res = DashboardClient.scan_opportunities(max_candidates=8)
    has_valid_setup = bool(scan_res.get("has_actionable_setup_today", False))
    buy_count = int(scan_res.get("buy_opportunities_count", 0))

    # ── PRIMARY EXECUTIVE BANNER: MARKET CONDITION & SETUP STATUS ─────────────
    st.markdown("##### 🧭 Today's Market Condition & Valid Setup Status")
    c_cond1, c_cond2 = st.columns([1.1, 1.9])

    with c_cond1:
        st.markdown(
            f"""
            <div style="background-color: #101F42; border-left: 4px solid {r_color}; padding: 14px; border-radius: 6px;">
                <div style="font-size: 0.75rem; color: #94A3B8; text-transform: uppercase;">Current Market Regime</div>
                <div style="font-size: 1.35rem; font-weight: 800; color: {r_color};">{r_icon} {regime}</div>
                <div style="font-size: 0.85rem; color: #E2E8F0; margin-top: 4px;"><b>NIFTY 50:</b> {nifty_price_str} {nifty_chg_str}</div>
                <div style="font-size: 0.75rem; color: #94A3B8; margin-top: 2px;">{market_intel.get('regime_reason', '')}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with c_cond2:
        if has_valid_setup:
            setup_html = f"""
            <div style="background-color: #064E3B; border-left: 4px solid #10B981; padding: 14px; border-radius: 6px;">
                <div style="font-size: 0.75rem; color: #A7F3D0; text-transform: uppercase;">Today's Trading Setup Status</div>
                <div style="font-size: 1.25rem; font-weight: 800; color: #34D399;">🟢 VALID TRADING SETUP IDENTIFIED ({buy_count} Opportunity)</div>
                <div style="font-size: 0.85rem; color: #E2E8F0; margin-top: 4px;">
                    Autonomous scanner identified high-conviction candidate(s) meeting strict Risk/Reward >= 1.5 and technical confluence hurdles.
                </div>
            </div>
            """
        else:
            setup_html = f"""
            <div style="background-color: #1F2937; border-left: 4px solid #F59E0B; padding: 14px; border-radius: 6px;">
                <div style="font-size: 0.75rem; color: #FCD34D; text-transform: uppercase;">Today's Trading Setup Status</div>
                <div style="font-size: 1.25rem; font-weight: 800; color: #FBBF24;">🟡 NO VALID TRADING SETUP TODAY (WAIT DISCIPLINE ACTIVE)</div>
                <div style="font-size: 0.85rem; color: #E2E8F0; margin-top: 4px;">
                    Market regime ({regime}) or individual stock setups do not offer sufficiently asymmetric risk/reward. Zero forced trades. Capital preservation active.
                </div>
            </div>
            """
        st.markdown(setup_html, unsafe_allow_html=True)

    st.markdown("<br>", unsafe_allow_html=True)

    # 4. Top Opportunities & Stocks to Avoid
    col_opp, col_avoid = st.columns([1.5, 1.1])

    with col_opp:
        st.markdown("##### 🌟 Best Research Opportunities")
        candidates = scan_res.get("top_opportunities", [])
        if candidates:
            opp_rows = []
            for c in candidates[:5]:
                dec = c.get("decision", "WAIT")
                dec_label = "🟢 BUY" if dec == "BUY" else ("🔴 SELL" if dec == "SELL" else ("🔵 HOLD" if dec == "HOLD" else "⚪ WAIT"))
                mp = float(c.get('market_price') or 0.0)
                sl = float(c.get('stop_loss') or 0.0)
                t1 = float(c.get('target_1') or 0.0)
                rr = float(c.get('risk_reward_ratio') or 0.0)
                sc = float(c.get('composite_score') or 0.0)
                opp_rows.append({
                    "Stock": str(c.get("symbol", "")).replace(".NS", ""),
                    "Decision": dec_label,
                    "Score": f"{sc:.1f}",
                    "Price": f"₹{mp:,.2f}",
                    "Stop-Loss": f"₹{sl:,.2f}",
                    "Target 1": f"₹{t1:,.2f}",
                    "R:R": f"{rr:.2f}:1",
                })
            st.dataframe(pd.DataFrame(opp_rows), use_container_width=True, hide_index=True)
        else:
            st.info("Scanner did not return candidate records.")

    with col_avoid:
        st.markdown("##### ⚠️ Stocks to Avoid / High Risk")
        all_cands = scan_res.get("all_evaluated_candidates", [])
        # Find stocks with breakdowns, high RSI or lowest scores
        avoid_stocks = [c for c in all_cands if c.get("conflicting_indicators") or c.get("composite_score", 100) < 45][:3]
        if avoid_stocks:
            for av in avoid_stocks:
                sym_clean = av.get("symbol", "").replace(".NS", "")
                reasons = av.get("conflicting_indicators") or [av.get("decision_reason", "Low technical score")]
                st.markdown(
                    f"""
                    <div style="background-color: #1F1B24; border-left: 3px solid #EF4444; padding: 8px 12px; border-radius: 4px; margin-bottom: 6px; font-size: 0.82rem;">
                        <b style="color: #F87171;">{sym_clean}</b> (Score: {av.get('composite_score', 0):.1f}/100) — <span style="color: #CBD5E1;">{reasons[0][:80]}</span>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
        else:
            st.markdown(
                """
                <div style="background-color: #101F42; border-left: 3px solid #3B82F6; padding: 10px; border-radius: 4px; font-size: 0.8rem;">
                    No immediate critical technical breakdowns detected across surveyed liquid names.
                </div>
                """,
                unsafe_allow_html=True,
            )

    st.markdown("---")

    # 5. Real Groww Portfolio KPI Metrics
    st.markdown("##### 💼 Verified Real Groww Demat Portfolio & Capital")
    portfolio = DashboardClient.get_portfolio()

    col1, col2, col3, col4 = st.columns(4)
    total_val = float(portfolio.get("current_portfolio_value", 0.0))
    cash_raw = portfolio.get("cash_balance")
    funds_status = portfolio.get("funds_status", "UNKNOWN")
    funds_time = portfolio.get("funds_retrieved_at")
    invested = float(portfolio.get("invested_capital", 0.0))
    unrealized = float(portfolio.get("total_unrealized_pnl", 0.0))
    ret_pct = float(portfolio.get("total_return_percent", 0.0))
    holdings_count = int(portfolio.get("positions_count", 0))

    time_display = f" ({_format_utc_to_ist(funds_time)})" if funds_time else ""

    with col1:
        st.markdown(
            f"""
            <div class="metric-card">
                <div class="metric-label">Total Demat Valuation</div>
                <div class="metric-value">₹{total_val:,.2f}</div>
                <div class="{ 'metric-delta-pos' if ret_pct >= 0 else 'metric-delta-neg' }">
                    {'+' if ret_pct >= 0 else ''}{ret_pct:.2f}% Return on Holdings
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with col2:
        if cash_raw is None:
            cash_html = f"""
            <div class="metric-card">
                <div class="metric-label">Available Groww Cash</div>
                <div class="metric-value" style="font-size: 1.1rem; color: #F59E0B;">⚠️ UNAVAILABLE</div>
                <div style="color: #94A3B8; font-size: 0.85rem;">Status: {funds_status}{time_display}</div>
            </div>
            """
        elif cash_raw == 0.0:
            cash_html = f"""
            <div class="metric-card">
                <div class="metric-label">Available Groww Cash</div>
                <div class="metric-value">₹0.00</div>
                <div style="color: #F59E0B; font-size: 0.85rem;">Verified Zero Balance{time_display}</div>
            </div>
            """
        else:
            cash_html = f"""
            <div class="metric-card">
                <div class="metric-label">Available Groww Cash</div>
                <div class="metric-value">₹{float(cash_raw):,.2f}</div>
                <div style="color: #10B981; font-size: 0.85rem;">Verified Clear Cash{time_display}</div>
            </div>
            """
        st.markdown(cash_html, unsafe_allow_html=True)

    with col3:
        st.markdown(
            f"""
            <div class="metric-card">
                <div class="metric-label">Demat Holdings Count</div>
                <div class="metric-value">{holdings_count}</div>
                <div style="color: #94A3B8; font-size: 0.85rem;">Invested: ₹{invested:,.2f}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with col4:
        st.markdown(
            f"""
            <div class="metric-card">
                <div class="metric-label">Unrealized Holdings P&L</div>
                <div class="metric-value">₹{unrealized:,.2f}</div>
                <div class="{ 'metric-delta-pos' if unrealized >= 0 else 'metric-delta-neg' }">
                    Broker Confirmed
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.markdown("<br>", unsafe_allow_html=True)

    # 6. Important Risks & Active Safety Controls
    left_col, right_col = st.columns([2, 1])

    with left_col:
        st.markdown("##### 🛡️ Important Risks & Operational Interlocks")
        st.markdown(
            """
            <div style="background-color: #101F42; border-left: 4px solid #00F0FF; padding: 14px 18px; border-radius: 6px; margin-bottom: 12px;">
                <b style="color: #00F0FF; font-size: 0.95rem;">DISCIPLINED RISK PROTOCOLS & SAFETY LOCKS</b><br>
                <span style="font-size: 0.84rem; color: #E2E8F0; line-height: 1.6;">
                • <b>First-Trade Capital Cap:</b> Strict maximum limit of ₹500.00 total debit (including all statutory taxes).<br>
                • <b>Zero Automated Orders:</b> <code>LIVE_TRADING_ENABLED=False</code>. All real trades are executed manually by you in the official Groww mobile app.<br>
                • <b>Market Data Guard:</b> Delayed Yahoo quotes (~15m) are transparently disclosed; never used as real-time broker execution quotes.<br>
                • <b>Disciplined Stop-Loss:</b> Always enter structural stop-loss in Groww to protect principal against gap-downs.
                </span>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with right_col:
        st.markdown("##### 🥧 Portfolio Allocation")
        cash_val = float(cash_raw) if cash_raw is not None else None
        holdings_val = total_val - float(cash_raw) if (cash_raw is not None and total_val > float(cash_raw)) else (total_val if cash_raw is None else 0.0)

        if (cash_val is not None and cash_val > 0) or holdings_val > 0:
            fig = create_asset_allocation_chart(cash=cash_val or 0.0, holdings_value=holdings_val)
            st.plotly_chart(fig, use_container_width=True)
            if cash_raw is None and holdings_val > 0:
                st.caption("*(Available cash is unverified; chart reflects Demat holdings)*")
        else:
            st.info("No active broker equity allocation.")
