"""NEXTRADE AI - Phase 7 20-Trading-Day Strategy Validation Test Suite.

Automated tests for:
1. Trading-Day Counter & Official 2026 NSE Holiday Calendar Skipping.
2. Synthetic vs Real-Market Data Exclusion from Observation Counting.
3. Ambiguous Same-Candle Touch Detection (Conservative Non-Win Rule).
4. Indian Statutory Charges & Slippage Inclusion in Signal Outcomes.
5. Mathematical Expectancy per Trade Calculation.
6. Daily Observation Snapshot Persistence & Progress Telemetry.
7. Virtual Portfolio Balance Preservation during Dry-Run Mode.
"""

from datetime import date, datetime, timezone, timedelta
import pandas as pd
import pytest
from sqlalchemy.orm import Session

from app.core.analytics.observation_framework import (
    TradingDayCalculator,
    ObservationFramework,
)
from app.core.market_data.session import (
    MarketSessionManager,
    NSE_HOLIDAYS,
    NSE_WEEKDAY_HOLIDAYS_2026,
    NSE_WEEKEND_HOLIDAYS_2026,
    NSE_SPECIAL_SESSIONS,
)
from app.core.signals.generator import SignalGenerator
from app.core.analytics.performance import PerformanceAnalyticsCalculator
from app.core.execution.automated_trader import AutomatedPaperTrader
from app.core.execution.paper_engine import PaperExecutionEngine
from app.models.observation import DailyObservationSnapshot
from app.models.signal import SignalRecord
from app.schemas.prediction import TradingSignal


# ── 1. Trading-Day Counter & Holiday Skipping Tests ─────────────────────────

def test_trading_day_skips_weekends():
    """Verifies that Saturday and Sunday are strictly excluded from trading days."""
    saturday = date(2026, 11, 21)
    sunday = date(2026, 11, 22)
    monday = date(2026, 11, 23)

    assert saturday.weekday() == 5
    assert sunday.weekday() == 6
    assert monday.weekday() == 0

    assert TradingDayCalculator.is_nse_trading_day(saturday) is False
    assert TradingDayCalculator.is_nse_trading_day(sunday) is False
    assert TradingDayCalculator.is_nse_trading_day(monday) is True


def test_trading_day_skips_official_2026_nse_holidays():
    """Verifies that official 2026 NSE holidays are excluded from trading day counts."""
    # 2026-01-26 is Republic Day (Monday)
    republic_day = date(2026, 1, 26)
    assert republic_day in NSE_HOLIDAYS
    assert republic_day.weekday() == 0  # It's a Monday!
    assert TradingDayCalculator.is_nse_trading_day(republic_day) is False

    # 2026-11-24 is Gurunanak Jayanti (Tuesday)
    gurunanak_jayanti = date(2026, 11, 24)
    assert gurunanak_jayanti in NSE_HOLIDAYS
    assert gurunanak_jayanti.weekday() == 1  # It's a Tuesday!
    assert TradingDayCalculator.is_nse_trading_day(gurunanak_jayanti) is False

    # A regular trading day (e.g. Wednesday 2026-11-25) is valid
    regular_day = date(2026, 11, 25)
    assert regular_day not in NSE_HOLIDAYS
    assert TradingDayCalculator.is_nse_trading_day(regular_day) is True


def test_get_trading_days_between_range():
    """Verifies exact trading day count across a 1-week window containing a holiday."""
    # From Monday 2026-11-23 to Friday 2026-11-27
    # Tuesday 2026-11-24 is Gurunanak Jayanti holiday
    # Expected trading days: Mon(23), Wed(25), Thu(26), Fri(27) -> 4 trading days
    start = date(2026, 11, 23)
    end = date(2026, 11, 27)
    days = TradingDayCalculator.get_trading_days_between(start, end)

    assert len(days) == 4
    assert date(2026, 11, 24) not in days
    assert date(2026, 11, 23) in days
    assert date(2026, 11, 25) in days


# ── 2. Data Integrity & Synthetic Exclusion Tests ────────────────────────────

