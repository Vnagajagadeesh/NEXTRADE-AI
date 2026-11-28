"""NEXTRADE AI - Streamlit Modern Trading Dashboard.

Modular, professional Indian stock market analysis & paper trading platform.
Features:
- Dark navy and teal financial UI theme
- Real-time simulated market data and technical analysis
- Strict Paper Trading safety controls
- Virtual portfolio management & Indian regulatory fee accounting
"""

import sys
from pathlib import Path

# Ensure project root is always prioritized on sys.path before any local directories
PROJECT_ROOT = Path(__file__).resolve().parent.parent
project_root_str = str(PROJECT_ROOT)
if project_root_str not in sys.path:
    sys.path.insert(0, project_root_str)

dashboard_dir_str = str(Path(__file__).resolve().parent)
# Ensure dashboard dir does not shadow backend packages on sys.path
if sys.path and sys.path[0] == dashboard_dir_str:
    sys.path.pop(0)
    sys.path.insert(0, project_root_str)

import streamlit as st

# Configure page settings
st.set_page_config(
    page_title="NEXTRADE AI | Real Groww Equity Trading",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Import Theme & Styles
from dashboard.config import CUSTOM_CSS, DISCLAIMER_TEXT
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)

# Import Views
from dashboard.views.overview import render_overview
from dashboard.views.ai_research_platform import render_ai_research_platform
from dashboard.views.market_watch import render_market_watch
from dashboard.views.ai_analysis import render_ai_analysis
from dashboard.views.trading_signals import render_trading_signals
from dashboard.views.live_signal_monitor import render_live_signal_monitor
from dashboard.views.order_execution import render_order_execution
from dashboard.views.portfolio import render_portfolio
from dashboard.views.trade_history import render_trade_history
from dashboard.views.performance_analytics import render_performance_analytics
from dashboard.views.risk_management import render_risk_management
from dashboard.views.settings import render_settings

# Sidebar Navigation
with st.sidebar:
    st.markdown(
        """
        <div style="padding: 10px 0 20px 0;">
            <h2 style="color: #00F0FF; margin: 0; font-size: 1.5rem; letter-spacing: 0.05em;">NEXTRADE AI</h2>
            <span style="font-size: 0.75rem; color: #94A3B8; text-transform: uppercase; letter-spacing: 0.1em;">
                Real Groww Equity Platform
            </span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    page = st.radio(
        "Navigation",
        [
            "Overview",
            "🧠 AI Research & Decisions",
            "Market Watch",
            "AI Stock Analysis",
            "Trading Signals",
            "Live Signal Monitor",
            "Groww Order Execution",
            "Portfolio & Holdings",
            "Order & Trade History",
            "Performance Analytics",
            "Risk Management",
            "Settings",
        ],
        index=0,
    )

    # Broker status check
    try:
        from dashboard.utils import DashboardClient
        groww_info = DashboardClient.get_groww_status()
        groww_status_str = "🟢 Active (Authenticated)" if groww_info.get("is_authenticated") else ("🟡 Configured" if groww_info.get("is_configured") else "⚪ Unconnected")
    except Exception:
        groww_status_str = "⚪ Unconnected"

    st.markdown("---")
    st.markdown(
        f"""
        <div style="font-size: 0.78rem; color: #64748B;">
            <b>Mode:</b> REAL TRADING READINESS<br>
            <b>Broker Integration:</b> Groww [{groww_status_str}]<br>
            <b>Live Execution:</b> Guarded (LIVE_TRADING_ENABLED=False)<br>
            <b>Max Trade Cap:</b> ₹500.00 (CNC LIMIT BUY)<br>
            <b>Market:</b> NSE Cash Equity<br>
            <b>Version:</b> 2.0.0
        </div>
        """,
        unsafe_allow_html=True,
    )

# Real Trading Safety Notice Banner
st.markdown(
    """
    <div class="paper-banner" style="border-left: 4px solid #00F0FF;">
        <span>🛡️</span>
        <div><b>REAL TRADING READINESS MODE</b> — Source of truth: Authenticated Groww broker account. Paper/simulated trading is completely removed. Hard safety lock active (<code>LIVE_TRADING_ENABLED=False</code>). Limit ₹500.00 per trade. Zero unattended live execution.</div>
    </div>
    """,
    unsafe_allow_html=True,
)

# Route to selected page
if page == "Overview":
    render_overview()
elif page == "🧠 AI Research & Decisions":
    render_ai_research_platform()
elif page == "Market Watch":
    render_market_watch()
elif page == "AI Stock Analysis":
    render_ai_analysis()
elif page == "Trading Signals":
    render_trading_signals()
elif page == "Live Signal Monitor":
    render_live_signal_monitor()
elif page == "Groww Order Execution":
    render_order_execution()
elif page == "Portfolio & Holdings":
    render_portfolio()
elif page == "Order & Trade History":
    render_trade_history()
elif page == "Performance Analytics":
    render_performance_analytics()
elif page == "Risk Management":
    render_risk_management()
elif page == "Settings":
    render_settings()
