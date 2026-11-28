"""NEXTRADE AI - Dashboard Views & Integration Test Suite.

Verifies:
1. Clean import of all 11 Streamlit dashboard view modules.
2. Presence and callability of all required DashboardClient methods.
3. Graceful handling of backend responses and error states.
"""

import pytest
from dashboard.utils import DashboardClient


def test_dashboard_client_required_methods():
    """Verifies that all DashboardClient methods required across the 11 dashboard pages exist."""
    required_methods = [
        "is_api_alive",
        "get_portfolio",
        "execute_order",
        "get_trades",
        "get_risk_status",
        "toggle_emergency_stop",
        "get_quote",
        "get_history",
        "get_indicators",
        "get_ai_prediction",
        "get_market_session",
        "get_universe",
        "get_signal",
        "get_signal_history",
        "get_signals",
        "get_automated_trading_status",
        "toggle_automated_trading",
        "run_automated_cycle",
        "get_extended_performance",
        "get_strategy_comparison",
        "get_daily_report",
        "get_feed_health",
        "get_observation_status",
        "get_phase7_progress",
        "get_observation_progress",
        "get_observation_snapshots",
        "record_snapshot_today",
        "evaluate_outcomes",
        "evaluate_signal_outcomes",
        "reset_portfolio",
        "get_market_signals",
        "get_monitor_history",
        "get_monitor_status",
        "get_market_overview",
        "preview_groww_order",
        "get_groww_order_capabilities",
        "get_advanced_opportunity",
        "run_walk_forward_evaluation",
    ]

    for m in required_methods:
        assert hasattr(DashboardClient, m), f"DashboardClient missing required method: {m}"
        assert callable(getattr(DashboardClient, m)), f"DashboardClient attribute is not callable: {m}"


def test_import_all_11_dashboard_views():
    """Verifies that all 11 real trading dashboard views can be imported without circular or syntax errors."""
    from dashboard.views.overview import render_overview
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

    views = [
        render_overview,
        render_market_watch,
        render_ai_analysis,
        render_trading_signals,
        render_live_signal_monitor,
        render_order_execution,
        render_portfolio,
        render_trade_history,
        render_performance_analytics,
        render_risk_management,
        render_settings,
    ]

    assert len(views) == 11
    for v in views:
        assert callable(v)


def test_real_order_execution_view_contract():
    """Explicitly tests the Real Groww Order Execution DashboardClient contract."""
    from dashboard.utils import DashboardClient
    from dashboard.views.order_execution import render_order_execution

    assert hasattr(DashboardClient, "preview_groww_order")
    assert hasattr(DashboardClient, "verify_groww_pre_submission")
    assert hasattr(DashboardClient, "execute_groww_order")
    assert hasattr(DashboardClient, "reconcile_groww_order")
    assert hasattr(DashboardClient, "get_groww_order_capabilities")
    assert callable(render_order_execution)


def test_overview_view_renders_with_various_funds_states():
    """Verify render_overview() renders safely with None cash, 0.0 cash, and positive cash without NameError."""
    from unittest.mock import patch, MagicMock
    from dashboard.views.overview import render_overview

    def mock_columns(spec):
        n = spec if isinstance(spec, int) else len(spec)
        return [MagicMock() for _ in range(n)]

    # 1. cash_balance is None (e.g. DAILY_APPROVAL_REQUIRED)
    with patch("dashboard.views.overview.st") as mock_st, \
         patch("dashboard.views.overview.DashboardClient") as mock_client:
        mock_client.get_groww_status.return_value = {"is_authenticated": False, "token_status": "DAILY_APPROVAL_REQUIRED"}
        mock_client.get_market_session.return_value = {"is_open": False, "status": "CLOSED", "current_time_ist": "09:15 AM"}
        mock_client.get_portfolio.return_value = {
            "current_portfolio_value": 1000.0,
            "cash_balance": None,
            "funds_status": "DAILY_APPROVAL_REQUIRED",
            "funds_retrieved_at": "2026-11-25T03:40:00Z",
            "invested_capital": 1000.0,
            "total_unrealized_pnl": 0.0,
            "total_return_percent": 0.0,
            "positions_count": 1,
        }
        mock_client.get_risk_status.return_value = {}
        mock_st.columns.side_effect = mock_columns
        render_overview()

    # 2. cash_balance == 0.0 (Verified zero)
    with patch("dashboard.views.overview.st") as mock_st, \
         patch("dashboard.views.overview.DashboardClient") as mock_client:
        mock_client.get_groww_status.return_value = {"is_authenticated": True, "token_status": "AUTHENTICATED"}
        mock_client.get_market_session.return_value = {"is_open": True, "status": "OPEN", "current_time_ist": "09:30 AM"}
        mock_client.get_portfolio.return_value = {
            "current_portfolio_value": 1000.0,
            "cash_balance": 0.0,
            "funds_status": "VERIFIED",
            "funds_retrieved_at": "2026-11-25T03:45:00Z",
            "invested_capital": 1000.0,
            "total_unrealized_pnl": 0.0,
            "total_return_percent": 0.0,
            "positions_count": 1,
        }
        mock_client.get_risk_status.return_value = {}
        mock_st.columns.side_effect = mock_columns
        render_overview()

    # 3. cash_balance == 115.0 (Verified positive cash)
    with patch("dashboard.views.overview.st") as mock_st, \
         patch("dashboard.views.overview.DashboardClient") as mock_client:
        mock_client.get_groww_status.return_value = {"is_authenticated": True, "token_status": "AUTHENTICATED"}
        mock_client.get_market_session.return_value = {"is_open": True, "status": "OPEN", "current_time_ist": "09:30 AM"}
        mock_client.get_portfolio.return_value = {
            "current_portfolio_value": 1115.0,
            "cash_balance": 115.0,
            "funds_status": "VERIFIED",
            "funds_retrieved_at": "2026-11-25T03:45:00Z",
            "invested_capital": 1000.0,
            "total_unrealized_pnl": 0.0,
            "total_return_percent": 0.0,
            "positions_count": 1,
        }
        mock_client.get_risk_status.return_value = {}
        mock_st.columns.side_effect = mock_columns
        render_overview()