def test_synthetic_data_excluded_from_valid_observation_days(db: Session, monkeypatch):
    """Verifies that days with synthetic/mock data are NOT counted as valid real-market observation days."""
    # Test on a regular trading weekday (Wednesday 2026-11-25)
    test_date = date(2026, 11, 25)

    # Force mock provider (synthetic)
    snapshot = ObservationFramework.record_daily_snapshot(db, snapshot_date=test_date)

    assert snapshot.snapshot_date == test_date
    assert snapshot.is_synthetic is True
    # MUST be False because mock/synthetic cannot count toward verified 20-day observation
    assert snapshot.is_valid_trading_day is False
    assert "Synthetic fallback or mock feed active" in (snapshot.outage_warning or "")


def test_real_external_data_counts_as_valid_observation_day(db: Session, monkeypatch):
    """Verifies that an external healthy feed on a trading day counts as valid."""
    test_date = date(2026, 11, 25)  # Wednesday

    # Mock external provider health and valid finalization evidence
    class FakeExternalProvider:
        is_eod_finalized = True
        has_finalization_evidence = True

        def get_feed_health(self):
            return {
                "provider_name": "FakeExternalProvider",
                "is_external": True,
                "feed_type": "LIVE_OR_DELAYED_EXTERNAL",
                "status": "HEALTHY",
                "is_connected": True,
                "total_outages_detected": 0,
            }

        def get_latest_price(self, sym):
            return {"symbol": sym, "price": 2500.0}

        def get_historical_data(self, symbol: str, period: str = "5d", interval: str = "1d"):
            dates = [
                pd.Timestamp(test_date - timedelta(days=i), tz="UTC")
                for i in range(4, -1, -1)
            ]
            return pd.DataFrame(
                {
                    "Open": [100.0, 101.0, 102.0, 103.0, 104.0],
                    "High": [105.0, 106.0, 107.0, 108.0, 109.0],
                    "Low": [98.0, 99.0, 100.0, 101.0, 102.0],
                    "Close": [103.0, 104.0, 105.0, 106.0, 107.0],
                    "Volume": [10000, 10000, 10000, 10000, 10000],
                },
                index=dates,
            )

        def get_eod_finalization_evidence(self, target_date=None, symbols=None):
            t_date = target_date or test_date
            sym_list = symbols or ["RELIANCE.NS", "TCS.NS", "HDFCBANK.NS"]
            import hashlib
            raw_bytes = f"NSE_CLEARING_{t_date.isoformat()}".encode("utf-8")
            sha = hashlib.sha256(raw_bytes).hexdigest()
            return {
                "exchange": "NSE",
                "target_date": t_date,
                "record_id": f"NSE_CM_BHAV_{t_date.strftime('%Y%m%d')}.csv",
                "source_identity": "NSE_BHAVCOPY_REGULATORY_CLEARING",
                "authentication_method": "DIGITAL_SIGNATURE",
                "authenticity_signature": "TEST_VALID_AUTH_SECRET_2026",
                "raw_artifact_bytes": raw_bytes,
                "artifact_hash_sha256": sha,
                "published_at_utc": datetime(t_date.year, t_date.month, t_date.day, 11, 0, 0, tzinfo=timezone.utc),
                "status": "FINALIZED",
                "symbols_settlement_data": {
                    sym: {
                        "series": "EQ",
                        "official_close_price": 107.0,
                        "last_traded_price": 107.0,
                        "is_adjusted": False,
                        "corporate_action_factor": 1.0,
                    }
                    for sym in sym_list
                },
                "is_finalized": True,
                "has_evidence": True,
            }

    monkeypatch.setattr(
        "app.core.analytics.observation_framework.get_market_data_provider",
        lambda: FakeExternalProvider(),
    )

    from app.core.market_data.eod_verifier import ConfiguredTestVerifier
    snapshot = ObservationFramework.record_daily_snapshot(db, snapshot_date=test_date, verifier=ConfiguredTestVerifier())
    assert snapshot.is_synthetic is False
    assert snapshot.is_valid_trading_day is True


# ── 3. Ambiguous Candle & Conservative Outcome Tests ────────────────────────

