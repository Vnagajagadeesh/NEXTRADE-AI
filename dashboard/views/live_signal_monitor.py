"""NEXTRADE AI - Live Market Signal Monitor Dashboard View (Phase 11.5 - Modernized).

Multi-strategy signal monitoring interface:
- Watches all 10 default liquid NSE equity symbols plus custom additions.
- Responsive, unclipped trading-terminal layout with explicit column sizing.
- Real-time/delayed multi-strategy evaluation: EMA Trend Following, RSI+MACD, Combined AI.
- Compact NIFTY 50 benchmark performance & Indian market session timing.
- Prominent last-updated timestamp in Indian Standard Time (IST).
- Clear freshness categorization: Delayed (~15m), EOD Settled, Stale, or Unavailable.
- Zero fake price fallback: strictly rejects invalid/empty datasets with error flags.
- Experimental research disclaimers and risk controls.
"""

from datetime import datetime, timezone, timedelta
from typing import List, Dict, Any
import streamlit as st
import pandas as pd

from dashboard.utils import DashboardClient
from app.core.signals.monitor import DEFAULT_WATCHLIST


def render_live_signal_monitor():
    """Render the modernized Live Market Signal Monitor page."""
    # Custom CSS for high-density, professional dark terminal styling
    st.markdown(
        """
        <style>
        .terminal-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            padding: 10px 0 15px 0;
            border-bottom: 1px solid #1E293B;
            margin-bottom: 15px;
        }
        .overview-card {
            background-color: #0F172A;
            border: 1px solid #1E293B;
            border-radius: 8px;
            padding: 12px 16px;
            margin-bottom: 15px;
        }
        .badge-delayed {
            background-color: rgba(16, 185, 129, 0.15);
            color: #10B981;
            padding: 2px 8px;
            border-radius: 4px;
            font-size: 0.8rem;
            font-weight: 600;
        }
        .badge-eod {
            background-color: rgba(56, 189, 248, 0.15);
            color: #38BDF8;
            padding: 2px 8px;
            border-radius: 4px;
            font-size: 0.8rem;
            font-weight: 600;
        }
        .badge-stale {
            background-color: rgba(245, 158, 11, 0.15);
            color: #F59E0B;
            padding: 2px 8px;
            border-radius: 4px;
            font-size: 0.8rem;
            font-weight: 600;
        }
        .badge-error {
            background-color: rgba(239, 68, 68, 0.15);
            color: #EF4444;
            padding: 2px 8px;
            border-radius: 4px;
            font-size: 0.8rem;
            font-weight: 600;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    # 1. Header with Title & Manual Refresh Button
    h_col1, h_col2 = st.columns([3, 1])
    with h_col1:
        st.markdown(
            """
            <div>
                <h2 style="color: #00F0FF; margin: 0; font-size: 1.8rem; letter-spacing: 0.05em;">
                    ⚡ Live Market Signal Monitor
                </h2>
                <span style="font-size: 0.85rem; color: #94A3B8; letter-spacing: 0.04em;">
                    Quantitative Multi-Strategy Consensus Engine | NSE Equities
                </span>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with h_col2:
        st.markdown("<div style='height: 5px;'></div>", unsafe_allow_html=True)
        if st.button("🔄 Refresh Market Data", type="primary", use_container_width=True):
            st.rerun()

    # 2. Compact Market Overview Banner (NIFTY 50 Benchmark & Market Status in IST)
    market_overview = DashboardClient.get_market_overview()
    session_info = market_overview.get("session", {})
    nifty = market_overview.get("nifty50")

    ov_c1, ov_c2, ov_c3, ov_c4 = st.columns([1.2, 1.2, 1.2, 1.4])

    with ov_c1:
        if nifty and nifty.get("available"):
            chg = nifty.get("change", 0.0)
            chg_pct = nifty.get("change_pct", 0.0)
            delta_str = f"{'+' if chg >= 0 else ''}{chg:.2f} ({chg_pct:+.2f}%)"
            st.metric(
                label="NIFTY 50 Benchmark",
                value=f"₹{nifty.get('latest_price', 0.0):,.2f}",
                delta=delta_str,
                delta_color="normal" if chg >= 0 else "inverse",
            )
        else:
            st.metric(
                label="NIFTY 50 Benchmark",
                value="Data Unavailable",
                delta="No Fake Data",
                delta_color="off",
            )

    with ov_c2:
        sess_status = session_info.get("session_status", "CLOSED")
        is_open = sess_status == "OPEN"
        st.metric(
            label="NSE Market Status",
            value="🟢 OPEN" if is_open else f"🔴 {sess_status}",
            delta=session_info.get("session_label", "Market Closed")[:24],
            delta_color="normal" if is_open else "off",
        )

    with ov_c3:
        st.metric(
            label="Market Feed Provider",
            value="Yahoo Finance",
            delta="~15m Delay / EOD Settled",
            delta_color="off",
        )

    with ov_c4:
        ist_time = session_info.get("timestamp_ist", datetime.now(timezone(timedelta(hours=5, minutes=30))).strftime("%d %b %Y, %I:%M:%S %p IST"))
        st.metric(
            label="Last Synchronized (IST)",
            value=ist_time.split(",")[-1].strip(),
            delta=ist_time.split(",")[0].strip(),
            delta_color="off",
        )

    # 3. Prominent Legal & Experimental Research Disclaimer Banner
    st.warning(
        "⚠️ **SAFETY & EXPERIMENTAL RESEARCH NOTICE:**\n\n"
        "- **Simulated & Research Use Only:** All generated signals (EMA, RSI, AI) are algorithmic research setups intended strictly for paper trading. They **do not guarantee profits or positive returns**.\n"
        "- **Data Delay & Provenance:** Market data is provided via Yahoo Finance (~15-min delay during trading hours or official EOD settlement). **Delayed or EOD prices are NEVER real-time execution pricing.**\n"
        "- **Disciplined Risk Controls:** Always enforce disciplined position sizing and strict stop-loss rules."
    )

    # 4. Watchlist Configuration (All 10 Default Stocks)
    st.markdown("### 📋 Configured Watchlist")
    col_w1, col_w2 = st.columns([3, 1])

    with col_w1:
        available_options = [
            "RELIANCE.NS",
            "TCS.NS",
            "INFY.NS",
            "HDFCBANK.NS",
            "WIPRO.NS",
            "TATAMOTORS.NS",
            "ICICIBANK.NS",
            "SBIN.NS",
            "BHARTIARTL.NS",
            "ITC.NS",
            "LT.NS",
            "AXISBANK.NS",
            "KOTAKBANK.NS",
            "MARUTI.NS",
            "SUNPHARMA.NS",
            "BAJFINANCE.NS",
            "TATASTEEL.NS",
        ]
        selected_symbols = st.multiselect(
            "Monitored NSE Symbols (Default: All 10 Liquid Watchlist Stocks):",
            options=available_options,
            default=DEFAULT_WATCHLIST,  # All 10 configured default symbols
            help="Select any combination of liquid NSE symbols or enter custom symbols.",
        )

    with col_w2:
        custom_input = st.text_input(
            "Add Custom Ticker:",
            value="",
            placeholder="e.g. TITAN, COALINDIA",
            help="Enter any valid NSE ticker. '.NS' is appended automatically if omitted.",
        )
        if custom_input:
            sym_clean = custom_input.strip().upper()
            if not sym_clean.endswith(".NS"):
                sym_clean = f"{sym_clean}.NS"
            if sym_clean not in selected_symbols:
                selected_symbols.append(sym_clean)

    if not selected_symbols:
        st.info("Please select or enter at least one NSE symbol to monitor.")
        return

    # 5. Fetch Multi-Strategy Evaluation
    with st.spinner(f"Evaluating multi-strategy signals across {len(selected_symbols)} symbols..."):
        data = DashboardClient.get_market_signals(symbols=selected_symbols)

    summary = data.get("summary", {})
    snapshots = data.get("snapshots", [])

    # 6. Aggregated Agreement Metrics Cards
    st.markdown("---")
    st.markdown("### 📊 Strategy Agreement Breakdown")

    m1, m2, m3, m4, m5, m6 = st.columns(6)
    with m1:
        st.metric(
            label="Watched Stocks",
            value=summary.get("total_monitored", len(snapshots)),
            delta=f"{summary.get('valid_count', 0)} Active",
        )
    with m2:
        c_buy = summary.get("consensus_buys", 0)
        st.metric(
            label="Consensus BUY",
            value=c_buy,
            delta="3/3 Bullish" if c_buy > 0 else "0 Unanimous",
            delta_color="normal" if c_buy > 0 else "off",
        )
    with m3:
        m_buy = summary.get("majority_buys", 0)
        st.metric(
            label="Majority BUY",
            value=m_buy,
            delta="2/3 Bullish" if m_buy > 0 else "0 Majority",
            delta_color="normal" if m_buy > 0 else "off",
        )
    with m4:
        c_sell = summary.get("consensus_SELL", 0)
        st.metric(
            label="Consensus SELL",
            value=c_sell,
            delta="3/3 Bearish" if c_sell > 0 else "0 Unanimous",
            delta_color="inverse" if c_sell > 0 else "off",
        )
    with m5:
        m_sell = summary.get("majority_sells", 0)
        st.metric(
            label="Majority SELL",
            value=m_sell,
            delta="2/3 Bearish" if m_sell > 0 else "0 Majority",
            delta_color="inverse" if m_sell > 0 else "off",
        )
    with m6:
        conflicts = summary.get("conflicts", 0)
        st.metric(
            label="Split Conflicts",
            value=conflicts,
            delta="Strategy Divergence" if conflicts > 0 else "0 Conflict",
            delta_color="off",
        )

    # 7. Tabbed Interface
    tab_matrix, tab_inspector, tab_history, tab_health = st.tabs(
        [
            "⚡ Live Signal Matrix",
            "🔍 Strategy Deep-Dive Inspector",
            "📜 Signal Evaluation History",
            "🛡️ Provider Health & Regulatory Disclosure",
        ]
    )

    with tab_matrix:
        st.markdown("#### 📈 Multi-Strategy Consensus Matrix (Responsive View)")

        # Quick Filter Pills
        filter_col1, filter_col2 = st.columns([3, 1])
        with filter_col1:
            signal_filter = st.radio(
                "Filter Signals:",
                options=["All Stocks", "Bullish (BUY)", "Bearish (SELL)", "Neutral (HOLD)"],
                horizontal=True,
                label_visibility="collapsed",
            )

        # Build Compact, Unclipped Rows
        table_rows = []
        for s in snapshots:
            c_tag = s.get("agreement_consensus", "")

            # Apply Filter
            if signal_filter == "Bullish (BUY)" and "BUY" not in c_tag:
                continue
            if signal_filter == "Bearish (SELL)" and "SELL" not in c_tag:
                continue
            if signal_filter == "Neutral (HOLD)" and ("BUY" in c_tag or "SELL" in c_tag):
                continue

            if s.get("status") == "VALID":
                # Concise Consensus Label
                if "CONSENSUS_BUY" in c_tag:
                    consensus_display = "🟢 BUY (3/3 Unanimous)"
                elif "MAJORITY_BUY" in c_tag:
                    consensus_display = "🟢 BUY (2/3 Majority)"
                elif "CONSENSUS_SELL" in c_tag:
                    consensus_display = "🔴 SELL (3/3 Unanimous)"
                elif "MAJORITY_SELL" in c_tag:
                    consensus_display = "🔴 SELL (2/3 Majority)"
                elif "CONFLICT_SPLIT" in c_tag:
                    consensus_display = "🟡 SPLIT CONFLICT"
                elif "CONSENSUS_HOLD" in c_tag:
                    consensus_display = "⚪ HOLD (3/3 Neutral)"
                else:
                    consensus_display = "⚪ HOLD (Neutral)"

                # Strategy signals
                ema_s = s.get("ema_signal", {}).get("signal", "HOLD")
                rsi_s = s.get("rsi_signal", {}).get("signal", "HOLD")
                ai_s = s.get("ai_signal", {}).get("signal", "HOLD")
                ai_conf = s.get("ai_signal", {}).get("confidence", 0.5)

                ema_badge = f"{'🟢' if ema_s == 'BUY' else ('🔴' if ema_s == 'SELL' else '⚪')} {ema_s}"
                rsi_badge = f"{'🟢' if rsi_s == 'BUY' else ('🔴' if rsi_s == 'SELL' else '⚪')} {rsi_s}"
                ai_badge = f"{'🟢' if ai_s == 'BUY' else ('🔴' if ai_s == 'SELL' else '⚪')} {ai_s} ({ai_conf:.0%})"

                # 1D Change
                chg = s.get("change_1d", 0.0)
                chg_pct = s.get("change_1d_pct", 0.0)
                chg_icon = "🔺" if chg >= 0 else "🔻"
                chg_display = f"{chg_icon} {chg:+.2f} ({chg_pct:+.2f}%)"

                # Targets
                sl = s.get("suggested_stop_loss")
                tp = s.get("suggested_take_profit")
                targets_display = f"SL: ₹{sl:,.2f} | TP: ₹{tp:,.2f}" if sl and tp else "N/A"

                # Clear Freshness Badge
                age_h = s.get("freshness_age_hours")
                if age_h is not None:
                    if age_h < 6.0:
                        freshness_display = f"🟢 Delayed (~{age_h:.0f}h)"
                    elif age_h <= 96.0:
                        freshness_display = f"🔵 EOD Settled"
                    else:
                        freshness_display = f"🟡 Stale (>4d)"
                else:
                    freshness_display = "🔵 Settled"

                table_rows.append(
                    {
                        "Stock": s.get("symbol", "").replace(".NS", ""),
                        "Price (₹)": f"₹{s.get('latest_price', 0.0):,.2f}",
                        "1D Change": chg_display,
                        "Consensus": consensus_display,
                        "EMA (20/50)": ema_badge,
                        "RSI+MACD": rsi_badge,
                        "AI Model": ai_badge,
                        "Targets (SL / TP)": targets_display,
                        "Freshness": freshness_display,
                    }
                )
            else:
                table_rows.append(
                    {
                        "Stock": s.get("symbol", "").replace(".NS", ""),
                        "Price (₹)": "N/A",
                        "1D Change": "N/A",
                        "Consensus": f"❌ {s.get('status')}",
                        "EMA (20/50)": "N/A",
                        "RSI+MACD": "N/A",
                        "AI Model": "N/A",
                        "Targets (SL / TP)": "N/A",
                        "Freshness": "❌ Unavailable",
                    }
                )

        if table_rows:
            df_display = pd.DataFrame(table_rows)

            # High-density, auto-fitting column configuration to prevent horizontal scrolling
            st.dataframe(
                df_display,
                use_container_width=True,
                hide_index=True,
                column_config={
                    "Stock": st.column_config.TextColumn("Stock", width="small"),
                    "Price (₹)": st.column_config.TextColumn("Price (₹)", width="small"),
                    "1D Change": st.column_config.TextColumn("1D Chg", width="small"),
                    "Consensus": st.column_config.TextColumn("Strategy Consensus", width="medium"),
                    "EMA (20/50)": st.column_config.TextColumn("EMA (20/50)", width="small"),
                    "RSI+MACD": st.column_config.TextColumn("RSI+MACD", width="small"),
                    "AI Model": st.column_config.TextColumn("AI Forecast", width="small"),
                    "Targets (SL / TP)": st.column_config.TextColumn("Targets (SL / TP)", width="medium"),
                    "Freshness": st.column_config.TextColumn("Freshness", width="small"),
                },
            )
        else:
            st.info("No stocks match the selected filter.")

    with tab_inspector:
        st.markdown("#### 🔬 Detailed Strategy Inspector")
        valid_snaps = [s for s in snapshots if s.get("status") == "VALID"]
        if not valid_snaps:
            st.info("No valid symbol snapshots available for inspection.")
        else:
            inspect_sym = st.selectbox(
                "Select Symbol for In-Depth Trigger Inspection:",
                options=[s["symbol"] for s in valid_snaps],
                format_func=lambda x: f"{x.replace('.NS', '')} - {next((s['company_name'] for s in valid_snaps if s['symbol'] == x), x)}",
            )
            selected_snap = next((s for s in valid_snaps if s["symbol"] == inspect_sym), valid_snaps[0])

            col_i1, col_i2, col_i3 = st.columns(3)
            with col_i1:
                st.markdown("##### 📈 OHLCV Summary")
                st.markdown(f"**Latest Close:** ₹{selected_snap.get('latest_price', 0.0):,.2f}")
                st.markdown(f"**Day Open:** ₹{selected_snap.get('open_price', 0.0):,.2f}")
                st.markdown(f"**Day High:** ₹{selected_snap.get('high_price', 0.0):,.2f}")
                st.markdown(f"**Day Low:** ₹{selected_snap.get('low_price', 0.0):,.2f}")
                st.markdown(f"**Volume:** {selected_snap.get('volume', 0):,}")
                st.markdown(f"**Bar Timestamp:** `{selected_snap.get('data_timestamp', 'N/A')}`")

            with col_i2:
                st.markdown("##### 📐 Technical Indicators")
                inds = selected_snap.get("indicators", {})
                st.markdown(f"**EMA-20:** ₹{inds.get('ema20', 0.0):,.2f}")
                st.markdown(f"**EMA-50:** ₹{inds.get('ema50', 0.0):,.2f}")
                st.markdown(f"**SMA-20:** ₹{inds.get('sma20', 0.0):,.2f}")
                st.markdown(f"**RSI-14:** {inds.get('rsi14', 0.0):.2f}")
                st.markdown(f"**MACD Histogram:** {inds.get('macd_histogram', 0.0):+.2f}")
                st.markdown(f"**ATR-14:** ₹{inds.get('atr14', 0.0):,.2f}")

            with col_i3:
                st.markdown("##### 🎯 Target & Risk Management")
                st.markdown(f"**Agreement:** `{selected_snap.get('agreement_consensus')}`")
                st.markdown(f"**Consensus Score:** {selected_snap.get('agreement_score')}")
                st.markdown(f"**Entry Reference:** ₹{selected_snap.get('latest_price', 0.0):,.2f}")
                st.markdown(f"**Stop-Loss (1.5x ATR):** ₹{selected_snap.get('suggested_stop_loss', 0.0):,.2f}")
                st.markdown(f"**Take-Profit (3.0x ATR):** ₹{selected_snap.get('suggested_take_profit', 0.0):,.2f}")
                st.markdown(f"**Disciplined R:R:** 1:2.0")

            st.markdown("---")
            st.markdown("##### 🧩 Strategy Breakdown & Key Triggers")
            c_strat1, c_strat2, c_strat3 = st.columns(3)

            with c_strat1:
                ema_d = selected_snap.get("ema_signal", {})
                st.info(f"**Strategy 1: EMA Trend Following**\n\n"
                        f"**Signal:** `{ema_d.get('signal')}` (Confidence: {ema_d.get('confidence', 0.0):.0%})\n\n"
                        f"**Rationale:** {ema_d.get('rationale')}\n\n"
                        f"**Triggers:**\n" + "\n".join([f"- {t}" for t in ema_d.get("key_triggers", [])]))

            with c_strat2:
                rsi_d = selected_snap.get("rsi_signal", {})
                st.info(f"**Strategy 2: RSI + MACD Momentum**\n\n"
                        f"**Signal:** `{rsi_d.get('signal')}` (Confidence: {rsi_d.get('confidence', 0.0):.0%})\n\n"
                        f"**Rationale:** {rsi_d.get('rationale')}\n\n"
                        f"**Triggers:**\n" + "\n".join([f"- {t}" for t in rsi_d.get("key_triggers", [])]))

            with c_strat3:
                ai_d = selected_snap.get("ai_signal", {})
                st.info(f"**Strategy 3: Combined AI Direction**\n\n"
                        f"**Signal:** `{ai_d.get('signal')}` (Confidence: {ai_d.get('confidence', 0.0):.0%})\n\n"
                        f"**Rationale:** {ai_d.get('rationale')}\n\n"
                        f"**Triggers:**\n" + "\n".join([f"- {t}" for t in ai_d.get("key_triggers", [])]))

    with tab_history:
        st.markdown("#### 📜 Rolling Signal Evaluation History")
        history_records = DashboardClient.get_monitor_history(limit=50)
        if history_records:
            df_hist = pd.DataFrame(history_records)
            st.dataframe(df_hist, use_container_width=True, hide_index=True)
        else:
            st.info("No signal history recorded in this session yet.")

    with tab_health:
        st.markdown("#### 🛡️ Provider Health & Regulatory Disclosure")
        status = DashboardClient.get_monitor_status()

        h_col1, h_col2 = st.columns(2)
        with h_col1:
            st.markdown(f"**Operational Status:** `{status.get('status', 'OPERATIONAL')}`")
            st.markdown(f"**Market Data Provider:** `{status.get('provider', 'YFinanceAdapter')}`")
            st.markdown(f"**Data Delay:** ~15 minutes during market hours / Official EOD Close")
            st.markdown(f"**Real-Time Status:** `False` (Explicitly Declared)")
            st.markdown(f"**Read-Only Safety Policy:** `{status.get('read_only', True)}`")
            st.markdown(f"**Live Trading Active:** `{status.get('live_trading_enabled', False)}`")

        with h_col2:
            st.markdown(f"**Total Records Evaluated:** {status.get('total_history_recorded', 0)}")
            st.markdown(f"**Rejected Symbol Count:** {summary.get('rejected_count', 0)}")
            st.markdown(f"**Total Error Events:** {status.get('error_count', 0)}")
            st.markdown(f"**Last Evaluated (UTC):** `{status.get('last_evaluated_at_utc', 'N/A')}`")

        st.markdown("---")
        st.markdown("##### 📜 Full Regulatory & Legal Disclaimer")
        st.caption(
            "NEXTRADE AI is a quantitative financial technology simulation and paper trading platform. "
            "Market data retrieved through Yahoo Finance contains delayed quotes and is strictly intended for research, "
            "education, and paper portfolio modeling. It does not constitute investment advice, broker recommendation, "
            "or financial endorsement. Real-time trading involves substantial financial risk."
        )
