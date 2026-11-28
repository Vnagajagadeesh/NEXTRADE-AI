"""NEXTRADE AI - Settings View."""

import streamlit as st
from dashboard.utils import DashboardClient
from app.config import settings


def render_settings():
    st.subheader("⚙️ Platform Settings & Broker Controls")

    # -------------------------------------------------------------
    # Groww Broker Integration (Phase 11.1 - READ-ONLY)
    # -------------------------------------------------------------
    st.markdown("##### 🟢 Groww Broker Integration (Phase 11.1 — Read-Only)")
    st.caption("Secure, read-only connectivity to Groww for demat holdings, positions, and portfolio tracking.")

    groww_status = DashboardClient.get_groww_status()
    is_cfg = groww_status.get("is_configured", False)
    is_auth = groww_status.get("is_authenticated", False)
    token_st = groww_status.get("token_status", "UNKNOWN")
    masked_key = groww_status.get("masked_api_key") or "Not Configured"
    last_err = groww_status.get("last_error")

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric("Broker", "Groww")
    with col2:
        cfg_label = "✅ Configured" if is_cfg else "❌ Missing in .env"
        st.metric("Credentials", cfg_label)
    with col3:
        auth_label = "🟢 Active" if is_auth else f"🟡 {token_st.replace('_', ' ').title()}"
        st.metric("Auth Status", auth_label)
    with col4:
        st.metric("Integration Mode", "READ-ONLY (Strict)")

    if is_cfg:
        exp_txt = ""
        if groww_status.get("token_expires_at"):
            exp_txt = f" | **Expires:** `{groww_status['token_expires_at']}` (6:00 AM IST cutoff)"
        st.info(f"🔑 **API Key:** `{masked_key}` | **Secret:** `••••••••`{exp_txt} (Stored locally in `.env`, never transmitted to frontend)")
    else:
        st.warning(
            "⚠️ **Groww credentials not detected in `.env`.**\n\n"
            "To connect your Groww account in read-only mode, set these variables in `.env`:\n"
            "```env\n"
            "GROWW_API_KEY=your_groww_api_key_here\n"
            "GROWW_API_SECRET=your_groww_api_secret_here\n"
            "```\n"
            "*Credentials are strictly read by the local server and never exposed in logs or UI.*"
        )

    if last_err:
        st.error(f"**Last Broker Error:** {last_err}")

    col_btn, col_help = st.columns([1, 2])
    with col_btn:
        if st.button("🧪 Test Groww Connection", key="test_groww_btn"):
            with st.spinner("Testing Groww API connection..."):
                test_res = DashboardClient.test_groww_connection()
                if test_res.get("connected"):
                    st.success(f"✅ {test_res.get('message', 'Connected successfully!')}")
                    if test_res.get("user_profile"):
                        prof = test_res["user_profile"]
                        pcol1, pcol2 = st.columns(2)
                        with pcol1:
                            st.write(f"- **UCC:** `{prof.get('ucc', 'N/A')}`")
                            st.write(f"- **Vendor User ID:** `{prof.get('vendor_user_id', 'N/A')}`")
                            st.write(f"- **DDPI Enabled:** `{'✅ Yes' if prof.get('ddpi_enabled') else '❌ No'}`")
                        with pcol2:
                            st.write(f"- **NSE Enabled:** `{'✅ Yes' if prof.get('nse_enabled') else '❌ No'}`")
                            st.write(f"- **BSE Enabled:** `{'✅ Yes' if prof.get('bse_enabled') else '❌ No'}`")
                            st.write(f"- **Active Segments:** `{', '.join(prof.get('active_segments', []))}`")
                    elif test_res.get("user_name"):
                        st.write(f"**Authenticated Account:** `{test_res['user_name']}`")
                    if test_res.get("token_expires_at"):
                        st.caption(f"Session valid until: `{test_res['token_expires_at']}` (6:00 AM IST daily expiry)")
                else:
                    st.error(f"❌ Connection Test Failed: {test_res.get('message', 'Unknown error')}")
                    if test_res.get("status") == "DAILY_APPROVAL_REQUIRED":
                        st.warning("⚠️ **Daily Approval Required:** Groww requires daily API approval. Please approve the trading API access in your Groww mobile app or web portal, then re-test.")

    with col_help:
        st.markdown(
            """
            <div style="font-size: 0.8rem; color: #94A3B8; background: rgba(30, 41, 59, 0.5); padding: 8px 12px; border-radius: 6px; border: 1px solid rgba(255,255,255,0.05);">
                🛡️ <b>Strict Safety Enforcement:</b><br>
                - Live order routing, modification, and cancellation are permanently disabled.<br>
                - Existing paper trading database and simulated virtual capital are 100% isolated.<br>
                - Anti-rapid-retry cooldown protection active.
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.markdown("---")
    st.markdown("##### 🔄 Reset Virtual Portfolio")
    st.caption("Reset your simulated account balance and wipe existing paper holdings and trade logs.")

    new_capital = st.number_input(
        "Initial Virtual Capital (₹)",
        min_value=100.0,
        max_value=1000000.0,
        value=1000.0,
        step=500.0,
    )

    if st.button("⚠️ Reset Portfolio Capital", type="primary"):
        DashboardClient.reset_portfolio(initial_capital=new_capital)
        st.success(f"Virtual account successfully reset to ₹{new_capital:,.2f}!")
        st.rerun()

    st.markdown("---")
    st.markdown("##### ℹ️ System Environment")
    st.write(f"- **App Name:** `{settings.APP_NAME}`")
    st.write(f"- **Version:** `{settings.APP_VERSION}`")
    st.write(f"- **Mode:** `STRICT PAPER TRADING (Live Orders Disabled)`")
    st.write(f"- **Market Data Provider:** `{settings.DATA_PROVIDER}` (with Mock fallback)")
    st.write(f"- **Broker Integration:** `Groww (Read-Only Status: {auth_label})`")