def test_ambiguous_candle_touch_classified_conservatively(db: Session, monkeypatch):
    """When both SL and TP are touched in the same candle, outcome must be AMBIGUOUS and NOT assumed profit."""
    now_utc = datetime.now(timezone.utc)
    sig = TradingSignal(
        symbol="INFY.NS",
        signal_type="BUY",
        signal_strength=80.0,
        suggested_entry_price=1000.0,
        suggested_stop_loss=980.0,   # -2%
        suggested_take_profit=1040.0, # +4%
        risk_reward_ratio=2.0,
        technical_triggers=["RSI oversold"],
        ai_confidence=0.75,
        rationale="Test Ambiguous Setup",
    )

    rec = SignalGenerator.record_signal(
        db=db,
        signal=sig,
        data_source="YFinanceAdapter",
        source_timestamp="2026-11-21T10:00:00Z",
    )
    assert rec.source_timestamp == "2026-11-21T10:00:00Z"
    assert rec.is_ambiguous is False
    assert rec.outcome_status == "PENDING"

    # Simulate market returning a candle where Low <= 980 AND High >= 1040
    class AmbiguousProvider:
        def get_historical_data(self, symbol, period, interval):
            df = pd.DataFrame([{
                "open": 1000.0,
                "high": 1050.0,  # Touched TP (>= 1040)
                "low": 970.0,    # Touched SL (<= 980)
                "close": 1010.0,
                "volume": 100000,
            }])
            return df

        def get_latest_price(self, symbol):
            return {"price": 1010.0}

    monkeypatch.setattr(
        "app.core.signals.generator.get_market_data_provider",
        lambda: AmbiguousProvider(),
    )

    res = SignalGenerator.evaluate_signal_outcomes(db, symbol="INFY.NS")
    db.refresh(rec)

    assert rec.is_ambiguous is True
    assert rec.outcome_status == "AMBIGUOUS"
    # Strict conservative rule: Never assume profit!
    assert rec.outcome_pnl_percent <= 0.0
    # Must deduct slippage and statutory costs
    assert rec.net_outcome_pnl_percent < rec.outcome_pnl_percent
    assert rec.bars_to_outcome == 1


def test_clean_target_reached_with_costs(db: Session, monkeypatch):
    """When only take-profit is reached, gross and net returns account for slippage and charges."""
    sig = TradingSignal(
        symbol="TCS.NS",
        signal_type="BUY",
        signal_strength=85.0,
        suggested_entry_price=1000.0,
        suggested_stop_loss=950.0,
        suggested_take_profit=1100.0,  # +10%
        risk_reward_ratio=2.0,
        technical_triggers=["Trend breakout"],
        ai_confidence=0.80,
        rationale="Clean Bullish Setup",
    )
    rec = SignalGenerator.record_signal(db=db, signal=sig)

    class BullishProvider:
        def get_historical_data(self, symbol, period, interval):
            df = pd.DataFrame([{
                "open": 1000.0,
                "high": 1110.0,  # Hit TP
                "low": 990.0,    # Kept safe above SL (950)
                "close": 1105.0,
                "volume": 50000,
            }])
            return df

        def get_latest_price(self, symbol):
            return {"price": 1105.0}

    monkeypatch.setattr(
        "app.core.signals.generator.get_market_data_provider",
        lambda: BullishProvider(),
    )

    SignalGenerator.evaluate_signal_outcomes(db, symbol="TCS.NS")
    db.refresh(rec)

    assert rec.outcome_status == "TARGET_REACHED"
    assert rec.is_ambiguous is False
    assert rec.outcome_pnl_percent == 10.0
    # Net outcome includes exact deduction for slippage and Indian statutory delivery fees (~0.34%)
    assert rec.net_outcome_pnl_percent < rec.outcome_pnl_percent
    assert rec.net_outcome_pnl_percent == pytest.approx(9.66, 0.15)


# ── 4. Expectancy per Trade & Progress Telemetry ─────────────────────────────

