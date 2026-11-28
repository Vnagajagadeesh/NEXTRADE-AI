"""NEXTRADE AI - Risk Management View."""

import streamlit as st
from dashboard.utils import DashboardClient


def render_risk_management():
    st.subheader("🛡️ Risk Management & Emergency Halt")

    risk = DashboardClient.get_risk_status()
    is_halted = risk.get("emergency_stop_active", False)

    # Emergency Stop Section
    st.markdown("##### 🚨 Emergency Stop Switch")
    st.write(
        "Activating the Emergency Stop will **immediately block all virtual paper orders** across the system."
    )

    if is_halted:
        st.error("⚠️ SYSTEM CURRENTLY HALTED: All simulated trading is blocked.")
        if st.button("🟢 Resume Paper Trading"):
            DashboardClient.toggle_emergency_stop(False)
            st.success("Paper trading resumed.")
            st.rerun()
    else:
        st.success("✅ System Operating Normally: Pre-trade risk rules active.")
        if st.button("🔴 ACTIVATE EMERGENCY HALT", type="primary"):
            DashboardClient.toggle_emergency_stop(True)
            st.warning("EMERGENCY STOP TRIGGERED: Paper trading halted.")
            st.rerun()

    st.markdown("---")
    st.markdown("##### ⚙️ Configured Pre-Trade Risk Limits")
    st.write(f"- **Max Capital Per Trade:** `{risk.get('max_capital_per_trade_percent')}%` of portfolio value")
    st.write(f"- **Max Portfolio Drawdown:** `{risk.get('max_portfolio_drawdown_percent')}%`")
    st.write(f"- **Daily Loss Threshold:** `₹{risk.get('daily_loss_limit_inr'):,.2f}`")

    st.markdown("---")
    st.markdown("##### 🔬 Phase 13 Quantitative Risk Intelligence Engine")
    st.markdown(
        """
        - **Dynamic ATR Stop-Loss / Take-Profit Sizing:** Calibrated at 1.5x ATR (Stop Loss) and 3.0x ATR (Take Profit) for minimum 1:2 R:R.
        - **Extreme Volatility Trade Rejection:** Signals automatically vetoed if ATR% > 4.0% of price or regime indicates high chaotic volatility.
        - **Model Disagreement & Uncertainty Gate:** Blocks any trade setup where cross-model divergence exceeds 0.18.
        - **Regime Directional Veto:** Prohibits counter-trend mean reversion BUY signals in strong bearish regimes.
        - **Round-Trip Cost Protection:** Strictly rejects trades with expected net return <= round-trip statutory friction (0.45%).
        - **Conservative Recovery Guarantee:** Never increases position size to recover prior losses (Martingale prohibited). Zero leverage, zero F&O, zero crypto.
        """
    )

