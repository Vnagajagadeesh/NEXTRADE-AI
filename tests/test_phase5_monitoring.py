"""NEXTRADE AI - Phase 5 Extended Paper Trading & Performance Monitoring Test Suite.

Automated tests for:
1. Signal Tracking & Outcome Evaluation (Persistence, execution status, target/stop evaluation).
2. Automated Paper Trading Engine (Cycle execution, duplicate prevention, short-selling prevention).
3. Risk Manager Pre-Trade Enforcement in Automated Mode (Emergency stop, capital limits).
4. Extended Performance Analytics (Profit factor, max drawdown, honest sample size handling).
5. 4-Way Standardized Strategy Comparison (Technical, Trend, AI, Buy-and-Hold).
6. Daily Monitoring & Operational Reporting.
"""

import pytest
from sqlalchemy.orm import Session

from app.core.signals.generator import SignalGenerator
from app.core.execution.automated_trader import AutomatedPaperTrader
from app.core.analytics.performance import PerformanceAnalyticsCalculator
from app.core.analytics.strategy_comparator import StrategyComparator
from app.core.analytics.daily_report import DailyReportGenerator
from app.core.risk.manager import RiskManager
from app.core.execution.paper_engine import PaperExecutionEngine
from app.models.signal import SignalRecord
from app.models.portfolio import Portfolio, Position
from app.models.order import OrderSide, OrderType
from app.schemas.order import OrderCreate


# ── 1. Signal Tracking & Outcome Tests ─────────────────────────────────────────

def test_signal_persistence_and_retrieval(db: Session, mock_market_provider):
    """Generates a signal and verifies complete persistence in SignalRecord."""
    gen = SignalGenerator()
    sig = gen.generate_signal("RELIANCE.NS", strategy="COMBINED_AI")

    record = gen.record_signal(
        db=db,
        signal=sig,
        strategy_name="COMBINED_AI",
        model_version="baseline_v1",
        executed=False,
        rejection_or_skip_reason="MANUAL_EVALUATION_ONLY",
    )

    assert record.id is not None
    assert record.signal_id.startswith("SIG-")
    assert record.symbol == "RELIANCE.NS"
    assert record.entry_reference_price > 0
    assert record.suggested_stop_loss < record.entry_reference_price or "SELL" in sig.signal_type
    assert record.executed is False
    assert record.rejection_or_skip_reason == "MANUAL_EVALUATION_ONLY"
    assert record.outcome_status in ["PENDING", "SKIPPED"]


def test_signal_outcome_evaluation(db: Session, mock_market_provider):
    """Evaluates pending signal outcomes against current market prices."""
    gen = SignalGenerator()
    sig = gen.generate_signal("TCS.NS")

    record = gen.record_signal(
        db=db,
        signal=sig,
        executed=True,
    )
    # Set explicit BUY target that is guaranteed to be satisfied by market price (> 1000)
    record.signal_direction = "BUY"
    record.entry_reference_price = 1000.0
    record.suggested_take_profit = 500.0  # Current price (~3500) >= 500 -> TARGET_REACHED
    record.outcome_status = "PENDING"
    db.commit()

    eval_res = gen.evaluate_signal_outcomes(db)
    assert "evaluated_signals_count" in eval_res
    assert eval_res["evaluated_signals_count"] >= 1


# ── 2. Automated Paper Trading Tests ──────────────────────────────────────────

def test_automated_trader_status_and_toggle():
    """Toggles automated paper trading configuration cleanly."""
    status_init = AutomatedPaperTrader.get_status()
    assert "automated_mode_enabled" in status_init

    AutomatedPaperTrader.set_config(enabled=True, min_confidence=0.60, max_orders_per_cycle=2)
    status_updated = AutomatedPaperTrader.get_status()
    assert status_updated["automated_mode_enabled"] is True
    assert status_updated["min_confidence_threshold"] == 0.60
    assert status_updated["max_orders_per_cycle"] == 2

    # Reset
    AutomatedPaperTrader.set_config(enabled=False)
    assert AutomatedPaperTrader.get_status()["automated_mode_enabled"] is False


def test_automated_cycle_skips_when_disabled(db: Session):
    """When disabled, automated cycle returns SKIPPED without placing orders."""
    AutomatedPaperTrader.set_config(enabled=False)
    res = AutomatedPaperTrader.run_automated_cycle(db, force_run=False)
    assert res["status"] == "SKIPPED"
    assert res["orders_executed"] == 0


def test_automated_cycle_executes_compliant_order(db: Session, mock_market_provider):
    """Executes compliant simulated BUY order when automated mode is active."""
    # Ensure portfolio has virtual cash
    portfolio = PaperExecutionEngine.get_or_create_primary_portfolio(db)
    portfolio.cash_balance = 50000.0
    db.commit()

    AutomatedPaperTrader.set_config(enabled=True, min_confidence=0.40, max_orders_per_cycle=1)
    res = AutomatedPaperTrader.run_automated_cycle(
        db=db,
        symbols=["RELIANCE.NS"],
        force_run=True,
    )

    assert res["status"] == "COMPLETED"
    assert "cycle_details" in res
    assert len(res["cycle_details"]) > 0

    # Reset
    AutomatedPaperTrader.set_config(enabled=False)