def test_expectancy_per_trade_calculation(db: Session):
    """Verifies that mathematical expectancy: (WinRate * AvgWin) - (LossRate * |AvgLoss|) is computed correctly."""
    # Create 3 resolved signals: 2 Wins (+10%, +10%) and 1 Loss (-5%)
    # Win rate = 2/3 (66.67%), Loss rate = 1/3 (33.33%)
    # Expectancy = (0.6667 * 10.0) - (0.3333 * 5.0) = 6.667 - 1.667 = +5.00%
    rec1 = SignalRecord(
        signal_id="SIG-TEST-001",
        symbol="RELIANCE.NS",
        signal_direction="BUY",
        entry_reference_price=1000.0,
        suggested_stop_loss=950.0,
        suggested_take_profit=1100.0,
        outcome_status="TARGET_REACHED",
        outcome_pnl_percent=10.0,
        net_outcome_pnl_percent=9.85,
    )
    rec2 = SignalRecord(
        signal_id="SIG-TEST-002",
        symbol="INFY.NS",
        signal_direction="BUY",
        entry_reference_price=1000.0,
        suggested_stop_loss=950.0,
        suggested_take_profit=1100.0,
        outcome_status="TARGET_REACHED",
        outcome_pnl_percent=10.0,
        net_outcome_pnl_percent=9.85,
    )
    rec3 = SignalRecord(
        signal_id="SIG-TEST-003",
        symbol="TCS.NS",
        signal_direction="BUY",
        entry_reference_price=1000.0,
        suggested_stop_loss=950.0,
        suggested_take_profit=1100.0,
        outcome_status="STOP_LOSS_HIT",
        outcome_pnl_percent=-5.0,
        net_outcome_pnl_percent=-5.15,
    )
    db.add_all([rec1, rec2, rec3])
    db.commit()

    summary = ObservationFramework.get_progress_summary(db)
    exp_metrics = summary["expectancy_metrics"]

    assert exp_metrics["win_rate_percent"] == pytest.approx(66.67, 0.1)
    assert exp_metrics["expectancy_percent_per_trade"] > 0.0
    assert exp_metrics["profit_factor"] > 1.0


def test_dry_run_preserves_portfolio_balances(db: Session, mock_market_provider):
    """Verifies that observation dry-run mode strictly prevents capital modification."""
    portfolio = PaperExecutionEngine.get_or_create_primary_portfolio(db)
    initial_cash = portfolio.cash_balance

    # Automated trader in dry-run mode
    AutomatedPaperTrader.set_config(enabled=True, dry_run=True)
    res = AutomatedPaperTrader.run_automated_cycle(db, symbols=["RELIANCE.NS"], force_run=True)

    db.refresh(portfolio)
    assert res["dry_run_mode"] is True
    assert res["orders_executed"] == 0
    assert portfolio.cash_balance == initial_cash


# ── 5. Phase 7.1 Pre-Observation Safety & Data Audit Tests ───────────────────

def test_muhurat_and_special_sessions_excluded():
    """Verifies that special sessions (e.g. Diwali Muhurat Trading) are not counted as ordinary observation days."""
    from app.core.market_data.session import NSE_SPECIAL_SESSIONS
    muhurat_date = date(2026, 11, 8)
    assert muhurat_date in NSE_SPECIAL_SESSIONS

    # Must be excluded from ordinary observation session counting
    assert TradingDayCalculator.is_nse_trading_day(muhurat_date) is False
    assert TradingDayCalculator.is_ordinary_observation_session(muhurat_date) is False

    # Check status during and outside Muhurat session
    during_muhurat = datetime(2026, 11, 8, 18, 30, tzinfo=timezone.utc)  # 18:30 IST
    status_meta = MarketSessionManager.get_market_session_status(during_muhurat)
    assert status_meta["is_regular_session"] is False
    assert status_meta["calendar_source"] != ""


def test_look_ahead_bias_candles_prior_to_signal_ignored(db: Session, monkeypatch):
    """Verifies that candles preceding or on the day of signal generation cannot trigger or influence outcomes."""
    # Signal generated on 2026-11-21
    sig = TradingSignal(
        symbol="INFY.NS",
        signal_type="BUY",
        signal_strength=80.0,
        suggested_entry_price=1500.0,
        suggested_stop_loss=1450.0,
        suggested_take_profit=1600.0,
        risk_reward_ratio=2.0,
        technical_triggers=["RSI oversold"],
        ai_confidence=0.75,
        rationale="Lookahead Bias Test",
    )
    rec = SignalGenerator.record_signal(db=db, signal=sig)
    rec.generated_at = datetime(2026, 11, 21, 12, 0, 0, tzinfo=timezone.utc)
    db.commit()

    # Historical data only contains candles from 2026-11-19 and 2026-11-20 (prior to signal!)
    # On 2026-11-20, high touched 1650 (which would hit TP if look-ahead occurred)
    class HistoricalProvider:
        def get_historical_data(self, symbol, period, interval):
            df = pd.DataFrame(
                [
                    {"open": 1490.0, "high": 1510.0, "low": 1480.0, "close": 1500.0},
                    {"open": 1520.0, "high": 1650.0, "low": 1510.0, "close": 1620.0},
                ],
                index=[
                    datetime(2026, 11, 19, tzinfo=timezone.utc),
                    datetime(2026, 11, 20, tzinfo=timezone.utc),
                ],
            )
            return df

        def get_market_quote(self, symbol):
            # Market price currently at entry
            return {"symbol": symbol, "latest_price": 1500.0, "is_stale": False}

    monkeypatch.setattr(
        "app.core.signals.generator.get_market_data_provider",
        lambda: HistoricalProvider(),
    )

    res = SignalGenerator.evaluate_signal_outcomes(db, symbol="INFY.NS")
    db.refresh(rec)

    # Signal MUST remain PENDING because the historical candle occurred prior to signal creation!
    assert rec.outcome_status == "PENDING"
    assert rec.evaluated_at is None


