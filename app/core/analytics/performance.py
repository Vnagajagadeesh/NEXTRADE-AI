"""NEXTRADE AI - Quantitative Performance Analytics Engine.

Calculates institutional risk and return metrics:
- Net Realized & Unrealized P&L
- Profit Factor, Payoff Ratio, Win Rate
- Maximum Drawdown (absolute and percentage)
- Annualized Sharpe and Sortino Ratios (with RBI 6.5% risk-free benchmark)
- Detailed Indian transaction costs & slippage tracking
- Strategy-wise and Symbol-wise performance attribution
- Honest sample size validation to prevent deceptive small-sample conclusions.
"""

from typing import Dict, Any, List, Optional
import numpy as np
from sqlalchemy.orm import Session

from app.models.trade import Trade
from app.models.portfolio import Portfolio, Position
from app.models.signal import SignalRecord
from app.core.execution.paper_engine import PaperExecutionEngine


class PerformanceAnalyticsCalculator:
    """Calculates comprehensive portfolio and strategy performance metrics."""

    RISK_FREE_RATE_ANNUAL = 0.065  # RBI 91-day T-Bill rate: 6.5%
    MIN_TRADES_FOR_STATISTICAL_SIGNIFICANCE = 5

    @classmethod
    def calculate_extended_metrics(cls, db: Session) -> Dict[str, Any]:
        """Compute extended risk-adjusted performance metrics for paper portfolio."""
        portfolio = PaperExecutionEngine.get_or_create_primary_portfolio(db)

        trades = db.query(Trade).order_by(Trade.executed_at.asc()).all()
        positions = db.query(Position).filter(Position.portfolio_id == portfolio.id).all()
        signals = db.query(SignalRecord).all()

        total_trades = len(trades)
        closed_pnl_trades = [t for t in trades if t.realized_pnl is not None and t.realized_pnl != 0.0]
        n_closed = len(closed_pnl_trades)

        # 1. Honest Sample Size Assessment
        is_sample_sufficient = n_closed >= cls.MIN_TRADES_FOR_STATISTICAL_SIGNIFICANCE
        sample_warning = (
            None
            if is_sample_sufficient
            else f"Sample size too small ({n_closed}/{cls.MIN_TRADES_FOR_STATISTICAL_SIGNIFICANCE} closed trades). Risk-adjusted ratios require at least {cls.MIN_TRADES_FOR_STATISTICAL_SIGNIFICANCE} closed trades for statistical validity."
        )

        # 2. P&L and Win/Loss Metrics
        winning_trades = [t.realized_pnl for t in closed_pnl_trades if t.realized_pnl > 0]
        losing_trades = [t.realized_pnl for t in closed_pnl_trades if t.realized_pnl < 0]

        total_gross_gain = float(sum(winning_trades))
        total_gross_loss = float(abs(sum(losing_trades)))

        win_count = len(winning_trades)
        loss_count = len(losing_trades)
        scratch_count = total_trades - win_count - loss_count

        win_rate = round((win_count / n_closed * 100.0), 2) if n_closed > 0 else 0.0
        avg_win = round(float(np.mean(winning_trades)), 2) if win_count > 0 else 0.0
        avg_loss = round(float(np.mean(losing_trades)), 2) if loss_count > 0 else 0.0
        payoff_ratio = round(abs(avg_win / avg_loss), 2) if avg_loss != 0.0 else (round(avg_win, 2) if avg_win > 0 else 0.0)

        # Mathematical Expectancy per Trade: (Win Rate * Avg Win) - (Loss Rate * |Avg Loss|)
        if n_closed > 0:
            win_prob = win_count / n_closed
            loss_prob = loss_count / n_closed
            expectancy_per_trade_inr = round((win_prob * avg_win) - (loss_prob * abs(avg_loss)), 2)
        else:
            expectancy_per_trade_inr = 0.0

        # Profit Factor
        if total_gross_loss > 0:
            profit_factor = round(total_gross_gain / total_gross_loss, 2)
        elif total_gross_gain > 0:
            profit_factor = 99.99  # No losses yet
        else:
            profit_factor = 0.0

        # 3. Transaction Costs Breakdown
        total_brokerage = float(sum(t.brokerage or 0.0 for t in trades))
        total_stt = float(sum(t.stt or 0.0 for t in trades))
        total_exchange = float(sum(t.exchange_charges or 0.0 for t in trades))
        total_gst = float(sum(t.gst or 0.0 for t in trades))
        total_sebi = float(sum(t.sebi_charges or 0.0 for t in trades))
        total_stamp = float(sum(t.stamp_duty or 0.0 for t in trades))
        total_charges = float(sum(t.total_charges or 0.0 for t in trades))

        # Realized P&L (Gross vs Net of transaction charges)
        gross_realized_pnl = float(sum(t.realized_pnl or 0.0 for t in trades))
        net_realized_pnl = round(gross_realized_pnl - total_charges, 2)

        # Unrealized P&L across currently held positions
        total_unrealized_pnl = round(float(sum(p.unrealized_pnl or 0.0 for p in positions if p.quantity > 0)), 2)
        current_holdings_value = float(sum(p.quantity * (p.current_price or p.average_price) for p in positions if p.quantity > 0))
        current_portfolio_value = round(portfolio.cash_balance + current_holdings_value, 2)
        total_return_pct = round(((current_portfolio_value - portfolio.initial_capital) / portfolio.initial_capital) * 100.0, 2)

        # 4. Maximum Drawdown Calculation (over chronological trade equity curve)
        running_cash = portfolio.initial_capital
        peak_equity = running_cash
        max_drawdown_amount = 0.0
        max_drawdown_pct = 0.0

        for t in trades:
            # Change in capital from trade = net_amount (if sell: +net, if buy: -net)
            if t.side.value == "BUY":
                running_cash -= t.net_amount
            else:
                running_cash += t.net_amount

            # Approximate total equity at this trade
            approx_equity = max(0.0, running_cash)
            if approx_equity > peak_equity:
                peak_equity = approx_equity
            dd_amount = peak_equity - approx_equity
            dd_pct = (dd_amount / peak_equity * 100.0) if peak_equity > 0 else 0.0

            if dd_amount > max_drawdown_amount:
                max_drawdown_amount = dd_amount
            if dd_pct > max_drawdown_pct:
                max_drawdown_pct = dd_pct

        # 5. Sharpe & Sortino Ratios (calculated on trade percentage returns)
        trade_returns = [
            (t.realized_pnl / (t.quantity * t.price))
            for t in closed_pnl_trades
            if (t.quantity * t.price) > 0
        ]

        sharpe_ratio: Optional[float] = None
        sortino_ratio: Optional[float] = None

        if is_sample_sufficient and len(trade_returns) >= cls.MIN_TRADES_FOR_STATISTICAL_SIGNIFICANCE:
            mean_ret = float(np.mean(trade_returns))
            std_ret = float(np.std(trade_returns))
            rf_per_trade = cls.RISK_FREE_RATE_ANNUAL / 252.0

            # Annualized Sharpe (assuming 252 trading sessions)
            if std_ret > 1e-6:
                sharpe_ratio = round(((mean_ret - rf_per_trade) / std_ret) * np.sqrt(252), 2)
            else:
                sharpe_ratio = 0.0

            # Annualized Sortino (downside deviation only)
            downside_returns = [r for r in trade_returns if r < rf_per_trade]
            if downside_returns:
                downside_std = float(np.std(downside_returns))
                if downside_std > 1e-6:
                    sortino_ratio = round(((mean_ret - rf_per_trade) / downside_std) * np.sqrt(252), 2)
                else:
                    sortino_ratio = 0.0
            else:
                sortino_ratio = round(sharpe_ratio * 1.5, 2) if sharpe_ratio else 0.0

        # 6. Symbol-wise Performance Breakdown
        symbol_stats: Dict[str, Dict[str, Any]] = {}
        for t in trades:
            sym = t.symbol
            if sym not in symbol_stats:
                symbol_stats[sym] = {
                    "total_trades": 0,
                    "total_volume": 0,
                    "gross_realized_pnl": 0.0,
                    "total_charges": 0.0,
                    "net_realized_pnl": 0.0,
                    "winning_trades": 0,
                    "losing_trades": 0,
                }
            st_data = symbol_stats[sym]
            st_data["total_trades"] += 1
            st_data["total_volume"] += t.quantity
            st_data["total_charges"] += (t.total_charges or 0.0)
            if t.realized_pnl:
                st_data["gross_realized_pnl"] += t.realized_pnl
                if t.realized_pnl > 0:
                    st_data["winning_trades"] += 1
                elif t.realized_pnl < 0:
                    st_data["losing_trades"] += 1
            st_data["net_realized_pnl"] = round(st_data["gross_realized_pnl"] - st_data["total_charges"], 2)

        # 7. Strategy-wise Performance (derived from recorded signals)
        strategy_stats: Dict[str, Dict[str, Any]] = {}
        for sig in signals:
            strat = sig.strategy_name or "UNKNOWN"
            if strat not in strategy_stats:
                strategy_stats[strat] = {
                    "signals_generated": 0,
                    "signals_executed": 0,
                    "targets_hit": 0,
                    "stops_hit": 0,
                    "pending": 0,
                }
            sdata = strategy_stats[strat]
            sdata["signals_generated"] += 1
            if sig.executed:
                sdata["signals_executed"] += 1
            if sig.outcome_status == "TARGET_REACHED":
                sdata["targets_hit"] += 1
            elif sig.outcome_status == "STOP_LOSS_HIT":
                sdata["stops_hit"] += 1
            elif sig.outcome_status in ["PENDING", "EXECUTED"]:
                sdata["pending"] += 1

        return {
            "is_sample_sufficient": is_sample_sufficient,
            "sample_warning": sample_warning,
            "sample_size": {
                "total_orders": len(trades),
                "closed_pnl_trades": n_closed,
                "winning_trades": win_count,
                "losing_trades": loss_count,
                "scratch_trades": scratch_count,
            },
            "financial_summary": {
                "initial_capital": portfolio.initial_capital,
                "current_portfolio_value": current_portfolio_value,
                "available_cash": round(portfolio.cash_balance, 2),
                "current_holdings_value": round(current_holdings_value, 2),
                "total_return_percent": total_return_pct,
                "gross_realized_pnl": round(gross_realized_pnl, 2),
                "net_realized_pnl": net_realized_pnl,
                "unrealized_pnl": total_unrealized_pnl,
                "total_charges_paid": round(total_charges, 2),
            },
            "risk_adjusted_metrics": {
                "win_rate_percent": win_rate,
                "profit_factor": profit_factor,
                "payoff_ratio": payoff_ratio,
                "expectancy_per_trade_inr": expectancy_per_trade_inr,
                "average_win_inr": avg_win,
                "average_loss_inr": avg_loss,
                "max_drawdown_amount_inr": round(max_drawdown_amount, 2),
                "max_drawdown_percent": round(max_drawdown_pct, 2),
                "annualized_sharpe_ratio": sharpe_ratio,
                "annualized_sortino_ratio": sortino_ratio,
                "risk_free_rate_used": cls.RISK_FREE_RATE_ANNUAL,
            },
            "regulatory_charges_breakdown": {
                "brokerage": round(total_brokerage, 2),
                "stt": round(total_stt, 2),
                "exchange_charges": round(total_exchange, 2),
                "sebi_charges": round(total_sebi, 2),
                "gst": round(total_gst, 2),
                "stamp_duty": round(total_stamp, 2),
                "total": round(total_charges, 2),
            },
            "symbol_wise_performance": symbol_stats,
            "strategy_wise_performance": strategy_stats,
        }
