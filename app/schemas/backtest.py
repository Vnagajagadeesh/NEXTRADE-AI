"""NEXTRADE AI - Backtesting Request & Response Schemas."""

from datetime import datetime
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field, ConfigDict


class BacktestRequest(BaseModel):
    """Backtesting configuration request."""

    symbol: str = Field(default="RELIANCE.NS", description="NSE symbol to backtest")
    strategy: str = Field(
        default="RSI_MACD_MOMENTUM",
        description="Strategy: 'RSI_MACD_MOMENTUM', 'EMA_TREND_FOLLOWING', or 'AI_DIRECTIONAL'",
    )
    initial_capital: float = Field(default=100000.0, ge=1000.0, le=10000000.0)
    stop_loss_atr_mult: float = Field(default=1.5, ge=0.5, le=5.0)
    take_profit_atr_mult: float = Field(default=3.0, ge=1.0, le=10.0)
    slippage_pct: float = Field(default=0.0005, ge=0.0, le=0.02, description="0.05% default slippage")
    max_capital_per_trade_pct: float = Field(default=25.0, ge=5.0, le=100.0)
    period: str = Field(default="1y", description="History period e.g. '6mo', '1y', '2y'")


class BacktestTradeRecord(BaseModel):
    """Executed trade in backtest."""

    trade_id: str
    entry_date: str
    exit_date: str
    side: str
    quantity: int
    entry_price: float
    exit_price: float
    gross_pnl: float
    charges: float
    net_pnl: float
    return_pct: float
    exit_reason: str

    model_config = ConfigDict(from_attributes=True)


class BacktestResponse(BaseModel):
    """Comprehensive backtest performance report."""

    symbol: str
    strategy: str
    start_date: str
    end_date: str
    initial_capital: float
    final_equity: float
    total_return_pct: float
    benchmark_return_pct: float
    alpha_pct: float
    total_trades: int
    winning_trades: int
    losing_trades: int
    win_rate_pct: float
    profit_factor: Optional[float] = None
    gross_profit: float = 0.0
    gross_loss: float = 0.0
    total_dividends_received: float = 0.0
    max_drawdown_pct: float
    max_drawdown_amount: float
    max_drawdown_duration_days: int
    sharpe_ratio: float
    sortino_ratio: float
    total_fees_paid: float
    cagr_pct: Optional[float] = None
    exposure_pct: Optional[float] = None
    turnover: Optional[float] = None
    benchmark_total_return_pct: Optional[float] = None
    nifty50_return_pct: Optional[float] = None
    alpha_vs_nifty50_pct: Optional[float] = None
    eval_bars_count: Optional[int] = None
    data_provenance_label: Optional[str] = "UNAUTHENTICATED_RESEARCH_DATA"
    trades: List[BacktestTradeRecord] = []
    equity_curve: List[Dict[str, Any]] = []
    limitations: List[str] = []

    model_config = ConfigDict(from_attributes=True)