def test_gap_through_stop_loss_and_take_profit(db: Session, monkeypatch):
    """Verifies that an opening gap down through stop-loss exits at the gap price rather than the stop level."""
    sig = TradingSignal(
        symbol="SBIN.NS",
        signal_type="BUY",
        signal_strength=80.0,
        suggested_entry_price=1000.0,
        suggested_stop_loss=950.0,   # -5.0%
        suggested_take_profit=1100.0, # +10.0%
        risk_reward_ratio=2.0,
        technical_triggers=["Breakout"],
        ai_confidence=0.75,
        rationale="Gap Test",
    )
    rec = SignalGenerator.record_signal(db=db, signal=sig)
    rec.generated_at = datetime(2026, 11, 21, 12, 0, 0, tzinfo=timezone.utc)
    db.commit()

    # Next day candle (2026-11-22) gaps down at Open = 920.0 (below SL 950.0)
    class GapDownProvider:
        def get_historical_data(self, symbol, period, interval):
            df = pd.DataFrame(
                [{"open": 920.0, "high": 930.0, "low": 910.0, "close": 915.0}],
                index=[datetime(2026, 11, 22, tzinfo=timezone.utc)],
            )
            return df

        def get_market_quote(self, symbol):
            return {"symbol": symbol, "latest_price": 915.0, "is_stale": False}

    monkeypatch.setattr(
        "app.core.signals.generator.get_market_data_provider",
        lambda: GapDownProvider(),
    )

    SignalGenerator.evaluate_signal_outcomes(db, symbol="SBIN.NS")
    db.refresh(rec)

    assert rec.outcome_status == "STOP_LOSS_HIT"
    # Exit price was 920.0, not 950.0 -> gross loss is -8.0%
    assert rec.outcome_pnl_percent == -8.0
    # Net outcome includes fee and slippage deduction
    assert rec.net_outcome_pnl_percent < -8.0


def test_stale_or_missing_prices_do_not_generate_outcomes(db: Session, monkeypatch):
    """Verifies that stale or missing prices cannot generate execution-quality outcomes."""
    sig = TradingSignal(
        symbol="WIPRO.NS",
        signal_type="BUY",
        signal_strength=80.0,
        suggested_entry_price=500.0,
        suggested_stop_loss=480.0,
        suggested_take_profit=540.0,
        risk_reward_ratio=2.0,
        technical_triggers=["Oversold"],
        ai_confidence=0.75,
        rationale="Stale Guard Test",
    )
    rec = SignalGenerator.record_signal(db=db, signal=sig)

    class StaleFeedProvider:
        def get_historical_data(self, symbol, period, interval):
            return pd.DataFrame()  # No candles

        def get_market_quote(self, symbol):
            # Price crosses TP (550 > 540) but is flagged STALE!
            return {"symbol": symbol, "latest_price": 550.0, "is_stale": True}

    monkeypatch.setattr(
        "app.core.signals.generator.get_market_data_provider",
        lambda: StaleFeedProvider(),
    )

    SignalGenerator.evaluate_signal_outcomes(db, symbol="WIPRO.NS")
    db.refresh(rec)

    # Must NOT evaluate because quote is stale
    assert rec.outcome_status == "PENDING"
    assert rec.evaluated_at is None


