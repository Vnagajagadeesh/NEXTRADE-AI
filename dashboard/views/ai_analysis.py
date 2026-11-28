"""NEXTRADE AI - AI Stock Analysis View.

Comprehensive quantitative analysis combining:
- Market session status and data provenance (source & timestamp).
- Institutional indicators (RSI, MACD, EMAs 20/50/200, Bollinger Bands, ATR, Volume Ratio).
- Support & Resistance pivot levels.
- Trend direction synthesis and simulated research watch tags (BUY WATCH / SELL WATCH / NO TRADE).
- Machine learning directional forecast with calibrated confidence and feature attribution.
- Prominent research and risk disclosures.
"""

import streamlit as st
import pandas as pd
from dashboard.utils import DashboardClient
from dashboard.components.charts import create_candlestick_chart, create_rsi_macd_chart


def render_ai_analysis():
    st.subheader("🤖 AI-Powered Stock Technical & Predictive Analysis")

    # 1. Market Session & Source Header
    session_status = DashboardClient.get_market_session()
    is_open = session_status.get("is_open", False)
    status_label = session_status.get("status", "CLOSED")
    ist_time = session_status.get("current_time_ist", "")

    status_color = "#10B981" if is_open else "#EF4444"
    st.markdown(
        f"""
        <div style="display: flex; justify-content: space-between; align-items: center; background-color: #1E293B; padding: 10px 16px; border-radius: 8px; margin-bottom: 16px; border: 1px solid #334155;">
            <div>
                <span style="display: inline-block; width: 10px; height: 10px; border-radius: 50%; background-color: {status_color}; margin-right: 8px;"></span>
                <strong style="color: #F8FAFC;">NSE Market Status:</strong> <span style="color: {status_color}; font-weight: 600;">{status_label}</span>
                <span style="color: #94A3B8; font-size: 0.85rem; margin-left: 10px;">({session_status.get('reason', '')})</span>
            </div>
            <div style="color: #94A3B8; font-size: 0.85rem;">
                Current Time: <strong style="color: #00F0FF;">{ist_time}</strong>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # 2. Stock Selection
    universe = DashboardClient.get_universe("ALL")
    symbol_options = [s["symbol"] for s in universe]
    selected_symbol = st.selectbox(
        "Select Stock for Deep Dive",
        symbol_options,
        index=0,
        format_func=lambda x: f"{x} - {next((s['name'] for s in universe if s['symbol'] == x), '')}",
    )

    stock_meta = next((s for s in universe if s["symbol"] == selected_symbol), {})

    col_period, col_horizon = st.columns(2)
    with col_period:
        period = st.selectbox("Chart Duration", ["1mo", "3mo", "6mo", "1y"], index=1)
    with col_horizon:
        horizon = st.slider("Prediction Horizon (Trading Days)", min_value=1, max_value=20, value=5)

    # 3. Market Data & Indicator Retrieval
    df_history = DashboardClient.get_history(selected_symbol, period=period)
    indicators = DashboardClient.get_indicators(selected_symbol)
    quote = DashboardClient.get_quote(selected_symbol)

    # Data Source & Provenance Banner
    src_label = quote.get("source", "MOCK_SIMULATED")
    is_sim = quote.get("is_simulated", True)
    src_ts = quote.get("source_timestamp_ist", quote.get("timestamp_ist", "N/A"))
    fetch_ts = quote.get("fetch_timestamp_ist", "N/A")
    age_str = quote.get("data_age_human", f"{quote.get('data_age_seconds', 0.0)}s")
    delay = quote.get("delay_minutes", 15)
    is_eligible = quote.get("is_eligible_for_observation", False)
    st.caption(
        f"📡 **Source:** `{src_label}` | **Exchange Timestamp:** `{src_ts}` | **Fetch Timestamp:** `{fetch_ts}` | "
        f"**Delay:** `{delay}m` | **Data Age:** `{age_str}` | **Observation Eligible:** `{'✅ YES' if is_eligible else '❌ NO'}`"
    )

    # 4. Interactive Charts
    st.markdown("##### 📊 Interactive Price Action & Technical Overlays")
    fig_candle = create_candlestick_chart(df_history, symbol=selected_symbol, indicators=indicators)
    st.plotly_chart(fig_candle, use_container_width=True)

    fig_rsi_macd = create_rsi_macd_chart(df_history)
    st.plotly_chart(fig_rsi_macd, use_container_width=True)

    # 5. Technical Indicator & Support/Resistance Summary
    st.markdown("##### 📐 Quantitative Indicators & Support/Resistance Levels")
    sup_res = indicators.get("support_resistance", {})
    vol_analysis = indicators.get("volume_analysis", {})

    tcol1, tcol2, tcol3, tcol4, tcol5 = st.columns(5)
    tcol1.metric("RSI (14)", f"{indicators.get('rsi_14', 50):.1f}")
    tcol2.metric("MACD Hist", f"{indicators.get('macd_histogram', 0):+.2f}")
    tcol3.metric("ATR (14)", f"₹{indicators.get('atr_14', 0):.2f}")
    tcol4.metric("Volume Ratio", f"{vol_analysis.get('volume_ratio', 1.0):.2f}x")
    tcol5.metric("Trend Sentiment", indicators.get("trend_sentiment", "NEUTRAL"))

    sr_col1, sr_col2, sr_col3, sr_col4, sr_col5 = st.columns(5)
    sr_col1.metric("Support 2", f"₹{sup_res.get('support_2', 0):,.2f}")
    sr_col2.metric("Support 1", f"₹{sup_res.get('support_1', 0):,.2f}")
    sr_col3.metric("Classic Pivot", f"₹{sup_res.get('pivot', 0):,.2f}")
    sr_col4.metric("Resistance 1", f"₹{sup_res.get('resistance_1', 0):,.2f}")
    sr_col5.metric("Resistance 2", f"₹{sup_res.get('resistance_2', 0):,.2f}")

    # 6. Actionable Simulated Signal Synthesis
    st.markdown("##### ⚡ Algorithmic Research Signal Tag")
    trend = indicators.get("trend_sentiment", "NEUTRAL")
    rsi_val = indicators.get("rsi_14", 50.0)
    macd_val = indicators.get("macd_histogram", 0.0)

    if trend == "BULLISH" and rsi_val < 65 and macd_val > 0:
        watch_tag = "BUY WATCH"
        watch_color = "#10B981"
        watch_desc = "Positive price momentum above moving averages with healthy RSI and expanding MACD."
    elif trend == "BEARISH" or rsi_val > 70 or macd_val < 0:
        watch_tag = "SELL WATCH"
        watch_color = "#EF4444"
        watch_desc = "Price below moving averages or overbought RSI indicating downward pressure."
    else:
        watch_tag = "NO TRADE / HOLD"
        watch_color = "#94A3B8"
        watch_desc = "Mixed indicator signals. Preserving capital until a clear breakout emerges."

    st.markdown(
        f"""
        <div style="background-color: #0F172A; border-left: 5px solid {watch_color}; padding: 12px 18px; border-radius: 6px; margin-bottom: 20px;">
            <div style="font-size: 1.1rem; font-weight: 700; color: {watch_color};">{watch_tag} (Simulated Research Setup)</div>
            <div style="font-size: 0.9rem; color: #CBD5E1; margin-top: 4px;">{watch_desc}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # 7. AI Prediction Inference
    st.markdown("##### 🧠 Machine Learning Directional Forecast")
    try:
        pred = DashboardClient.get_ai_prediction(selected_symbol, horizon_days=horizon)

        col_dir, col_conf, col_chg = st.columns(3)
        direction = pred["predicted_direction"]
        conf = pred["confidence_score"]
        chg = pred["expected_change_percent"]

        dir_color = "#10B981" if direction == "UP" else ("#EF4444" if direction == "DOWN" else "#94A3B8")

        with col_dir:
            st.markdown(
                f"""
                <div class="metric-card">
                    <div class="metric-label">Predicted Direction</div>
                    <div class="metric-value" style="color: {dir_color};">{direction}</div>
                    <div style="font-size: 0.82rem; color: #94A3B8;">Next {horizon} Trading Days</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

        with col_conf:
            st.markdown(
                f"""
                <div class="metric-card">
                    <div class="metric-label">Model Confidence</div>
                    <div class="metric-value">{conf * 100:.1f}%</div>
                    <div style="font-size: 0.82rem; color: #94A3B8;">Calibrated Probability</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

        with col_chg:
            st.markdown(
                f"""
                <div class="metric-card">
                    <div class="metric-label">Expected Change</div>
                    <div class="metric-value">{'+' if chg >= 0 else ''}{chg:.2f}%</div>
                    <div style="font-size: 0.82rem; color: #94A3B8;">Simulated Estimate</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

        # Feature Importance
        st.markdown("###### Feature Attribution Weights")
        feat_df = pd.DataFrame(pred["feature_importance"])
        st.bar_chart(feat_df.set_index("feature_name"))

        # Evidence & Safety Disclosures
        st.caption(f"ℹ️ **Empirical Model Statement:** {pred['evidence_statement']}")

    except Exception as e:
        st.warning(f"Could not compute AI prediction: {str(e)}")

    # Phase 13 Advanced Quantitative Opportunity & Regime Synthesis
    st.markdown("---")
    st.markdown("##### 🔬 Phase 13 Advanced Quantitative Ensemble & Net Expectancy")
    with st.expander("Explore Multi-Strategy Regime Routing & Calibrated Net Expectancy", expanded=False):
        try:
            opp_res = DashboardClient.get_advanced_opportunity(selected_symbol, period="6mo", run_ml_ensemble=True)
            regime = opp_res.get("market_regime", "UNKNOWN")
            rec = opp_res.get("final_recommendation", "HOLD")
            ai_info = opp_res.get("ai_prediction", {})
            risk_info = opp_res.get("risk_parameters", {})

            col_o1, col_o2, col_o3 = st.columns(3)
            col_o1.metric("Regime", regime.replace("_", " "))
            col_o2.metric("Ensemble Recommendation", rec)
            col_o3.metric("Net Expectancy", f"{ai_info.get('net_expectancy_pct', 0.0):+.2f}%", delta="After Indian Fees")

            st.write(f"- **Calibrated Direction Probability:** `{ai_info.get('prob_positive_return', 0.5) * 100:.1f}%`")
            st.write(f"- **Expected Round-Trip Friction:** `-{ai_info.get('expected_roundtrip_cost_pct', 0.45):.2f}%`")
            st.write(f"- **Model Divergence (Uncertainty):** `{ai_info.get('model_uncertainty', 0.0):.3f}`")
            st.write(f"- **Stop-Loss / Take-Profit:** `₹{risk_info.get('stop_loss_price', 0.0):,.2f}` / `₹{risk_info.get('take_profit_price', 0.0):,.2f}`")

            if opp_res.get("veto_reasons"):
                st.warning("⚠️ **Active Risk Vetoes:** " + "; ".join(opp_res["veto_reasons"]))
        except Exception as err:
            st.info(f"Could not compute advanced ensemble: {str(err)}")

    # 8. Prominent Risk Warnings
    st.markdown(
        """
        > ⚠️ **IMPORTANT REGULATORY & RISK DISCLOSURE**  
        > All indicators, model probabilities, and signal tags displayed on this dashboard are generated strictly 
        > for **quantitative research and simulated paper trading**. They do **NOT** constitute financial, legal, 
        > or investment advice. Algorithmic and machine learning models are probabilistic in nature and may produce 
        > false signals or experience drawdowns during changing market regimes.
        """
    )
