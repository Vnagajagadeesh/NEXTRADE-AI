"""NEXTRADE AI - Real Groww Trade & Order History View.

Clearly distinguishes:
1. Actual Groww Broker Orders (Confirmed by Groww API).
2. Local Registered Order Intents & Uncertain Submissions (SQLite Persistent Store).
Local intents are NEVER displayed as broker-confirmed orders.
"""

import streamlit as st
import pandas as pd
from dashboard.utils import DashboardClient
from datetime import datetime, timezone, timedelta


def _format_utc_to_ist(iso_str: str) -> str:
    if not iso_str:
        return "N/A"
    try:
        dt = datetime.fromisoformat(str(iso_str).replace("Z", "+00:00"))
        ist = timezone(timedelta(hours=5, minutes=30))
        return dt.astimezone(ist).strftime("%Y-%m-%d %H:%M:%S IST")
    except Exception:
        return str(iso_str)[:19]


def render_trade_history():
    st.subheader("📜 Real Groww Order & Trade History Audit")
    st.caption("Strict separation between broker-confirmed orders and local client order intents.")

    col_btn, col_info = st.columns([1, 3])
    with col_btn:
        if st.button("🔄 Refresh Orders", key="refresh_real_orders_btn"):
            st.rerun()

    tab_broker, tab_local = st.tabs([
        "🟢 Actual Groww Broker Orders (Confirmed)",
        "📋 Local Assisted Tickets & Reconciliation Audit",
    ])

    # 1. Broker Confirmed Orders Tab
    with tab_broker:
        st.markdown("##### 📦 Broker-Confirmed Orders (Queried via Groww API)")
        trades = DashboardClient.get_trades(limit=100)

        if not trades:
            st.info("ℹ️ **Zero Executed Orders Found on Groww.** (No equity orders returned by `GrowwAPI.get_order_list(segment='CASH')`).")
        else:
            rows = []
            for t in trades:
                order_id = t.get("order_id") or t.get("trade_id", "N/A")
                sym = t.get("symbol", "N/A")
                side = t.get("side", "BUY")
                qty = t.get("quantity", 0)
                price = float(t.get("price", 0.0))
                turnover = float(t.get("gross_amount", qty * price))
                status = t.get("broker_status", "ACKED")
                source = t.get("source", "GROWW_BROKER_API")
                time_str = _format_utc_to_ist(t.get("executed_at", ""))

                rows.append(
                    {
                        "Groww Order ID": order_id,
                        "Symbol": sym,
                        "Side": side,
                        "Quantity": qty,
                        "Price (₹)": f"₹{price:,.2f}",
                        "Turnover (₹)": f"₹{turnover:,.2f}",
                        "Broker Status": status,
                        "Source": source,
                        "Timestamp (IST)": time_str,
                    }
                )
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    # 2. Local Intents & Uncertain Submissions Tab
    with tab_local:
        st.markdown("##### 📋 Local Assisted Tickets & Reconciliation States (Persistent SQLite Audit)")
        st.caption("Tracks locally generated order tickets, safety lock assertions, and manual reconciliation states. Unconfirmed tickets are unsubmitted and NOT broker orders.")

        intents = DashboardClient.get_local_order_intents(limit=50)
        if not intents:
            st.info("ℹ️ **Zero Local Order Tickets Registered.** (No entries in `data/groww_order_intents.db`).")
        else:
            intent_rows = []
            for i in intents:
                raw_status = i.get("status", "UNKNOWN")
                if raw_status == "MANUAL_TICKET_GENERATED":
                    display_status = "📋 TICKET_GENERATED (Unsubmitted)"
                elif raw_status == "BROKER_CONFIRMED":
                    display_status = "🟢 BROKER_CONFIRMED (API Verified)"
                elif raw_status == "USER_REPORTED_UNVERIFIED":
                    display_status = "⚠️ USER_REPORTED_UNVERIFIED (Broker Unconfirmed)"
                else:
                    display_status = raw_status
                intent_rows.append(
                    {
                        "Ticket Reference ID": i.get("order_reference_id"),
                        "Symbol": i.get("trading_symbol"),
                        "Side": i.get("transaction_type"),
                        "Quantity": i.get("quantity"),
                        "Limit Price (₹)": f"₹{float(i.get('limit_price', 0.0)):,.2f}",
                        "Total Debit (₹)": f"₹{float(i.get('total_debit', 0.0)):,.2f}",
                        "Audit Status": display_status,
                        "Reconciliation State": i.get("reconciliation_state", "NONE"),
                        "Groww Order ID": i.get("broker_order_id") or "Unsubmitted / Pending Verification",
                        "Created (IST)": _format_utc_to_ist(i.get("created_at_utc")),
                    }
                )
            st.dataframe(pd.DataFrame(intent_rows), use_container_width=True, hide_index=True)

    st.markdown("---")
    st.caption("🛡️ **Data Integrity Guarantee:** Local client order intents are strictly isolated and never labeled as broker-confirmed orders.")