def test_roundtrip_delivery_charges_statutory_and_slippage():
    """Verifies detailed separation of STT, Exchange, GST, Stamp Duty, and Slippage."""
    from app.core.execution.costs import calculate_roundtrip_delivery_charges

    res = calculate_roundtrip_delivery_charges(
        entry_price=1000.0,
        exit_price=1100.0,
        quantity=1,
        slippage_pct_per_leg=0.05,
    )

    # STT: 0.1% on buy (₹1.00) + 0.1% on sell (₹1.10) = ₹2.10
    assert res["statutory_breakdown"]["total_stt"] == 2.10
    # Stamp Duty: 0.015% on buy only (₹0.15)
    assert res["statutory_breakdown"]["total_stamp_duty"] == 0.15
    # Slippage: separate 0.05% per leg = 0.10% total
    assert res["slippage_pct"] == 0.10
    # Net P&L % accounts for both
    assert res["net_pnl_pct"] < res["gross_pnl_pct"]


def test_quote_age_and_ist_timestamp():
    """Verifies quote timestamping in Asia/Kolkata and quote age tracking."""
    from app.core.market_data.mock_adapter import MockMarketDataProvider
    adapter = MockMarketDataProvider()
    quote = adapter.get_market_quote("RELIANCE.NS")

    assert "timestamp_ist" in quote
    assert "IST" in quote["timestamp_ist"]
    assert "source_timestamp_ist" in quote
    assert "fetch_timestamp_ist" in quote
    assert "data_age_seconds" in quote
    assert "delay_minutes" in quote
    assert "is_stale" in quote
    assert quote["is_simulated"] is True
    assert quote["is_eligible_for_observation"] is False


# ── 8. Official NSE 2026 Holiday Calendar Audit Tests ───────────────────────

def test_all_16_official_nse_2026_weekday_holidays_excluded():
    """Verifies that every single one of the 16 official NSE weekday holidays for 2026 is strictly excluded."""
    assert len(NSE_WEEKDAY_HOLIDAYS_2026) == 16, "Expected exactly 16 official weekday trading holidays in 2026."

    for hdate, name in NSE_WEEKDAY_HOLIDAYS_2026.items():
        # Must be Monday (0) through Friday (4)
        assert hdate.weekday() < 5, f"{name} on {hdate} should be a weekday (Mon-Fri), found weekday {hdate.weekday()}!"
        # Must be recognized in NSE_HOLIDAYS
        assert hdate in NSE_HOLIDAYS
        # Must be rejected from regular trading days
        assert TradingDayCalculator.is_nse_trading_day(hdate) is False, f"{name} on {hdate} was not excluded from trading days!"
        assert TradingDayCalculator.is_ordinary_observation_session(hdate) is False


def test_all_4_official_nse_2026_weekend_holidays_excluded():
    """Verifies that the 4 festival holidays falling on Saturdays/Sundays are properly cataloged and excluded."""
    assert len(NSE_WEEKEND_HOLIDAYS_2026) == 4, "Expected exactly 4 weekend festival holidays in 2026."

    for hdate, name in NSE_WEEKEND_HOLIDAYS_2026.items():
        # Must be Saturday (5) or Sunday (6)
        assert hdate.weekday() in (5, 6), f"{name} on {hdate} should fall on a weekend!"
        # Must be recognized in NSE_HOLIDAYS
        assert hdate in NSE_HOLIDAYS
        # Must be rejected from regular trading days
        assert TradingDayCalculator.is_nse_trading_day(hdate) is False