def test_automated_cycle_prevents_duplicate_position(db: Session, mock_market_provider):
    """Prevents re-buying a symbol if position is already held."""
    portfolio = PaperExecutionEngine.get_or_create_primary_portfolio(db)
    portfolio.cash_balance = 50000.0

    # Place manual buy first to create position
    order_in = OrderCreate(
        portfolio_id=portfolio.id,
        symbol="TCS.NS",
        side=OrderSide.BUY,
        quantity=5,
        order_type=OrderType.MARKET,
        price=3500.0,
    )
    PaperExecutionEngine.execute_paper_order(db, order_in)

    # Now run automated cycle on TCS.NS
    AutomatedPaperTrader.set_config(enabled=True, min_confidence=0.40)
    res = AutomatedPaperTrader.run_automated_cycle(
        db=db,
        symbols=["TCS.NS"],
        force_run=True,
    )

    # Must skip or sell/observe sell, never duplicate buy
    cycle_entry = [c for c in res["cycle_details"] if c["symbol"] == "TCS.NS"]
    if cycle_entry:
        status = cycle_entry[0]["status"]
        assert status in ["SKIPPED", "FILLED_SELL", "HOLD", "OBSERVED_DRY_RUN"]

    AutomatedPaperTrader.set_config(enabled=False)


def test_automated_cycle_prevents_short_selling(db: Session, mock_market_provider):
    """Ensures SELL signals for unheld stocks are skipped (strict delivery mode)."""
    portfolio = PaperExecutionEngine.get_or_create_primary_portfolio(db)
    # Ensure no position in INFY.NS
    pos = db.query(Position).filter(Position.portfolio_id == portfolio.id, Position.symbol == "INFY.NS").first()
    if pos:
        db.delete(pos)
        db.commit()

    # Even if signal generator produced SELL, automated trader must not short
    AutomatedPaperTrader.set_config(enabled=True, strategy_name="TECHNICAL_MOMENTUM")
    res = AutomatedPaperTrader.run_automated_cycle(db, symbols=["INFY.NS"], force_run=True)

    # Check that no sell order without holdings was placed
    infy_detail = [c for c in res["cycle_details"] if c["symbol"] == "INFY.NS"]
    if infy_detail:
        assert infy_detail[0]["status"] != "FILLED_SHORT"

    AutomatedPaperTrader.set_config(enabled=False)


def test_automated_cycle_respects_emergency_stop(db: Session, mock_market_provider):
    """When emergency stop is active, automated paper trading skips all BUY orders."""
    risk = RiskManager.get_or_create_settings(db)
    risk.emergency_stop_active = True
    db.commit()

    AutomatedPaperTrader.set_config(enabled=True, min_confidence=0.30)
    res = AutomatedPaperTrader.run_automated_cycle(db, symbols=["RELIANCE.NS"], force_run=True)

    # All buy attempts must be rejected by risk manager
    for detail in res["cycle_details"]:
        if "RELIANCE.NS" in detail.get("symbol", ""):
            assert detail["status"] in ["REJECTED_BY_RISK", "SKIPPED", "HOLD"]

    # Restore emergency stop
    risk.emergency_stop_active = False
    db.commit()
    AutomatedPaperTrader.set_config(enabled=False)


# ── 3. Performance Analytics Tests ────────────────────────────────────────────

def test_performance_analytics_honest_sample_size(db: Session):
    """When closed trades < 5, flags sample size insufficiency honestly."""
    metrics = PerformanceAnalyticsCalculator.calculate_extended_metrics(db)
    assert "is_sample_sufficient" in metrics
    assert "financial_summary" in metrics
    assert "risk_adjusted_metrics" in metrics
    assert "regulatory_charges_breakdown" in metrics

    # If test DB has fewer than 5 closed trades, sample warning must be populated
    if metrics["sample_size"]["closed_pnl_trades"] < 5:
        assert metrics["is_sample_sufficient"] is False
        assert "Sample size too small" in metrics["sample_warning"]
        assert metrics["risk_adjusted_metrics"]["annualized_sharpe_ratio"] is None


def test_performance_analytics_regulatory_costs_sum(db: Session):
    """Verifies that regulatory charges breakdown sums accurately to total."""
    metrics = PerformanceAnalyticsCalculator.calculate_extended_metrics(db)
    charges = metrics["regulatory_charges_breakdown"]
    sum_parts = round(
        charges["brokerage"] + charges["stt"] + charges["exchange_charges"] +
        charges["sebi_charges"] + charges["gst"] + charges["stamp_duty"],
        2,
    )
    assert charges["total"] == pytest.approx(sum_parts, 0.05)


# ── 4. Strategy Comparison Tests ──────────────────────────────────────────────

def test_strategy_comparator_4_way_matrix(mock_market_provider):
    """Executes 4-way strategy comparison benchmark."""
    res = StrategyComparator.compare_strategies(
        symbol="RELIANCE.NS",
        initial_capital=100000.0,
        period="1y",
    )

    assert res["symbol"] == "RELIANCE.NS"
    assert res["strategies_evaluated"] == 4
    matrix = res["comparison_matrix"]
    assert len(matrix) == 4

    strat_names = [m["strategy_name"] for m in matrix]
    assert any("Technical Momentum" in s for s in strat_names)
    assert any("EMA Trend" in s for s in strat_names)
    assert any("Combined AI" in s for s in strat_names)
    assert any("Buy-and-Hold" in s for s in strat_names)

    for m in matrix:
        assert "total_return_pct" in m
        assert "max_drawdown_pct" in m
        assert "total_fees_paid" in m


# ── 5. Daily Monitoring Report Tests ──────────────────────────────────────────

def test_daily_monitoring_report_generation(db: Session, mock_market_provider):
    """Generates daily monitoring audit report containing all compliance items."""
    report = DailyReportGenerator.generate_daily_report(db)

    assert "report_date" in report
    assert "market_session" in report
    assert report["market_session"]["exchange"] == "NSE"
    assert "feed_provenance" in report["market_session"]
    assert "daily_trading_activity" in report
    assert "signals_activity" in report
    assert "risk_and_compliance" in report
    assert "data_quality_warnings" in report
    assert "safety_declaration" in report
    assert "Strict Paper Trading Mode" in report["safety_declaration"]
