"""NEXTRADE AI - Groww Assisted Manual Order Ticket & Pre-Trade Risk Engine.

Implements Assisted Real-Money Trading Mode through the official Groww app:
1. Preview actual order parameters and exact Indian statutory charges using Decimal arithmetic.
2. Enforce strict ₹500 maximum capital cap and verified available wallet cash balance.
3. Clearly label prices as user-entered (never claim manual prices are API-verified live quotes).
4. Remove static IP requirement (orders are submitted manually by user in the Groww app).
5. Generate a copyable plain-text order ticket with exact parameters and step-by-step instructions.
6. Never claim orders are placed, executed, or filled by NEXTRADE AI.
7. Manual reconciliation workflow: Record orders as broker-confirmed ONLY after user verification
   with actual Groww Order ID and status.
8. Maintain strict separation between local tickets and broker-confirmed orders.
"""

import streamlit as st
import pandas as pd
from datetime import datetime, timezone
from dashboard.utils import DashboardClient


def render_order_execution():
    st.subheader("📱 Groww Assisted Manual Order Execution & Risk Engine")
    st.caption(
        "Assisted execution through the official Groww app. NEXTRADE AI calculates exact statutory charges, "
        "enforces ₹500 debit safety, verifies available funds, and provides copyable tickets for manual entry."
    )

    # 1. Operational Status & Configuration Banners
    col_stat1, col_stat2, col_stat3, col_stat4 = st.columns(4)
    groww_info = DashboardClient.get_groww_status()
    is_auth = groww_info.get("is_authenticated", False)
    token_st = groww_info.get("token_status", "NOT_AUTHENTICATED")
    token_time = groww_info.get("token_expires_at") or groww_info.get("last_successful_auth")

    if is_auth:
        session_label = "🟢 `Authenticated`"
    elif token_st == "DAILY_APPROVAL_REQUIRED":
        session_label = "🟡 `Daily Approval Required`"
    elif token_st in ("EXPIRED", "TOKEN_EXPIRED"):
        session_label = "🔴 `Token Expired`"
    elif token_st == "CREDENTIALS_MISSING":
        session_label = "🔴 `Credentials Missing`"
    elif token_st == "NETWORK_ERROR":
        session_label = "🔴 `Network Error`"
    else:
        session_label = f"🔴 `{token_st}`"

    with col_stat1:
        st.markdown(f"**Broker Session:** {session_label}")
    with col_stat2:
        st.markdown("**Execution Mode:** 📱 `Assisted Manual (Groww App)`")
    with col_stat3:
        st.markdown("**Static IP:** 🟢 `Not Required (Manual Mode)`")
    with col_stat4:
        st.markdown("**Safety Lock:** 🔒 `LIVE_TRADING=False`")

    # If daily approval required, surface clear actionable instruction banner
    if token_st == "DAILY_APPROVAL_REQUIRED":
        st.warning(
            "🟡 **GROWW DAILY API APPROVAL REQUIRED (HTTP 403)**\n\n"
            "Groww requires a mandatory daily approval via the official Groww mobile app or website each morning.\n\n"
            "👉 **How to approve for today:**\n"
            "1. Open your **Groww Mobile App** or log into **groww.in**.\n"
            "2. Accept the daily Trading API approval prompt for today's trading session.\n"
            "3. Return to NEXTRADE AI and refresh. Live margin and ticket generation will activate immediately once approved."
        )

    # 2. Groww Wallet Funds Check
    portfolio = DashboardClient.get_portfolio()
    raw_cash = portfolio.get("cash_balance")
    funds_status = portfolio.get("funds_status", "UNKNOWN")
    funds_time = portfolio.get("funds_retrieved_at")

    if raw_cash is None:
        st.error(
            f"⚠️ **GROWW AVAILABLE CASH: UNKNOWN / UNAVAILABLE ({funds_status})**\n\n"
            f"Unable to retrieve verified unencumbered cash from Groww broker API. "
            f"{portfolio.get('error') or ''}\n\n"
            f"Manual ticket generation is **STRICTLY BLOCKED** until available funds are verified with Groww."
        )
        clear_cash = 0.0
        funds_verified = False
    else:
        clear_cash = float(raw_cash)
        funds_verified = True
        if clear_cash == 0.0:
            st.warning(
                f"⚠️ **GROWW WALLET BALANCE ALERT:** Verified available cash balance is **₹0.00** "
                f"(Status: `{funds_status}` | Retrieved: `{funds_time or 'Just now'}`). "
                f"Any BUY order will be strictly rejected due to zero available trading capital."
            )
        elif clear_cash < 500.0:
            st.warning(
                f"⚠️ **GROWW WALLET BALANCE ALERT:** Verified available cash balance is **₹{clear_cash:,.2f}** "
                f"(Status: `{funds_status}` | Retrieved: `{funds_time or 'Just now'}`). "
                f"Any order whose estimated total debit exceeds ₹{clear_cash:,.2f} will be strictly rejected. "
                f"Ensure sufficient balance in your Groww trading account before placing trades."
            )
        else:
            st.success(
                f"✅ **GROWW WALLET VERIFIED:** Available Cash: **₹{clear_cash:,.2f}** "
                f"(Status: `{funds_status}` | Retrieved: `{funds_time or 'Just now'}`)."
            )

    st.markdown("---")

    # 3. Order Input Form & Live Calculations
    col_input, col_preview = st.columns([1.1, 1.9])

    with col_input:
        st.markdown("##### 📝 1. Order Parameters")
        sym = st.text_input(
            "NSE Trading Symbol:",
            value="WIPRO",
            help="Enter standard NSE equity ticker without .NS",
        ).strip().upper()
        if sym.endswith(".NS"):
            sym = sym[:-3]

        side = st.selectbox(
            "Transaction Type:",
            options=["BUY", "SELL"],
            index=0,
            help="BUY or SELL. First trade is restricted to CNC delivery BUY.",
        )

        c_q, c_p = st.columns(2)
        with c_q:
            qty = st.number_input("Quantity:", min_value=1, max_value=100, value=1, step=1)
        with c_p:
            price = st.number_input(
                "User-Entered Limit Price (₹):",
                min_value=0.05,
                max_value=500.00,
                value=145.00,
                step=0.05,
                help="Manual limit price entry. Delayed Yahoo Finance prices are strictly blocked.",
            )

        # Clear Price Origin & Integrity Notice
        st.markdown(
            """
            <div style="background-color: #1A2642; border-left: 3px solid #3B82F6; padding: 10px; border-radius: 4px; font-size: 0.8rem; margin: 8px 0;">
                <b style="color: #60A5FA;">📌 PRICE ORIGIN & INTEGRITY:</b><br>
                Price Source: <b>User-Entered (Manual) — NOT an API-verified live price</b>.<br>
                Groww live market quote API is inactive (403 Forbidden). Delayed Yahoo data is excluded.<br>
                <b>You must verify this exact Limit Price in your official Groww app right now.</b>
            </div>
            """,
            unsafe_allow_html=True,
        )

        price_verified = st.checkbox(
            "I have verified this Limit Price directly in Groww within the last 60 seconds.",
            value=False,
            help="Mandatory: price must be verified in your broker screen immediately before generating ticket.",
        )

    # 4. Preview Computation
    preview_req = {
        "trading_symbol": sym or "WIPRO",
        "exchange": "NSE",
        "segment": "CASH",
        "product": "CNC",
        "order_type": "LIMIT",
        "validity": "DAY",
        "transaction_type": side,
        "quantity": int(qty),
        "limit_price": float(price),
        "price_source": "USER_ENTERED",
        "is_price_verified": bool(price_verified),
        "available_cash_balance": clear_cash,
    }

    try:
        preview = DashboardClient.preview_groww_order(preview_req)
    except Exception as e:
        preview = {"is_allowed": False, "estimated_total_debit": 0.0, "rejection_reasons": [str(e)]}

    with col_preview:
        st.markdown("##### 📊 2. Pre-Trade Cost & Risk Evaluation")
        is_allowed = preview.get("is_allowed", False)
        debit = float(preview.get("estimated_total_debit", 0.0))
        reasons = preview.get("rejection_reasons", [])

        if is_allowed:
            st.success(
                f"✅ **PRE-TRADE CHECKS PASSED:** Estimated Total Debit is **₹{debit:,.2f}** "
                f"(Within ₹500.00 cap and verified available cash of ₹{clear_cash:,.2f})."
            )
        else:
            st.error(
                f"❌ **ORDER VIOLATES RISK BOUNDARIES:**\n\n"
                + "\n".join([f"- {r}" for r in reasons])
            )

        # Charges Table
        charges_data = [
            {"Charge Component": "Gross Order Value (Turnover)", "Amount (₹)": f"₹{preview.get('order_value', 0.0):,.2f}", "Rate / Basis": f"{qty} shares @ ₹{price:,.2f}"},
            {"Charge Component": "Estimated Brokerage (Groww)", "Amount (₹)": f"₹{preview.get('estimated_brokerage', 0.0):,.2f}", "Rate / Basis": "min(₹20, 0.1%) subject to min(₹5, 2.5%)"},
            {"Charge Component": "Securities Transaction Tax (STT)", "Amount (₹)": f"₹{preview.get('estimated_stt', 0.0):,.2f}", "Rate / Basis": "0.1% on delivery turnover"},
            {"Charge Component": "NSE Exchange Turnover Charges", "Amount (₹)": f"₹{preview.get('estimated_exchange_charges', 0.0):,.2f}", "Rate / Basis": "0.00307% (NSE published cash rate)"},
            {"Charge Component": "NSE Investor Protection Fund (IPF)", "Amount (₹)": f"₹{preview.get('estimated_ipf_charges', 0.0):,.2f}", "Rate / Basis": "₹10 per crore (0.0001%)"},
            {"Charge Component": "SEBI Turnover Fees", "Amount (₹)": f"₹{preview.get('estimated_sebi_charges', 0.0):,.2f}", "Rate / Basis": "₹10 per crore (0.0001%)"},
            {"Charge Component": "Stamp Duty", "Amount (₹)": f"₹{preview.get('estimated_stamp_duty', 0.0):,.2f}", "Rate / Basis": "0.015% on BUY delivery only"},
            {"Charge Component": "Goods & Services Tax (GST)", "Amount (₹)": f"₹{preview.get('estimated_gst', 0.0):,.2f}", "Rate / Basis": "18% on (Brokerage + Exchange + IPF + SEBI)"},
            {"Charge Component": "Total Estimated Regulatory & Brokerage Charges", "Amount (₹)": f"₹{preview.get('total_estimated_charges', 0.0):,.2f}", "Rate / Basis": "Sum of all statutory charges"},
            {"Charge Component": "Estimated Total Cash Debit", "Amount (₹)": f"₹{preview.get('actual_required_funds', debit):,.2f}", "Rate / Basis": "Exact funds needed (Max ₹500.00 Cap)"},
        ]
        st.dataframe(pd.DataFrame(charges_data), use_container_width=True, hide_index=True)

    st.markdown("---")

    # 5. Generate Copyable Manual Order Ticket
    st.markdown("##### 📋 3. Generate Copyable Manual Groww Order Ticket")
    st.caption("Generate a structured plain-text order ticket to copy and manually enter into the official Groww app.")

    c_ticket_action, c_ticket_display = st.columns([1.1, 1.9])

    with c_ticket_action:
        st.markdown("**Ticket Actions:**")
        st.write("Ensure price is verified and risk checks have passed.")
        btn_gen_ticket = st.button("📋 GENERATE GROWW ORDER TICKET", type="primary", use_container_width=True)

        st.markdown(
            """
            <div style="background-color: #1F2937; border-left: 3px solid #10B981; padding: 8px; border-radius: 4px; font-size: 0.75rem; margin-top: 10px;">
                <b style="color: #10B981;">🛡️ SAFETY PRINCIPLE:</b><br>
                NEXTRADE AI <b>never executes orders directly</b>.<br>
                This ticket is for your personal assisted execution in the official Groww mobile app or web portal.
            </div>
            """,
            unsafe_allow_html=True,
        )

    with c_ticket_display:
        if btn_gen_ticket:
            # Refresh available cash immediately before generating ticket
            fresh_portfolio = DashboardClient.get_portfolio()
            fresh_cash_raw = fresh_portfolio.get("cash_balance")
            fresh_funds_status = fresh_portfolio.get("funds_status", "UNKNOWN")

            if fresh_cash_raw is None:
                st.error(
                    f"❌ **TICKET GENERATION BLOCKED:**\n\n"
                    f"Available Groww cash balance is **UNKNOWN / UNAVAILABLE** (`{fresh_funds_status}`).\n"
                    f"Broker Error: {fresh_portfolio.get('error') or 'Groww session is not authenticated or pending daily approval.'}\n\n"
                    f"Actionable BUY instructions and ticket creation are strictly blocked until funds are verified."
                )
            elif not price_verified:
                st.error("❌ Price Verification Required: Please check the box confirming you verified the price in Groww.")
            elif not is_allowed:
                st.error("❌ Ticket Blocked: Order parameters violate risk boundaries (see rejection reasons above).")
            elif debit > float(fresh_cash_raw) and side == "BUY":
                st.error(
                    f"❌ **TICKET BLOCKED — NON-EXECUTABLE:**\n\n"
                    f"- Required Debit: **₹{debit:,.2f}**\n"
                    f"- Freshly Verified Cash: **₹{float(fresh_cash_raw):,.2f}**\n\n"
                    "Actionable BUY instructions are blocked. Deposit funds in Groww or reduce order quantity."
                )
            else:
                ticket_req = {
                    "order": preview_req,
                    "available_cash_balance": float(fresh_cash_raw),
                    "user_notes": "Assisted manual ticket generated via NEXTRADE AI dashboard",
                }
                ticket_resp = DashboardClient.create_groww_manual_ticket(ticket_req)
                if ticket_resp.get("success") and ticket_resp.get("is_executable", True):
                    st.session_state["last_ticket_ref"] = ticket_resp.get("order_reference_id")
                    st.success(
                        f"🎉 **MANUAL TICKET GENERATED (EXECUTABLE):** Ticket Ref: `{ticket_resp.get('order_reference_id')}`\n\n"
                        "Registered in local SQLite audit store. Copy the summary below and place the order in Groww."
                    )
                    st.code(ticket_resp.get("copyable_order_summary", ""), language="text")
                else:
                    st.error(
                        f"❌ **ORDER TICKET IS NON-EXECUTABLE:**\n\n"
                        + "\n".join([f"- {r}" for r in ticket_resp.get("rejection_reasons", [ticket_resp.get("message")])])
                    )
                    # Display the non-executable notice without actionable BUY steps
                    if ticket_resp.get("copyable_order_summary"):
                        st.code(ticket_resp.get("copyable_order_summary", ""), language="text")
        elif "last_ticket_ref" in st.session_state and preview.get("copyable_order_summary"):
            st.info(f"Last Generated Ticket Reference: `{st.session_state['last_ticket_ref']}`")
            st.code(preview.get("copyable_order_summary", ""), language="text")
        else:
            st.info("Click 'Generate Groww Order Ticket' to create an order summary for manual entry.")

    st.markdown("---")

    # 6. Manual Broker Order Reconciliation Workflow
    st.markdown("##### 🔍 4. Manual Broker Order Reconciliation Workflow")
    st.caption("Record an order as broker-confirmed ONLY after you place it in Groww and verify its actual Groww Order ID.")

    c_rec1, c_rec2 = st.columns([1.2, 1.8])

    default_ticket_ref = st.session_state.get("last_ticket_ref", f"TICKET_{sym}_{datetime.now(timezone.utc).strftime('%Y%m%d')}")

    with c_rec1:
        st.markdown("**Reconciliation Inputs:**")
        rec_ticket_ref = st.text_input("Local Ticket Reference ID:", value=default_ticket_ref)
        rec_broker_id = st.text_input("Actual Groww Order ID (from Groww App):", placeholder="e.g. 1000000000123456").strip()
        rec_status = st.selectbox(
            "Groww Order Status Observed:",
            options=["ACKED", "OPEN", "FILLED", "EXECUTED", "CANCELLED"],
            index=0,
            help="Status visible in official Groww 'Orders' screen",
        )
        rec_confirm = st.checkbox(
            "I have verified this Order ID and Status in my official Groww app.",
            value=False,
            help="Mandatory: Order is only recorded as broker-confirmed after your explicit verification.",
        )
        btn_reconcile = st.button("✅ VERIFY & CONFIRM BROKER ORDER", type="secondary", use_container_width=True)

    with c_rec2:
        st.markdown("**Reconciliation Status & Audit Trail:**")
        if btn_reconcile:
            if not rec_confirm:
                st.error("❌ Verification Required: You must verify the Groww Order ID in your official Groww app and check the confirmation box.")
            elif not rec_broker_id:
                st.error("❌ Missing Order ID: Please enter the actual Groww Order ID from your Groww app.")
            else:
                recon_req = {
                    "order_reference_id": rec_ticket_ref,
                    "broker_order_id": rec_broker_id,
                    "user_verified": True,
                    "user_broker_status": rec_status,
                    "notes": f"Manually reconciled from Groww app with status {rec_status}",
                }
                recon_res = DashboardClient.reconcile_groww_manual_order(recon_req)
                if recon_res.get("success"):
                    if recon_res.get("is_broker_confirmed"):
                        st.success(
                            f"🎉 **ORDER CONFIRMED ON BROKER (VERIFIED):**\n\n"
                            f"- Ticket Reference: `{recon_res.get('order_reference_id')}`\n"
                            f"- Groww Order ID: `{recon_res.get('broker_order_id')}`\n"
                            f"- Verified Broker Status: `{recon_res.get('status')}` (`{recon_res.get('reconciliation_state')}`)\n\n"
                            "Verified against Groww broker order history and recorded as `BROKER_CONFIRMED` in audit log."
                        )
                    else:
                        st.warning(
                            f"⚠️ **RECORDED AS USER_REPORTED_UNVERIFIED:**\n\n"
                            f"- Ticket Reference: `{recon_res.get('order_reference_id')}`\n"
                            f"- Entered Order ID: `{recon_res.get('broker_order_id')}`\n"
                            f"- Status: `{recon_res.get('status')}` (`{recon_res.get('reconciliation_state')}`)\n\n"
                            "Notice: This order ID could NOT be verified in Groww broker order records. "
                            "It is NOT marked broker-confirmed."
                        )
                else:
                    st.error(f"❌ Reconciliation failed: {recon_res.get('message')}")
        else:
            st.markdown(
                """
                - **Zero Guesswork:** NEXTRADE AI never guesses whether an order was placed.
                - **User Attestation:** Orders are recorded as confirmed only when you input the broker Order ID.
                - **Cross-Checking:** If Groww API read access is active, the system cross-references `GET /order/list`.
                - **History Separation:** Confirmed broker orders appear in the 'Actual Groww Broker Orders' tab,
                  while unsubmitted tickets stay in 'Local Order Intents'.
                """
            )