def test_previously_missing_and_corrected_holidays():
    """Verifies inclusion of previously missing holidays (Jan 15 Election, Ram Navami, Mahavir Jayanti, Muharram) and Bakri Id correction."""
    # 0. Maharashtra Municipal Corporation Election: 2026-01-15 (Thursday)
    jan_15 = date(2026, 1, 15)
    assert jan_15 in NSE_WEEKDAY_HOLIDAYS_2026
    assert jan_15.weekday() == 3  # Thursday
    assert TradingDayCalculator.is_nse_trading_day(jan_15) is False
    assert TradingDayCalculator.is_ordinary_observation_session(jan_15) is False

    # 1. Shri Ram Navami: 2026-03-26 (Thursday)
    ram_navami = date(2026, 3, 26)
    assert ram_navami in NSE_WEEKDAY_HOLIDAYS_2026
    assert ram_navami.weekday() == 3  # Thursday
    assert TradingDayCalculator.is_nse_trading_day(ram_navami) is False

    # 2. Shri Mahavir Jayanti: 2026-03-31 (Tuesday)
    mahavir_jayanti = date(2026, 3, 31)
    assert mahavir_jayanti in NSE_WEEKDAY_HOLIDAYS_2026
    assert mahavir_jayanti.weekday() == 1  # Tuesday
    assert TradingDayCalculator.is_nse_trading_day(mahavir_jayanti) is False

    # 3. Muharram: 2026-06-26 (Friday)
    muharram = date(2026, 6, 26)
    assert muharram in NSE_WEEKDAY_HOLIDAYS_2026
    assert muharram.weekday() == 4  # Friday
    assert TradingDayCalculator.is_nse_trading_day(muharram) is False

    # 4. Corrected Bakri Id: 2026-05-28 (Thursday), NOT 2026-05-27
    bakri_id = date(2026, 5, 28)
    assert bakri_id in NSE_WEEKDAY_HOLIDAYS_2026
    assert bakri_id.weekday() == 3  # Thursday
    assert TradingDayCalculator.is_nse_trading_day(bakri_id) is False

    # Wednesday 2026-05-27 is a normal trading session
    wed_before_bakri = date(2026, 5, 27)
    assert wed_before_bakri not in NSE_HOLIDAYS
    assert TradingDayCalculator.is_nse_trading_day(wed_before_bakri) is True


def test_trading_day_calculator_excludes_january_15_election_holiday():
    """Verifies that the 20-trading-day counter strictly excludes January 15, 2026."""
    start_week = date(2026, 1, 12)  # Monday
    end_week = date(2026, 1, 16)    # Friday

    trading_days = TradingDayCalculator.get_trading_days_between(start_week, end_week)

    # In a 5-day Mon-Fri week with Thursday Jan 15 as holiday, there must be exactly 4 trading days
    assert len(trading_days) == 4
    assert date(2026, 1, 15) not in trading_days
    assert date(2026, 1, 12) in trading_days  # Mon
    assert date(2026, 1, 13) in trading_days  # Tue
    assert date(2026, 1, 14) in trading_days  # Wed
    assert date(2026, 1, 16) in trading_days  # Fri


# ── 9. Market-Data Timestamp Integrity & Staleness Calculation Tests ────────

def test_market_data_fresh_quote_during_open_session(monkeypatch):
    """Verifies that a quote during market hours with recent exchange timestamp is classified as fresh and eligible."""
    import time
    from app.core.market_data.yfinance_adapter import YFinanceAdapter

    adapter = YFinanceAdapter()
    now_epoch = time.time()
    # Source timestamp from exchange is 15 minutes ago (standard Yahoo Finance delayed quote)
    source_epoch = now_epoch - 900.0

    class MockFastInfo:
        last_price = 2850.0
        previous_close = 2830.0
        day_high = 2865.0
        day_low = 2820.0
        three_month_average_volume = 1200000
        regular_market_time = source_epoch

    class MockTicker:
        def __init__(self, sym):
            self.fast_info = MockFastInfo()

    monkeypatch.setattr("yfinance.Ticker", MockTicker)
    # Simulate market is OPEN
    monkeypatch.setattr(
        "app.core.market_data.session.MarketSessionManager.get_market_session_status",
        lambda *args, **kwargs: {"is_open": True, "status": "REGULAR_OPEN"},
    )

    quote = adapter.get_market_quote("RELIANCE.NS")

    assert quote["latest_price"] == 2850.0
    assert quote["source"] == "YFINANCE_NSE"
    assert quote["classification"] == "EXTERNAL_DELAYED_15MIN"
    assert quote["is_simulated"] is False
    assert quote["delay_minutes"] == 15

    # Timestamps are separate and distinct
    assert quote["source_timestamp_utc"] is not None
    assert quote["source_timestamp_ist"] is not None
    assert quote["fetch_timestamp_utc"] is not None
    assert quote["fetch_timestamp_ist"] is not None

    # Age calculated using SOURCE timestamp: ~900s
    assert quote["data_age_seconds"] == pytest.approx(900.0, abs=5.0)
    assert "15m" in quote["data_age_human"]

    # Must be FRESH and ELIGIBLE for observation
    assert quote["is_stale"] is False
    assert quote["staleness_reason"] is None
    assert quote["is_eligible_for_observation"] is True
    assert quote["feed_status"] == "ONLINE_EXTERNAL_DELAYED"


