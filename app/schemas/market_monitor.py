"""NEXTRADE AI - Market Signal Monitor Schemas (Phase 11.5).

Data schemas for real-time and delayed multi-strategy signal monitoring,
data freshness verification, and strategy consensus metrics.
"""

from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field


class StrategySignalDetail(BaseModel):
    """Signal evaluated by an individual strategy."""

    strategy_name: str
    signal: str  # BUY, SELL, HOLD
    confidence: float
    rationale: str
    key_triggers: List[str] = Field(default_factory=list)


class SymbolSignalSnapshot(BaseModel):
    """Complete signal and market-data snapshot for a single monitored symbol."""

    symbol: str
    company_name: Optional[str] = None
    status: str = "VALID"  # VALID, INSUFFICIENT_DATA, STALE_DATA, REJECTED
    data_source: str = "YAHOO_FINANCE_DELAYED"
    is_realtime: bool = False
    data_timestamp: Optional[str] = None
    freshness_age_hours: Optional[float] = None
    freshness_status: str = "SETTLED"  # RECENT, SETTLED, STALE
    latest_price: Optional[float] = None
    open_price: Optional[float] = None
    high_price: Optional[float] = None
    low_price: Optional[float] = None
    previous_close: Optional[float] = None
    change_1d: Optional[float] = None
    change_1d_pct: Optional[float] = None
    volume: Optional[int] = None
    indicators: Dict[str, Any] = Field(default_factory=dict)
    ema_signal: StrategySignalDetail
    rsi_signal: StrategySignalDetail
    ai_signal: StrategySignalDetail
    agreement_consensus: str  # CONSENSUS_BUY, MAJORITY_BUY, CONSENSUS_SELL, MAJORITY_SELL, CONFLICT_SPLIT, CONSENSUS_HOLD, MIXED_NEUTRAL
    agreement_score: str  # e.g., "3/3 Agree BUY"
    suggested_stop_loss: Optional[float] = None
    suggested_take_profit: Optional[float] = None
    risk_reward_ratio: Optional[float] = None
    error_message: Optional[str] = None


class MarketMonitorSummary(BaseModel):
    """Aggregated monitoring status and consensus counts across all watched symbols."""

    evaluated_at_utc: str
    total_monitored: int
    valid_count: int
    rejected_count: int
    consensus_buys: int
    majority_buys: int
    consensus_sells: int
    majority_sells: int
    conflicts: int
    holds: int
    provider_name: str
    disclaimer_banner: str
    data_freshness_warning: str


class MarketMonitorResponse(BaseModel):
    """Comprehensive API response for market signal monitoring."""

    summary: MarketMonitorSummary
    snapshots: List[SymbolSignalSnapshot] = Field(default_factory=list)
