"""NEXTRADE AI - Market Watch View."""

import streamlit as st
import pandas as pd
from dashboard.utils import DashboardClient


def render_market_watch():
    st.subheader("📈 Indian Equity Market Watch")

    col_cat, col_sec, col_refresh = st.columns([1, 1, 1])
    with col_cat:
        category = st.selectbox("Market Segment", ["NIFTY50", "SMALLCAP", "ALL"], index=0)
    with col_sec:
        stocks = DashboardClient.get_universe(category=category)
        sectors = sorted(list(set(s.get("sector", "") for s in stocks)))
        selected_sector = st.selectbox("Sector Filter", ["All Sectors"] + sectors)

    with col_refresh:
        st.write("")
        st.write("")
        refresh = st.button("🔄 Refresh Market Quotes")

    # Filter stocks
    filtered = [
        s for s in stocks
        if selected_sector == "All Sectors" or s.get("sector") == selected_sector
    ]

    st.caption(f"Displaying {len(filtered)} stocks. Prices are simulated/delayed by 15 mins for paper trading.")

    # Build quotes table
    data = []
    for s in filtered[:25]:  # show first 25 for quick rendering
        sym = s["symbol"]
        q = DashboardClient.get_quote(sym)
        data.append(
            {
                "Ticker": s["ticker"],
                "Company Name": s["name"],
                "Sector": s["sector"],
                "Last Price (₹)": q.get("latest_price", 0.0),
                "Change %": f"{q.get('change_percent', 0.0):+.2f}%",
                "Exchange Time": q.get("source_timestamp_ist") or q.get("timestamp_ist", "N/A"),
                "Fetch Time": q.get("fetch_timestamp_ist", "N/A"),
                "Delay": f"{q.get('delay_minutes', 0)}m",
                "Data Age": q.get("data_age_human", f"{q.get('data_age_seconds', 0)}s"),
                "Eligible": "✅ YES" if q.get("is_eligible_for_observation") else "❌ NO",
                "Feed Status": q.get("feed_status", "ONLINE"),
            }
        )

    df_watch = pd.DataFrame(data)
    st.dataframe(df_watch, use_container_width=True, hide_index=True)