def test_recently_fetched_but_old_quote_classified_as_stale(monkeypatch):
    """Verifies that a quote fetched just now but having an old exchange timestamp (e.g. 4 hours ago) is strictly marked STALE."""
    import time
    from app.core.market_data.yfinance_adapter import YFinanceAdapter

    adapter = YFinanceAdapter()
    now_epoch = time.time()
    # Exchange trade time was 4 hours ago (14,400 seconds)
    old_source_epoch = now_epoch - 14400.0

    class MockOldFastInfo:
        last_price = 1520.0
        previous_close = 1510.0
        day_high = 1530.0
        day_low = 1500.0
        three_month_average_volume = 800000
        regular_market_time = old_source_epoch

    class MockTicker:
        def __init__(self, sym):
            self.fast_info = MockOldFastInfo()

    monkeypatch.setattr("yfinance.Ticker", MockTicker)
    # Market is open, but data is 4 hours old!
    monkeypatch.setattr(
        "app.core.market_data.session.MarketSessionManager.get_market_session_status",
        lambda *args, **kwargs: {"is_open": True, "status": "REGULAR_OPEN"},
    )

    quote = adapter.get_market_quote("HDFCBANK.NS")

    # The quote was fetched NOW, but its data age is 14400s
    assert quote["data_age_seconds"] == pytest.approx(14400.0, abs=5.0)
    assert "4h" in quote["data_age_human"]

    # Must NOT be classified as fresh!
    assert quote["is_stale"] is True
    assert "exceeds 30-minute staleness limit" in (quote["staleness_reason"] or "")
    assert quote["is_eligible_for_observation"] is False
    assert quote["feed_status"] == "STALE_DATA_DETECTED"


def test_quote_during_market_closed_period(monkeypatch):
    """Verifies that quotes received while the market is closed are marked as offline closing prices."""
    import time
    from app.core.market_data.yfinance_adapter import YFinanceAdapter

    adapter = YFinanceAdapter()
    now_epoch = time.time()
    source_epoch = now_epoch - 18000.0

    class MockClosedFastInfo:
        last_price = 3890.0
        previous_close = 3850.0
        day_high = 3900.0
        day_low = 3840.0
        three_month_average_volume = 500000
        regular_market_time = source_epoch

    class MockTicker:
        def __init__(self, sym):
            self.fast_info = MockClosedFastInfo()

    monkeypatch.setattr("yfinance.Ticker", MockTicker)
    # Market is CLOSED (Weekend / Night)
    monkeypatch.setattr(
        "app.core.market_data.session.MarketSessionManager.get_market_session_status",
        lambda *args, **kwargs: {"is_open": False, "status": "CLOSED_WEEKEND"},
    )

    quote = adapter.get_market_quote("TCS.NS")

    assert quote["is_stale"] is True
    assert "Market is currently CLOSED_WEEKEND" in (quote["staleness_reason"] or "")
    assert quote["is_eligible_for_observation"] is False
    assert quote["feed_status"] == "MARKET_CLOSED_OFFLINE_QUOTE"


def test_missing_source_timestamp_rejects_observation_eligibility(monkeypatch):
    """Verifies that quotes missing exchange regular_market_time cannot count toward observation."""
    from app.core.market_data.yfinance_adapter import YFinanceAdapter

    adapter = YFinanceAdapter()

    class MockMissingTsFastInfo:
        last_price = 1000.0
        previous_close = 990.0
        day_high = 1010.0
        day_low = 980.0
        three_month_average_volume = 300000
        regular_market_time = None  # Missing!

    class MockTicker:
        def __init__(self, sym):
            self.fast_info = MockMissingTsFastInfo()

    monkeypatch.setattr("yfinance.Ticker", MockTicker)
    monkeypatch.setattr(
        "app.core.market_data.session.MarketSessionManager.get_market_session_status",
        lambda *args, **kwargs: {"is_open": True, "status": "REGULAR_OPEN"},
    )

    quote = adapter.get_market_quote("INFY.NS")

    assert quote["is_stale"] is True
    assert quote["is_eligible_for_observation"] is False
    assert "Missing source exchange timestamp" in (quote["staleness_reason"] or "")
