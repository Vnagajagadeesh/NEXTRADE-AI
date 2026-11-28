"""NEXTRADE AI - Real Groww Demat Portfolio & Positions View.

Source of Truth: Actual authenticated Groww broker account.
Never displays simulated holdings or fake portfolio balances.
"""

import streamlit as st
import pandas as pd
from datetime import datetime, timezone, timedelta
from dashboard.utils import DashboardClient


def _format_utc_to_ist(iso_str: str) -> str:
    """Format ISO UTC timestamp string to readable IST display."""
    if not iso_str:
        return "N/A"
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        ist = timezone(timedelta(hours=5, minutes=30))
        dt_ist = dt.astimezone(ist)
        return dt_ist.strftime("%Y-%m-%d %H:%M:%S IST")
    except Exception:
        return str(iso_str)[:19]


def render_portfolio():
    """Renders live equity demat holdings and open CASH positions from Groww."""
    st.subheader("💼 Real Groww Demat Portfolio & Positions")
    st.caption("Live broker holdings and available wallet cash fetched directly from your authenticated Groww account.")

    # 1. Broker Authentication & Telemetry Banner
    groww_status = DashboardClient.get_groww_status()
    is_cfg = groww_status.get("is_configured", False)
    is_auth = groww_status.get("is_authenticated", False)
    token_st = groww_status.get("token_status", "UNKNOWN")

    col_btn, col_info = st.columns([1, 3])
    with col_btn:
        if st.button("🔄 Refresh Groww Data", key="refresh_real_groww_portfolio_btn"):
            st.rerun()

    with col_info:
        if is_auth:
            st.success(
                f"🟢 **CONNECTED:** Authenticated with Groww API. "
                f"Source: `GROWW_BROKER_API` | Token Expiry: {_format_utc_to_ist(groww_status.get('token_expires_at'))}"
            )
        elif token_st == "DAILY_APPROVAL_REQUIRED":
            st.warning(
                "🟡 **GROWW DAILY API APPROVAL REQUIRED (HTTP 403):** "
                "Groww requires a mandatory daily approval via the official Groww mobile app or website each morning. "
                "Please approve the pending API access prompt in your Groww app and refresh this page."
            )
        elif is_cfg:
            st.warning(f"🟡 **GROWW CONFIGURED (RE-AUTH NEEDED):** Status `{token_st}`. Please re-authenticate.")
        else:
            st.error("🔴 **GROWW CREDENTIALS MISSING:** Set `GROWW_API_KEY` and `GROWW_API_SECRET` in `.env`.")

    # 2. Portfolio Valuation KPI Cards
    portfolio = DashboardClient.get_portfolio()
    cash_raw = portfolio.get("cash_balance")
    funds_status = portfolio.get("funds_status", "UNKNOWN")
    total_val = float(portfolio.get("current_portfolio_value", 0.0))
    invested = float(portfolio.get("invested_capital", 0.0))
    unrealized = float(portfolio.get("total_unrealized_pnl", 0.0))
    ret_pct = float(portfolio.get("total_return_percent", 0.0))
    positions_count = int(portfolio.get("positions_count", 0))

    if portfolio.get("error"):
        st.error(f"⚠️ **Broker Data Notice:** {portfolio.get('error')}")

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric("Total Demat Valuation", f"₹{total_val:,.2f}")
    with col2:
        if cash_raw is None:
            st.metric("Available Groww Cash", f"⚠️ UNAVAILABLE ({funds_status})")
        else:
            st.metric("Available Groww Cash", f"₹{float(cash_raw):,.2f}")
    with col3:
        st.metric("Invested in Holdings", f"₹{invested:,.2f}")
    with col4:
        st.metric("Unrealized P&L", f"{'+' if unrealized >= 0 else ''}₹{unrealized:,.2f}", f"{ret_pct:+.2f}%")

    st.markdown("---")

    # 3. Demat Holdings Section
    st.markdown("##### 📦 Actual Equity Demat Holdings (Groww)")
    holdings_res = DashboardClient.get_groww_holdings()

    if not holdings_res.get("success", False):
        st.error(
            f"❌ **Failed to load Demat Holdings:** {holdings_res.get('message', 'Unknown error')} "
            f"*(Status: `{holdings_res.get('status', 'ERROR')}`)*"
        )
    else:
        holdings = holdings_res.get("data", [])
        if not holdings:
            st.info("ℹ️ **Zero Demat Holdings in Groww Account.** (Confirmed live response from `GrowwAPI.get_holdings_for_user()`).")
        else:
            h_rows = []
            for h in holdings:
                sym = h.get("trading_symbol") or h.get("tradingSymbol") or h.get("symbol", "N/A")
                isin = h.get("isin", "N/A")
                qty = float(h.get("quantity", 0))
                avg_p = float(h.get("average_price", 0.0))
                ltp = float(h.get("ltp", h.get("current_price", avg_p)))
                mkt_val = float(h.get("current_value", qty * ltp))
                pnl = float(h.get("pnl", mkt_val - (qty * avg_p)))
                pnl_pct = (pnl / (qty * avg_p) * 100) if (qty * avg_p) > 0 else 0.0

                h_rows.append(
                    {
                        "Trading Symbol": sym,
                        "ISIN": isin,
                        "Quantity": f"{qty:,.0f}" if qty.is_integer() else f"{qty:,.2f}",
                        "Avg Price (₹)": f"₹{avg_p:,.2f}",
                        "LTP (₹)": f"₹{ltp:,.2f}",
                        "Current Value (₹)": f"₹{mkt_val:,.2f}",
                        "Total P&L (₹)": f"{'+' if pnl >= 0 else ''}₹{pnl:,.2f}",
                        "Return %": f"{'+' if pnl_pct >= 0 else ''}{pnl_pct:.2f}%",
                    }
                )
            st.dataframe(pd.DataFrame(h_rows), use_container_width=True, hide_index=True)

    st.markdown("---")

    # 4. Open CASH Positions Section
    st.markdown("##### ⚡ Live Open CASH Trading Positions")
    positions_res = DashboardClient.get_groww_positions(segment="CASH")

    if not positions_res.get("success", False):
        st.error(
            f"❌ **Failed to load Open Positions:** {positions_res.get('message', 'Unknown error')} "
            f"*(Status: `{positions_res.get('status', 'ERROR')}`)*"
        )
    else:
        positions = positions_res.get("positions", [])
        if not positions:
            st.info("ℹ️ **Zero Open CASH Positions.** (Confirmed live response from `GrowwAPI.get_positions_for_user(segment='CASH')`).")
        else:
            p_rows = []
            for pos in positions:
                sym = pos.get("trading_symbol") or pos.get("tradingSymbol", "N/A")
                seg = pos.get("segment", "CASH")
                exch = pos.get("exchange", "NSE")
                qty = float(pos.get("quantity", 0))
                price = float(pos.get("average_price", 0.0))
                realised = float(pos.get("realised_pnl", 0.0))
                unrealised = float(pos.get("unrealised_pnl", 0.0))

                p_rows.append(
                    {
                        "Trading Symbol": sym,
                        "Segment": seg,
                        "Exchange": exch,
                        "Net Quantity": f"{qty:,.0f}" if qty.is_integer() else f"{qty:,.2f}",
                        "Net Price (₹)": f"₹{price:,.2f}",
                        "Realised P&L (₹)": f"{'+' if realised >= 0 else ''}₹{realised:,.2f}",
                        "Unrealised P&L (₹)": f"{'+' if unrealised >= 0 else ''}₹{unrealised:,.2f}",
                    }
                )
            st.dataframe(pd.DataFrame(p_rows), use_container_width=True, hide_index=True)

    st.markdown("---")
    st.caption("🛡️ **Source of Truth:** All holdings, wallet cash, and position records are queried live from api.groww.in. Zero simulated balances.")
