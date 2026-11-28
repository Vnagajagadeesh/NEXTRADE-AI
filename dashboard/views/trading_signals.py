"""NEXTRADE AI - Trading Signals View.

Synthesized multi-indicator technical triggers and machine learning forecasts
for Indian equity watchlists.
"""

import streamlit as st
import pandas as pd
from dashboard.utils import DashboardClient


def render_trading_signals():
    st.subheader("⚡ Algorithmic Trading Signals & Setups")
    st.markdown(
        "Quantitative watchlists combining technical indicator momentum (RSI, MACD, EMAs) "
        "and directional machine learning probabilities. "
        "**Strictly simulated research setups — NOT financial recommendations.**"
    )

    # Risk Warning Banner
    st.warning(
        "⚠️ **SAFETY NOTICE:** Signals are simulated algorithmic setups intended solely for paper trading. "
        "They do not guarantee profits or positive returns. Always enforce disciplined stop-loss risk controls."
    )

    tab1, tab2, tab3 = st.tabs(["⚡ Live Algorithmic Setups", "📜 Signal History & Tracking", "🔬 Phase 13 Strategy Ensemble & Net Expectancy"])

    with tab1:
        universe = DashboardClient.get_universe("ALL")
        top_stocks = [s["symbol"] for s in universe[:15]]

        signals_data = []
        for sym in top_stocks:
            try:
                sig = DashboardClient.get_signal(sym)
                raw_sig = sig.signal_type.upper()

                # Map to clear Watch tags
                if "BUY" in raw_sig:
                    display_sig = "BUY WATCH"
                elif "SELL" in raw_sig:
                    display_sig = "SELL WATCH"
                else:
                    display_sig = "NO TRADE / HOLD"

                signals_data.append(
                    {
                        "Symbol": sig.symbol.replace(".NS", ""),
                        "Research Signal": display_sig,
                        "Score": f"{sig.signal_strength:.1f}/100",
                        "Entry (₹)": f"₹{sig.suggested_entry_price:,.2f}",
                        "Stop Loss (₹)": f"₹{sig.suggested_stop_loss:,.2f}",
                        "Take Profit (₹)": f"₹{sig.suggested_take_profit:,.2f}",
                        "R:R": f"1:{sig.risk_reward_ratio:.1f}",
                        "Key Triggers": ", ".join(sig.technical_triggers[:2]),
                    }
                )
            except Exception:
                continue

        if signals_data:
            df_sig = pd.DataFrame(signals_data)
            st.dataframe(df_sig, use_container_width=True, hide_index=True)

            st.markdown("##### 🔍 Strategy Discipline & Trade Management Rules")
            st.markdown(
                """
                - **Risk-to-Reward Discipline:** Every setup targets a minimum 1:2 Risk/Reward ratio.
                - **Automated Stop Loss:** Placed conservatively at 1.5x ATR below entry to absorb normal market noise.
                - **Position Sizing Limit:** Maximum capital allocation per simulated trade is strictly capped at 25% of virtual portfolio value.
                """
            )
        else:
            st.info("No active simulated signals currently computed.")

    with tab2:
        st.markdown("##### 📜 Persisted Signal Audit & Forward Outcome History")
        st.caption("Every generated signal is stored chronologically with entry references, stop-loss, execution status, rejection reasons, and forward price outcomes.")

        col_h1, col_h2 = st.columns([4, 2])
        with col_h2:
            if st.button("🔄 Evaluate Outcomes Against Market", use_container_width=True):
                eval_res = DashboardClient.evaluate_signal_outcomes()
                st.success(eval_res.get("message", "Evaluated outcomes!"))
                st.rerun()

        history = DashboardClient.get_signal_history(limit=50)
        if history:
            hist_rows = []
            for h in history:
                hist_rows.append(
                    {
                        "ID": h.get("signal_id"),
                        "Symbol": h.get("symbol", "").replace(".NS", ""),
                        "Time (UTC)": h.get("generated_at")[:19] if h.get("generated_at") else "",
                        "Strategy": h.get("strategy_name"),
                        "Direction": h.get("signal_direction"),
                        "Entry (₹)": f"₹{h.get('entry_reference_price', 0.0):,.2f}",
                        "SL (₹)": f"₹{h.get('suggested_stop_loss', 0.0):,.2f}",
                        "TP (₹)": f"₹{h.get('suggested_take_profit', 0.0):,.2f}",
                        "Executed?": "✅ YES" if h.get("executed") else "❌ NO",
                        "Skip / Reject Reason": h.get("rejection_or_skip_reason") or "None",
                        "Outcome Status": h.get("outcome_status", "PENDING"),
                        "Outcome P&L%": f"{h.get('outcome_pnl_percent', 0.0):+.2f}%" if h.get("outcome_pnl_percent") is not None else "-",
                    }
                )
            df_hist = pd.DataFrame(hist_rows)
            st.dataframe(df_hist, use_container_width=True, hide_index=True)
        else:
            st.info("No persisted signal history recorded yet. Trigger an automated scan or signal check to populate.")

    with tab3:
        st.markdown("##### 🔬 Phase 13 Quantitative Strategy Ensemble & Net Expectancy")
        st.caption(
            "Integrates Trend Following, Mean Reversion, and Momentum models with Market Regime routing "
            "and multi-model AI forecasts. Strictly deducts Indian statutory friction (-0.45%) and enforces net positive expectancy."
        )

        col_sel, col_btn = st.columns([3, 1])
        with col_sel:
            ens_sym = st.selectbox(
                "Select Equity for Quantitative Ensemble Analysis",
                ["TATASTEEL", "RELIANCE", "INFY", "WIPRO", "ICICIBANK", "SBIN", "TCS", "HDFCBANK"],
                key="tab3_ens_sym",
            )
        with col_btn:
            st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
            run_eval = st.button("🚀 Evaluate Quantitative Edge", key="tab3_run_eval", use_container_width=True)

        if run_eval or f"opp_{ens_sym}" in st.session_state:
            with st.spinner(f"Evaluating multi-model quantitative ensemble for {ens_sym}..."):
                try:
                    opp = DashboardClient.get_advanced_opportunity(ens_sym, period="6mo", run_ml_ensemble=True)
                    st.session_state[f"opp_{ens_sym}"] = opp
                except Exception as e:
                    st.error(f"Failed to evaluate ensemble: {str(e)}")
                    opp = st.session_state.get(f"opp_{ens_sym}")

            if opp:
                rec = opp["final_recommendation"]
                rec_color = "#10B981" if rec == "BUY" else ("#EF4444" if rec == "SELL" else "#94A3B8")
                edge = opp["has_validated_edge"]
                score = opp["opportunity_score"]
                regime = opp["market_regime"]

                # Top Metrics
                m1, m2, m3, m4 = st.columns(4)
                m1.metric("Recommendation", rec, delta="VALIDATED EDGE" if edge else "NO EDGE")
                m2.metric("Market Regime", regime.replace("_", " "))
                m3.metric("Opportunity Score", f"{score}/100")
                m4.metric("Consensus", opp["consensus_agreement"].replace("_", " "))

                st.markdown("---")
                c_strat, c_ai = st.columns(2)

                with c_strat:
                    st.markdown("###### 📊 Strategy Family Signals")
                    sigs = opp["strategy_signals"]
                    st.write(f"- **Trend Following:** `{sigs.get('trend_following')}`")
                    st.write(f"- **Mean Reversion:** `{sigs.get('mean_reversion')}`")
                    st.write(f"- **Momentum:** `{sigs.get('momentum')}`")

                    rp = opp["risk_parameters"]
                    st.markdown("###### 🎯 Disciplined Risk/Reward Targets")
                    st.write(f"- **Suggested Stop-Loss:** `₹{rp['stop_loss_price']:,.2f}` (1.5x ATR)")
                    st.write(f"- **Suggested Take-Profit:** `₹{rp['take_profit_price']:,.2f}` (3.0x ATR)")
                    st.write(f"- **Target R:R Ratio:** `1:{rp['risk_reward_ratio']:.1f}`")

                with c_ai:
                    st.markdown("###### 🧠 AI Ensemble & Cost-Aware Expectancy")
                    ai_p = opp["ai_prediction"]
                    st.write(f"- **Direction Probability (Calibrated):** `{ai_p['prob_positive_return'] * 100:.1f}%`")
                    st.write(f"- **Expected Gross Return:** `{ai_p['expected_gross_return_pct']:+.2f}%`")
                    st.write(f"- **Round-Trip Friction Budget:** `-{ai_p['expected_roundtrip_cost_pct']:.2f}%`")
                    st.write(f"- **Net Expectancy (After All Costs):** `{ai_p['net_expectancy_pct']:+.2f}%`")
                    st.write(f"- **Model Divergence (Uncertainty):** `{ai_p['model_uncertainty']:.3f}`")
                    st.write(f"- **Downside Adverse Excursion Risk:** `{ai_p['prob_adverse_movement'] * 100:.1f}%`")

                if opp["veto_reasons"]:
                    st.warning("⚠️ **Active Risk Vetoes (Trade Prevented):**\n\n" + "\n".join([f"- {v}" for v in opp["veto_reasons"]]))


