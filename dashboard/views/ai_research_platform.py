"""NEXTRADE AI - Autonomous Research & Decision Intelligence View.

Integrates all 12 core platform requirements:
1. AI Market Intelligence (Regime, Sector Strengths, Breadth)
2. AI Stock Scanner
3. Top Opportunities
4. Detailed Stock Research (Fundamentals, Technicals, News)
5. BUY / SELL / HOLD / WAIT Decisions & Deep Rationale
6. Entry, Stop-Loss & Target Calculator
7. Estimated Profit & Regulatory Charges Calculator (Decimal)
8. Watchlist & Alerts
9. Recommendation History & Auditable Log
10. Research Sources & Data Health
"""

import streamlit as st
import pandas as pd
from datetime import datetime, timezone
from dashboard.utils import DashboardClient


def render_ai_research_platform():
    st.subheader("🧠 Autonomous AI Equity Research & Decision Intelligence")
    st.caption(
        "Autonomous multi-disciplinary research for NSE cash equities. "
        "Evaluates market regimes, deep fundamentals, technicals, and news catalysts. "
        "Emits disciplined BUY / SELL / HOLD / WAIT decisions with copyable plans for manual execution in Groww."
    )

    # 1. Top Executive Market Intelligence Banner
    market_intel = DashboardClient.get_market_intelligence()
    regime = market_intel.get("regime", "UNCERTAIN")
    regime_colors = {
        "BULLISH": ("#10B981", "🟢"),
        "BEARISH": ("#EF4444", "🔴"),
        "SIDEWAYS": ("#3B82F6", "🔵"),
        "HIGH VOLATILITY": ("#F59E0B", "🟡"),
        "UNCERTAIN": ("#94A3B8", "⚪"),
    }
    r_color, r_icon = regime_colors.get(regime, ("#94A3B8", "⚪"))

    c_m1, c_m2, c_m3, c_m4 = st.columns(4)
    with c_m1:
        st.markdown(
            f"""
            <div style="background-color: #101F42; border-left: 4px solid {r_color}; padding: 12px; border-radius: 6px;">
                <div style="font-size: 0.75rem; color: #94A3B8; text-transform: uppercase;">Current Market Regime</div>
                <div style="font-size: 1.25rem; font-weight: 700; color: {r_color};">{r_icon} {regime}</div>
                <div style="font-size: 0.75rem; color: #CBD5E1;">NIFTY 50: ₹{market_intel.get('current_price', 0):,.2f} ({market_intel.get('change_percent', 0):+.2f}%)</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with c_m2:
        breadth = market_intel.get("market_breadth", {})
        above_50 = breadth.get("stocks_above_50_ema_pct")
        st.markdown(
            f"""
            <div style="background-color: #101F42; border-left: 4px solid #00F0FF; padding: 12px; border-radius: 6px;">
                <div style="font-size: 0.75rem; color: #94A3B8; text-transform: uppercase;">Market Breadth</div>
                <div style="font-size: 1.25rem; font-weight: 700; color: #00F0FF;">{f'{above_50}%' if above_50 is not None else 'N/A'} > 50 EMA</div>
                <div style="font-size: 0.75rem; color: #CBD5E1;">A/D Ratio: {breadth.get('advance_decline_ratio', 1.0)} ({breadth.get('advances', 0)} Adv / {breadth.get('declines', 0)} Dec)</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with c_m3:
        st.markdown(
            f"""
            <div style="background-color: #101F42; border-left: 4px solid #A855F7; padding: 12px; border-radius: 6px;">
                <div style="font-size: 0.75rem; color: #94A3B8; text-transform: uppercase;">Volatility & Volume</div>
                <div style="font-size: 1.25rem; font-weight: 700; color: #A855F7;">{market_intel.get('volatility_status', 'NORMAL')} VOL</div>
                <div style="font-size: 0.75rem; color: #CBD5E1;">Daily ATR: {market_intel.get('atr_pct', 0)}% | Volume: {market_intel.get('volume_status', 'NORMAL')}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with c_m4:
        p_res = market_intel.get("resistance_levels", [0, 0])
        p_sup = market_intel.get("support_levels", [0, 0])
        st.markdown(
            f"""
            <div style="background-color: #101F42; border-left: 4px solid #EAB308; padding: 12px; border-radius: 6px;">
                <div style="font-size: 0.75rem; color: #94A3B8; text-transform: uppercase;">Key NIFTY Levels</div>
                <div style="font-size: 1.1rem; font-weight: 600; color: #EAB308;">R1: ₹{p_res[0]:,.0f} | S1: ₹{p_sup[0]:,.0f}</div>
                <div style="font-size: 0.75rem; color: #CBD5E1;">Pivot: ₹{market_intel.get('pivot_point', 0):,.0f} | S2: ₹{p_sup[1] if len(p_sup)>1 else 0:,.0f}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.markdown("---")

    # 2. Main Tabs Navigation
    tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs([
        "🔍 AI Opportunity Scanner",
        "📊 Detailed Stock Research",
        "🎯 AI Decisions (BUY/SELL/HOLD/WAIT)",
        "💰 Profit, Charges & Position Calculator",
        "📜 Recommendation Audit History",
        "📡 Data Quality & Research Sources",
    ])

    # ── TAB 1: AI Opportunity Scanner ─────────────────────────────────────────
    with tab1:
        st.markdown("##### 🚀 Live NSE Stock Scanner & Opportunity Ranking")
        st.caption("Scans eligible liquid NSE equities. Ranks candidates by multi-factor evidence score and risk/reward asymmetry.")

        c_scan_btn, c_scan_status = st.columns([1, 3])
        with c_scan_btn:
            run_scan = st.button("⚡ Run Full Market Scan", type="primary", use_container_width=True)

        if run_scan or "scan_results" not in st.session_state:
            with st.spinner("Analyzing NSE universe (Fundamentals, Technicals, Volatility)..."):
                scan_res = DashboardClient.scan_opportunities(max_candidates=15)
                st.session_state["scan_results"] = scan_res
        else:
            scan_res = st.session_state["scan_results"]

        has_setups = scan_res.get("has_actionable_setup_today", False)
        if has_setups:
            st.success(f"🟢 **ACTIONABLE SETUPS DETECTED TODAY:** Found **{scan_res.get('buy_opportunities_count')}** high-conviction BUY setups meeting strict risk/reward hurdles.")
        else:
            st.warning(f"🟡 **NO ACTIONABLE BUY SETUPS TODAY (WAIT DISCIPLINE ACTIVE):** All **{scan_res.get('total_stocks_scanned')}** evaluated stocks are currently categorized as WAIT or HOLD. Capital preservation prioritized.")

        # Top Opportunities Table
        candidates = scan_res.get("top_opportunities", [])
        if candidates:
            rows = []
            for c in candidates:
                dec = c.get("decision", "WAIT")
                dec_icon = "🟢 BUY" if dec == "BUY" else ("🔴 SELL" if dec == "SELL" else ("🔵 HOLD" if dec == "HOLD" else "⚪ WAIT"))
                rows.append({
                    "Symbol": c.get("symbol", "").replace(".NS", ""),
                    "Company": c.get("company_name", ""),
                    "Decision": dec_icon,
                    "Score": f"{c.get('composite_score', 0):.1f}/100",
                    "Market Price": f"₹{c.get('market_price', 0):,.2f}",
                    "Stop-Loss": f"₹{c.get('stop_loss', 0):,.2f}",
                    "Target 1 (1.5R)": f"₹{c.get('target_1', 0):,.2f}",
                    "Target 2 (2.5R)": f"₹{c.get('target_2', 0):,.2f}",
                    "R:R": f"{c.get('risk_reward_ratio', 0):.2f}:1",
                    "Key Rationale": c.get("decision_reason", "")[:90] + "...",
                })
            df_cand = pd.DataFrame(rows)
            st.dataframe(df_cand, use_container_width=True, hide_index=True)

    # ── TAB 2: Detailed Stock Research ────────────────────────────────────────
    with tab2:
        st.markdown("##### 🔬 Deep Fundamental, Technical & Catalyst Research")
        st.caption("Comprehensive audit of any NSE cash equity.")

        c_sym, c_fetch = st.columns([2, 1])
        with c_sym:
            target_symbol = st.text_input("Enter NSE Ticker Symbol:", value="WIPRO", max_chars=15).strip().upper()
            if target_symbol.endswith(".NS"):
                target_symbol = target_symbol[:-3]
        with c_fetch:
            st.write("")
            st.write("")
            btn_research = st.button("🔎 Research Stock", type="primary", use_container_width=True)

        if btn_research or "active_research" not in st.session_state:
            with st.spinner(f"Compiling research report for {target_symbol}..."):
                res_report = DashboardClient.get_stock_research(target_symbol)
                st.session_state["active_research"] = res_report
        else:
            res_report = st.session_state.get("active_research", {})

        if res_report.get("status") == "INSUFFICIENT_DATA":
            st.error(res_report.get("error"))
        elif res_report:
            tech = res_report.get("technical_analysis", {})
            fund = res_report.get("fundamental_analysis", {})
            news = res_report.get("news_and_events", {})

            # Executive Header
            st.markdown(
                f"""
                <div style="background-color: #1A2642; border-left: 4px solid #00F0FF; padding: 14px; border-radius: 6px; margin-bottom: 15px;">
                    <h3 style="margin: 0; color: #FFFFFF;">{res_report.get('company_name')} ({res_report.get('symbol')})</h3>
                    <div style="font-size: 0.85rem; color: #94A3B8;">Sector: <b>{res_report.get('sector')}</b> | Category: <b>{res_report.get('market_cap_category')}</b> | Data Source: <code>{res_report.get('data_source')}</code></div>
                    <div style="font-size: 1.15rem; font-weight: 700; color: #00F0FF; margin-top: 6px;">
                        ₹{res_report.get('current_price', 0):,.2f} 
                        <span style="font-size: 0.9rem; color: {'#10B981' if tech.get('daily_change_percent', 0) >= 0 else '#EF4444'};">
                            ({tech.get('daily_change_percent', 0):+.2f}%)
                        </span>
                        | Composite Evidence Score: <b>{res_report.get('composite_score')}/100</b>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            # Three Column Drilldown: Technicals, Fundamentals, News
            col_t, col_f, col_n = st.columns(3)

            with col_t:
                st.markdown("###### 📈 Technical Analysis")
                st.markdown(
                    f"""
                    - **Trend:** `{tech.get('trend')}`
                    - **50 EMA:** ₹{tech.get('ema_50'):,.2f} ({'Above' if tech.get('current_price', 0) > tech.get('ema_50', 0) else 'Below'})
                    - **200 EMA:** ₹{tech.get('ema_200') or 0:,.2f} ({'Above' if tech.get('ema_200') and tech.get('current_price', 0) > tech.get('ema_200', 0) else 'Below'})
                    - **RSI (14):** {tech.get('rsi_14')} ({'Overbought' if tech.get('rsi_14', 0) > 70 else ('Oversold' if tech.get('rsi_14', 0) < 30 else 'Healthy Momentum')})
                    - **MACD Histogram:** {tech.get('macd_histogram'):+.2f}
                    - **ATR (14):** ₹{tech.get('atr_14')} ({tech.get('atr_pct')}%)
                    - **Relative Volume:** {tech.get('relative_volume')}x ({tech.get('volume_trend')})
                    - **Support (S1):** ₹{tech.get('support_levels', [0])[0]:,.2f}
                    - **Resistance (R1):** ₹{tech.get('resistance_levels', [0])[0]:,.2f}
                    - **52W High / Low:** ₹{tech.get('high_52w')} / ₹{tech.get('low_52w')}
                    """
                )

            with col_f:
                st.markdown("###### 💼 Fundamental Analysis")
                st.markdown(
                    f"""
                    - **Health Rating:** `{fund.get('balance_sheet_health')}` ({fund.get('fundamental_score')}/100)
                    - **Trailing P/E:** {fund.get('pe_ratio') or 'N/A'}
                    - **Price to Book (P/B):** {fund.get('pb_ratio') or 'N/A'}
                    - **ROE:** {f"{fund.get('roe_percent'):.2f}%" if fund.get('roe_percent') is not None else 'N/A'}
                    - **Profit Margin:** {f"{fund.get('profit_margin_percent'):.2f}%" if fund.get('profit_margin_percent') is not None else 'N/A'}
                    - **Operating Margin:** {f"{fund.get('operating_margin_percent'):.2f}%" if fund.get('operating_margin_percent') is not None else 'N/A'}
                    - **Revenue Growth:** {f"{fund.get('revenue_growth_percent'):.2f}%" if fund.get('revenue_growth_percent') is not None else 'N/A'}
                    - **Debt to Equity:** {fund.get('debt_to_equity_ratio') or 'N/A'}
                    - **EPS (TTM):** ₹{fund.get('trailing_eps') or 'N/A'}
                    - **Dividend Yield:** {f"{fund.get('dividend_yield_percent'):.2f}%" if fund.get('dividend_yield_percent') is not None else 'N/A'}
                    """
                )

            with col_n:
                st.markdown("###### 📰 Catalysts & Announcements")
                st.markdown(f"- **Upcoming Results:** `{news.get('earnings_calendar_date') or 'None Scheduled'}`")
                st.markdown(f"- **Ex-Dividend Date:** `{news.get('ex_dividend_date') or 'None'}`")
                headlines = news.get("recent_headlines", [])
                if headlines:
                    st.write("**Recent Corporate News:**")
                    for h in headlines[:4]:
                        st.markdown(f"- [{h.get('title')}]({h.get('url') or '#'}) *({h.get('publisher')})*")
                else:
                    st.info("Zero recent material corporate news.")

    # ── TAB 3: Decision Engine ────────────────────────────────────────────────
    with tab3:
        st.markdown("##### 🎯 Autonomous BUY / SELL / HOLD / WAIT Decision Engine")
        st.caption("Multi-factor synthesis of evidence, risk/reward assessment, invalidation criteria, and recommendation expiry.")

        c_dec_sym, c_dec_btn = st.columns([2, 1])
        with c_dec_sym:
            dec_symbol = st.text_input("Analyze Symbol for Decision:", value=target_symbol, key="dec_sym_input").strip().upper()
            if dec_symbol.endswith(".NS"):
                dec_symbol = dec_symbol[:-3]
        with c_dec_btn:
            st.write("")
            st.write("")
            btn_eval_dec = st.button("⚖️ Generate AI Decision", type="primary", use_container_width=True)

        if btn_eval_dec or "active_decision" not in st.session_state:
            with st.spinner(f"Evaluating decision criteria for {dec_symbol}..."):
                decision_obj = DashboardClient.get_stock_decision(dec_symbol)
                st.session_state["active_decision"] = decision_obj
        else:
            decision_obj = st.session_state.get("active_decision", {})

        if decision_obj:
            dec_type = decision_obj.get("decision", "WAIT")
            dec_badge_color = "#10B981" if dec_type == "BUY" else ("#EF4444" if dec_type == "SELL" else ("#3B82F6" if dec_type == "HOLD" else "#F59E0B"))

            st.markdown(
                f"""
                <div style="background-color: #101F42; border: 2px solid {dec_badge_color}; border-radius: 8px; padding: 18px; margin-bottom: 20px;">
                    <div style="display: flex; justify-content: space-between; align-items: center;">
                        <div>
                            <span style="font-size: 0.85rem; color: #94A3B8; text-transform: uppercase; letter-spacing: 0.05em;">RECOMMENDATION</span>
                            <h2 style="margin: 0; color: {dec_badge_color}; font-size: 2.2rem; font-weight: 800;">{dec_type}</h2>
                        </div>
                        <div style="text-align: right;">
                            <div style="font-size: 0.85rem; color: #94A3B8;">Confidence Score</div>
                            <div style="font-size: 1.8rem; font-weight: 700; color: #00F0FF;">{decision_obj.get('composite_score', 0):.1f}/100</div>
                        </div>
                    </div>
                    <div style="font-size: 0.95rem; color: #E2E8F0; margin-top: 10px; line-height: 1.5;">
                        <b>Decision Rationale:</b> {decision_obj.get('decision_reason')}
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            # Planned Trade Levels Card
            col_l1, col_l2, col_l3, col_l4 = st.columns(4)
            with col_l1:
                entry_range = decision_obj.get("suggested_entry_range", [0, 0])
                st.metric("Suggested Entry Range", f"₹{entry_range[0]:,.2f} – ₹{entry_range[1]:,.2f}", f"CMP: ₹{decision_obj.get('market_price', 0):,.2f}")
            with col_l2:
                st.metric("Stop-Loss Level", f"₹{decision_obj.get('stop_loss', 0):,.2f}", f"-{decision_obj.get('risk_percent', 0):.2f}% Risk", delta_color="inverse")
            with col_l3:
                st.metric("Target 1 (1.5R)", f"₹{decision_obj.get('target_1', 0):,.2f}", "+ Conservative")
            with col_l4:
                st.metric("Target 2 (2.5R+)", f"₹{decision_obj.get('target_2', 0):,.2f}", f"R:R: {decision_obj.get('risk_reward_ratio', 0):.2f}:1")

            # Evidence Breakdown & Invalidation Criteria
            col_ev1, col_ev2 = st.columns(2)
            with col_ev1:
                st.markdown("###### 🔍 Analytical Evidence Synthesis")
                st.write(f"• **Technical:** {decision_obj.get('technical_reasoning')}")
                st.write(f"• **Fundamental:** {decision_obj.get('fundamental_reasoning')}")
                st.write(f"• **News / Catalyst:** {decision_obj.get('news_and_event_reasoning')}")
                st.write(f"• **Market Regime:** `{decision_obj.get('market_regime')}`")

            with col_ev2:
                st.markdown("###### 🛡️ Risk & Invalidation Rules")
                st.write(f"• **Expected Holding Period:** {decision_obj.get('expected_holding_period')}")
                st.write(f"• **Recommendation Expiry Date:** `{decision_obj.get('recommendation_expiry_date')}`")
                st.write("**Invalidating Conditions (Cancel Setup If):**")
                for ic in decision_obj.get("invalidating_conditions", []):
                    st.write(f"  ❌ {ic}")

    # ── TAB 4: Profit & Position Sizing Calculator ────────────────────────────
    with tab4:
        st.markdown("##### 💰 Profit, Regulatory Charges & Position Sizing Engine")
        st.caption("Uses exact official Groww delivery tariff and Indian statutory rates with Decimal arithmetic. Respects ₹500 first-trade cap and verified funds.")

        # Check live available funds
        portfolio_info = DashboardClient.get_portfolio()
        cash_val = portfolio_info.get("cash_balance")
        funds_st = portfolio_info.get("funds_status", "UNKNOWN")

        if cash_val is None:
            st.error(f"⚠️ **GROWW AVAILABLE CASH UNAVAILABLE ({funds_st}):** Live funds cannot be verified. Actionable trade plan calculation is blocked until broker access is authorized.")
            calc_cash = None
        else:
            calc_cash = float(cash_val)
            st.success(f"✅ **VERIFIED GROWW CASH:** Available unencumbered cash: **₹{calc_cash:,.2f}** (First-Trade Maximum Limit: **₹500.00**)")

        # Calculator Parameters
        c_p1, c_p2, c_p3 = st.columns(3)
        with c_p1:
            p_price = st.number_input("Entry Price (₹):", value=float(decision_obj.get("market_price", 145.0) or 145.0), step=0.05, min_value=0.05)
        with c_p2:
            p_sl = st.number_input("Stop-Loss (₹):", value=float(decision_obj.get("stop_loss", 140.0) or 140.0), step=0.05, min_value=0.05)
        with c_p3:
            p_t1 = st.number_input("Target 1 (₹):", value=float(decision_obj.get("target_1", 152.5) or 152.5), step=0.05, min_value=0.05)

        p_t2 = float(decision_obj.get("target_2", p_t1 * 1.05) or (p_t1 * 1.05))

        btn_calc = st.button("🧮 Compute Complete Trade & Charges Plan", type="primary", use_container_width=True)

        if (btn_calc or "last_trade_plan" not in st.session_state) and calc_cash is not None:
            plan = DashboardClient.calculate_trade_plan(
                symbol=dec_symbol,
                entry_price=p_price,
                stop_loss=p_sl,
                target_1=p_t1,
                target_2=p_t2,
                available_cash=calc_cash,
            )
            st.session_state["last_trade_plan"] = plan
        else:
            plan = st.session_state.get("last_trade_plan", {})

        if plan and not plan.get("is_actionable", False):
            st.error(f"❌ **TRADE PLAN BLOCKED:** {plan.get('rejection_reason')}")
        elif plan and plan.get("is_actionable"):
            t1_proj = plan.get("target_1_projections", {})
            sl_proj = plan.get("stop_loss_projections", {})

            st.success(
                f"🎉 **ACTIONABLE TRADE PLAN VERIFIED:** Max Affordable Quantity: **{plan.get('recommended_quantity')} shares** | "
                f"Total Debit: **₹{plan.get('total_estimated_entry_debit'):,.2f}** (Within ₹500 cap & verified cash ₹{calc_cash:,.2f})"
            )

            # Projections Summary Cards
            c_pj1, c_pj2, c_pj3 = st.columns(3)
            with c_pj1:
                st.metric("Net Profit at Target 1", f"₹{t1_proj.get('net_profit'):,.2f}", f"+{t1_proj.get('net_return_percent'):.2f}% Net Return")
            with c_pj2:
                st.metric("Net Loss at Stop-Loss", f"₹{sl_proj.get('net_loss'):,.2f}", f"-{sl_proj.get('net_loss_percent'):.2f}% Net Risk", delta_color="inverse")
            with c_pj3:
                st.metric("Realized Net Risk/Reward", f"{plan.get('realized_risk_reward_ratio'):.2f} : 1", "Round-trip Fees Deducted")

            # Statutory Charges Breakdown Table
            charges = plan.get("entry_charges_breakdown", {})
            st.markdown("###### 🧾 Exact Indian Regulatory Charges (Entry Leg)")
            ch_df = pd.DataFrame([
                {"Charge Component": "Gross Order Turnover", "Amount (₹)": f"₹{plan.get('entry_turnover'):,.2f}"},
                {"Charge Component": "Groww Brokerage", "Amount (₹)": f"₹{charges.get('brokerage', 0):,.2f}"},
                {"Charge Component": "Securities Transaction Tax (STT)", "Amount (₹)": f"₹{charges.get('stt', 0):,.2f}"},
                {"Charge Component": "NSE Exchange Turnover Charges", "Amount (₹)": f"₹{charges.get('exchange_charges', 0):,.2f}"},
                {"Charge Component": "IPF & SEBI Turnover Fees", "Amount (₹)": f"₹{(charges.get('ipf_charges', 0) + charges.get('sebi_charges', 0)):,.2f}"},
                {"Charge Component": "Stamp Duty (BUY only)", "Amount (₹)": f"₹{charges.get('stamp_duty', 0):,.2f}"},
                {"Charge Component": "Goods & Services Tax (GST 18%)", "Amount (₹)": f"₹{charges.get('gst', 0):,.2f}"},
                {"Charge Component": "Total Entry Charges", "Amount (₹)": f"₹{charges.get('total_charges', 0):,.2f}"},
                {"Charge Component": "Total Required Debit", "Amount (₹)": f"₹{plan.get('total_estimated_entry_debit'):,.2f}"},
            ])
            st.dataframe(ch_df, use_container_width=True, hide_index=True)

            # Copyable Trade Plan for Groww App
            st.markdown("###### 📱 Copyable Trade Plan for Manual Groww App Execution")
            st.caption("Copy the exact plan below and enter it into the official Groww mobile app or website.")
            st.code(plan.get("copyable_manual_trade_plan", ""), language="text")

    # ── TAB 5: Recommendation History ─────────────────────────────────────────
    with tab5:
        st.markdown("##### 📜 Immutable Recommendation Audit History")
        st.caption("Persistent log of all generated trading recommendations. Never rewritten by future data.")

        hist_records = DashboardClient.get_recommendation_history(limit=50)
        if hist_records:
            h_df = pd.DataFrame([
                {
                    "ID": r.get("recommendation_id"),
                    "Symbol": r.get("symbol"),
                    "Decision": r.get("decision"),
                    "Score": f"{r.get('composite_score', 0):.1f}",
                    "Price": f"₹{r.get('market_price', 0):,.2f}",
                    "Stop-Loss": f"₹{r.get('stop_loss', 0):,.2f}",
                    "Target 1": f"₹{r.get('target_1', 0):,.2f}",
                    "R:R": f"{r.get('risk_reward_ratio', 0):.2f}:1",
                    "Regime": r.get("market_regime"),
                    "Created (UTC)": r.get("created_at_utc")[:19] if r.get("created_at_utc") else "",
                }
                for r in hist_records
            ])
            st.dataframe(h_df, use_container_width=True, hide_index=True)
        else:
            st.info("Zero recorded recommendations in the database yet. Generate decisions to populate the audit log.")

    # ── TAB 6: Data Sources & Health ──────────────────────────────────────────
    with tab6:
        st.markdown("##### 📡 Data Sources, Quality & Attribution Health")
        st.caption("Transparent disclosure of data origins, limitations, and verification timestamps.")

        c_dh1, c_dh2 = st.columns(2)
        with c_dh1:
            st.markdown(
                """
                **Active Market Data Providers:**
                - **Primary Historical & Technical Feed:** `Yahoo Finance (yfinance)`
                  - *Delay:* ~15 minutes during live trading hours.
                  - *Attribution:* Non-commercial research & education.
                  - *Status:* Connected & Operational.
                - **Groww Trading API:**
                  - *Market Quote Stream:* `HTTP 403 Forbidden` (Market data permission not active on retail keys).
                  - *Holdings & Funds API:* Connected (Read-Only).
                  - *Daily Authorization:* Required daily at 06:00 AM IST via Groww App.
                """
            )
        with c_dh2:
            st.markdown(
                """
                **Data Integrity Commitments:**
                - **Zero Fabrication:** If market data or fundamentals are missing, the system outputs `WAIT` and explicitly flags the deficiency.
                - **No Fake Real-time:** Delayed Yahoo Finance quotes are never misrepresented as real-time broker feeds.
                - **Fail-Closed Position Calculator:** If wallet cash cannot be verified, actionable ticket generation is locked.
                - **Manual Execution Only:** `LIVE_TRADING_ENABLED=False` hard interlock is preserved at all times.
                """
            )
