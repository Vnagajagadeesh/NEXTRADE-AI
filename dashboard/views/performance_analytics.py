"""NEXTRADE AI - Performance Analytics & Strategy Comparison View."""

import streamlit as st
import pandas as pd
from dashboard.utils import DashboardClient


def render_performance_analytics():
    st.subheader("📊 Quantitative Performance Analytics & Benchmarks")

    perf = DashboardClient.get_extended_performance()
    fin = perf.get("financial_summary", {})
    risk_m = perf.get("risk_adjusted_metrics", {})
    samples = perf.get("sample_size", {})

    # 1. Sample Size Honesty Alert
    if not perf.get("is_sample_sufficient", True):
        st.warning(f"⚠️ **HONEST REPORTING NOTICE:** {perf.get('sample_warning')}")

    # Top KPI Metrics Cards
    col1, col2, col3, col4, col5 = st.columns(5)
    col1.metric("Win Rate", f"{risk_m.get('win_rate_percent', 0.0):.1f}%")
    col2.metric("Profit Factor", f"{risk_m.get('profit_factor', 0.0):.2f}")
    col3.metric("Max Drawdown", f"{risk_m.get('max_drawdown_percent', 0.0):.2f}%")
    col4.metric(
        "Sharpe Ratio",
        f"{risk_m.get('annualized_sharpe_ratio'):.2f}" if risk_m.get("annualized_sharpe_ratio") is not None else "N/A (Few trades)",
    )
    col5.metric("Net Realized P&L", f"₹{fin.get('net_realized_pnl', 0.0):,.2f}")

    tab_overview, tab_strategy_comp, tab_daily_report, tab_walk_forward = st.tabs(
        [
            "📈 Risk & Capital Analytics",
            "⚔️ 4-Way Strategy Comparison",
            "📅 Daily Monitoring Report",
            "🔬 Phase 13 Out-of-Sample Walk-Forward Validation",
        ]
    )

    with tab_overview:
        c1, c2 = st.columns(2)
        with c1:
            st.markdown("##### 💼 Capital Valuation & P&L Attribution")
            st.markdown(
                f"""
                - **Initial Capital:** ₹{fin.get('initial_capital', 1000.0):,.2f}
                - **Current Portfolio Value:** ₹{fin.get('current_portfolio_value', 1000.0):,.2f}
                - **Available Virtual Cash:** ₹{fin.get('available_cash', 1000.0):,.2f}
                - **Active Holdings Value:** ₹{fin.get('current_holdings_value', 0.0):,.2f}
                - **Total Net Return:** {fin.get('total_return_percent', 0.0):+.2f}%
                - **Unrealized P&L:** ₹{fin.get('unrealized_pnl', 0.0):,.2f}
                - **Gross Realized P&L:** ₹{fin.get('gross_realized_pnl', 0.0):,.2f}
                - **Total Transaction Costs Paid:** ₹{fin.get('total_charges_paid', 0.0):,.2f}
                """
            )

        with c2:
            st.markdown("##### 🛡️ Risk-Adjusted Statistical Ratios")
            st.markdown(
                f"""
                - **Closed P&L Trades:** {samples.get('closed_pnl_trades', 0)} ({samples.get('winning_trades', 0)}W / {samples.get('losing_trades', 0)}L)
                - **Average Winning Trade:** ₹{risk_m.get('average_win_inr', 0.0):,.2f}
                - **Average Losing Trade:** ₹{risk_m.get('average_loss_inr', 0.0):,.2f}
                - **Payoff Ratio (Win / Loss):** {risk_m.get('payoff_ratio', 0.0):.2f}
                - **Max Drawdown Amount:** ₹{risk_m.get('max_drawdown_amount_inr', 0.0):,.2f}
                - **Annualized Sharpe Ratio (Rf=6.5%):** {risk_m.get('annualized_sharpe_ratio') if risk_m.get('annualized_sharpe_ratio') is not None else 'N/A'}
                - **Annualized Sortino Ratio:** {risk_m.get('annualized_sortino_ratio') if risk_m.get('annualized_sortino_ratio') is not None else 'N/A'}
                """
            )

        # Symbol-wise performance breakdown
        sym_perf = perf.get("symbol_wise_performance", {})
        if sym_perf:
            st.markdown("##### 🏷️ Symbol-Wise Performance Attribution")
            sym_rows = []
            for s, sdata in sym_perf.items():
                sym_rows.append(
                    {
                        "Symbol": s.replace(".NS", ""),
                        "Orders": sdata.get("total_trades", 0),
                        "Shares Traded": sdata.get("total_volume", 0),
                        "Win / Loss": f"{sdata.get('winning_trades', 0)}W / {sdata.get('losing_trades', 0)}L",
                        "Gross P&L (₹)": f"₹{sdata.get('gross_realized_pnl', 0.0):,.2f}",
                        "Charges (₹)": f"₹{sdata.get('total_charges', 0.0):,.2f}",
                        "Net Realized P&L (₹)": f"₹{sdata.get('net_realized_pnl', 0.0):,.2f}",
                    }
                )
            st.dataframe(pd.DataFrame(sym_rows), use_container_width=True, hide_index=True)

    with tab_strategy_comp:
        st.markdown("##### ⚔️ Standardized Multi-Strategy Benchmark (Identical Data & Costs)")
        st.caption(
            "Compares 4 strategies evaluated on identical historical bars, 0.05% slippage, and complete Indian equity regulatory costs (STT, GST, SEBI, Stamp Duty)."
        )

        col_b1, col_b2 = st.columns([3, 2])
        with col_b1:
            comp_sym = st.selectbox(
                "Benchmark Stock",
                ["RELIANCE.NS", "TCS.NS", "INFY.NS", "HDFCBANK.NS", "ITC.NS"],
                index=0,
            )
        with col_b2:
            comp_period = st.selectbox("Benchmark Horizon", ["1y", "6mo", "2y"], index=0)

        with st.spinner("Executing standardized comparative backtests..."):
            try:
                comp_data = DashboardClient.get_strategy_comparison(symbol=comp_sym, period=comp_period)
                cmatrix = comp_data.get("comparison_matrix", [])
                if cmatrix:
                    comp_rows = []
                    for row in cmatrix:
                        comp_rows.append(
                            {
                                "Strategy": row.get("strategy_name"),
                                "Category": row.get("category"),
                                "Total Return%": f"{row.get('total_return_pct', 0.0):+.2f}%",
                                "Alpha vs B&H": f"{row.get('alpha_vs_bnh_pct', 0.0):+.2f}%",
                                "Win Rate%": f"{row.get('win_rate_pct', 0.0):.1f}%",
                                "Profit Factor": f"{row.get('profit_factor', 0.0):.2f}",
                                "Max DD%": f"{row.get('max_drawdown_pct', 0.0):.2f}%",
                                "Sharpe (Rf=6.5%)": f"{row.get('sharpe_ratio', 0.0):.2f}",
                                "Trades": row.get("trades_count", 0),
                                "Total Fees (₹)": f"₹{row.get('total_fees_paid', 0.0):,.2f}",
                            }
                        )
                    st.dataframe(pd.DataFrame(comp_rows), use_container_width=True, hide_index=True)
            except Exception as e:
                st.error(f"Error executing strategy comparison: {str(e)}")

    with tab_daily_report:
        st.markdown("##### 📅 Consolidated Daily Paper Trading Operational Report")
        st.caption("End-of-day compliance, data-source hygiene, risk-limit utilization, and activity summary.")

        dreport = DashboardClient.get_daily_report()
        ms = dreport.get("market_session", {})
        dact = dreport.get("daily_trading_activity", {})
        sigact = dreport.get("signals_activity", {})
        risk_c = dreport.get("risk_and_compliance", {})

        dc1, dc2, dc3, dc4 = st.columns(4)
        dc1.metric("Market Status", ms.get("status", "CLOSED"))
        dc2.metric("Orders Today", dact.get("orders_submitted", 0))
        dc3.metric("Daily Net P&L", f"₹{dact.get('daily_net_realized_pnl', 0.0):,.2f}")
        dc4.metric("Loss Limit Used", f"{risk_c.get('daily_loss_limit_utilization_pct', 0.0):.1f}%")

        st.markdown("###### 📡 Data Feed & Session Provenance")
        st.info(f"**Data Source:** {ms.get('feed_provenance')} | **Exchange:** {ms.get('exchange', 'NSE')} | **IST Time:** {ms.get('current_time_ist')}")

        warnings = dreport.get("data_quality_warnings", [])
        if warnings:
            st.markdown("###### ⚠️ Feed Health & Data Quality Warnings")
            for w in warnings:
                st.warning(w)

        st.markdown("###### 🛡️ Risk & Safety Compliance Status")
        st.markdown(
            f"""
            - **Emergency Stop Active:** {'🚨 YES (HALTED)' if risk_c.get('emergency_stop_active') else '✅ NO (NORMAL)'}
            - **Daily Loss Limit:** ₹{risk_c.get('daily_loss_limit_inr', 200.0):,.2f} (Current Loss: ₹{risk_c.get('current_daily_net_loss', 0.0):,.2f})
            - **Max Capital Allocation Per Trade:** {risk_c.get('max_capital_per_trade_percent', 25.0)}%
            - **Max Portfolio Drawdown Breaker:** {risk_c.get('max_portfolio_drawdown_percent', 10.0)}%
            """
        )

    with tab_walk_forward:
        st.markdown("##### 🔬 Phase 13 Out-of-Sample Walk-Forward Profitability Validation")
        st.caption(
            "Performs rolling walk-forward backtesting (strictly out-of-sample). "
            "Applies Phase 12.2 Indian equity statutory fees (Groww brokerage, STT 0.1%, NSE, IPF, SEBI, stamp duty, GST, and slippage). "
            "Evaluates whether a true net positive edge exists over 5 standard baselines."
        )

        wf_col1, wf_col2, wf_col3 = st.columns([2, 2, 1])
        with wf_col1:
            wf_sym = st.selectbox(
                "NSE Equity Symbol",
                ["TATASTEEL", "RELIANCE", "INFY", "WIPRO", "ICICIBANK", "SBIN", "TCS"],
                key="wf_sym_sel",
            )
        with wf_col2:
            wf_period = st.selectbox("Historical Lookback Window", ["6mo", "1y", "2y"], index=1, key="wf_period_sel")
        with wf_col3:
            st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
            run_wf = st.button("🚀 Run Walk-Forward Audit", key="run_wf_btn", use_container_width=True)

        if run_wf or f"wf_res_{wf_sym}" in st.session_state:
            with st.spinner(f"Executing chronological walk-forward backtest for {wf_sym}..."):
                try:
                    wf_data = DashboardClient.run_walk_forward_evaluation(
                        symbol=wf_sym,
                        period=wf_period,
                        train_window=60,
                        test_window=20,
                    )
                    st.session_state[f"wf_res_{wf_sym}"] = wf_data
                except Exception as e:
                    st.error(f"Error executing walk-forward validation: {str(e)}")
                    wf_data = st.session_state.get(f"wf_res_{wf_sym}")

            if wf_data:
                verdict = wf_data.get("verdict", "NO_EDGE_FOUND")
                statement = wf_data.get("summary_statement", "")

                if verdict == "VALIDATED_POSITIVE_EDGE":
                    st.success(f"🏆 **VERDICT: {verdict}**\n\n{statement}")
                elif verdict == "PROMISING_UNPROVEN":
                    st.info(f"⚡ **VERDICT: {verdict}**\n\n{statement}")
                else:
                    st.warning(f"⚠️ **VERDICT: {verdict}**\n\n{statement}")

                strat = wf_data.get("strategy_ensemble", {})
                bases = wf_data.get("baselines", {})

                # Comparison Table across 5 Baselines
                st.markdown("###### 📊 5-Way Out-of-Sample Performance Comparison")
                rows = [
                    {
                        "Strategy / Baseline": "🔬 Strategy Ensemble (OOS)",
                        "Net Return (%)": f"{strat.get('net_return_pct', 0.0):+.2f}%",
                        "Net Expectancy / Trade": f"₹{strat.get('net_expectancy_per_trade', 0.0):,.2f}",
                        "Win Rate (%)": f"{strat.get('win_rate_pct', 0.0):.1f}%",
                        "Profit Factor": f"{strat.get('profit_factor', 0.0):.2f}",
                        "Max Drawdown (%)": f"{strat.get('max_drawdown_pct', 0.0):.2f}%",
                        "Sharpe Ratio": f"{strat.get('sharpe_ratio', 0.0):.2f}",
                        "Total Fees Paid": f"₹{strat.get('total_fees_paid', 0.0):,.2f}",
                    },
                    {
                        "Strategy / Baseline": "📈 Buy & Hold (Net)",
                        "Net Return (%)": f"{bases.get('buy_and_hold_net_return_pct', 0.0):+.2f}%",
                        "Net Expectancy / Trade": "N/A (1 Hold)",
                        "Win Rate (%)": "N/A",
                        "Profit Factor": "N/A",
                        "Max Drawdown (%)": "Market DD",
                        "Sharpe Ratio": "Benchmark",
                        "Total Fees Paid": "2 Legs Only",
                    },
                    {
                        "Strategy / Baseline": "⚡ Baseline EMA Crossover",
                        "Net Return (%)": f"{bases.get('ema_crossover_strategy', {}).get('net_return_pct', 0.0):+.2f}%",
                        "Net Expectancy / Trade": f"₹{bases.get('ema_crossover_strategy', {}).get('net_expectancy_per_trade', 0.0):,.2f}",
                        "Win Rate (%)": f"{bases.get('ema_crossover_strategy', {}).get('win_rate_pct', 0.0):.1f}%",
                        "Profit Factor": f"{bases.get('ema_crossover_strategy', {}).get('profit_factor', 0.0):.2f}",
                        "Max Drawdown (%)": f"{bases.get('ema_crossover_strategy', {}).get('max_drawdown_pct', 0.0):.2f}%",
                        "Sharpe Ratio": f"{bases.get('ema_crossover_strategy', {}).get('sharpe_ratio', 0.0):.2f}",
                        "Total Fees Paid": f"₹{bases.get('ema_crossover_strategy', {}).get('total_fees_paid', 0.0):,.2f}",
                    },
                    {
                        "Strategy / Baseline": "🔄 Baseline RSI Reversion",
                        "Net Return (%)": f"{bases.get('rsi_strategy', {}).get('net_return_pct', 0.0):+.2f}%",
                        "Net Expectancy / Trade": f"₹{bases.get('rsi_strategy', {}).get('net_expectancy_per_trade', 0.0):,.2f}",
                        "Win Rate (%)": f"{bases.get('rsi_strategy', {}).get('win_rate_pct', 0.0):.1f}%",
                        "Profit Factor": f"{bases.get('rsi_strategy', {}).get('profit_factor', 0.0):.2f}",
                        "Max Drawdown (%)": f"{bases.get('rsi_strategy', {}).get('max_drawdown_pct', 0.0):.2f}%",
                        "Sharpe Ratio": f"{bases.get('rsi_strategy', {}).get('sharpe_ratio', 0.0):.2f}",
                        "Total Fees Paid": f"₹{bases.get('rsi_strategy', {}).get('total_fees_paid', 0.0):,.2f}",
                    },
                    {
                        "Strategy / Baseline": "🛡️ No-Trade Baseline",
                        "Net Return (%)": "0.00%",
                        "Net Expectancy / Trade": "₹0.00",
                        "Win Rate (%)": "0.0%",
                        "Profit Factor": "0.00",
                        "Max Drawdown (%)": "0.00%",
                        "Sharpe Ratio": "0.00",
                        "Total Fees Paid": "₹0.00",
                    },
                ]
                st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
                st.caption("ℹ️ NIFTY 50 Benchmark return over same period: " f"{bases.get('nifty_benchmark_return_pct', 0.0):+.2f}%")


