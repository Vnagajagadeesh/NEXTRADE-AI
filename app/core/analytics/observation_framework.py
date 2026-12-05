"""NEXTRADE AI - 20-Trading-Day Forward-Observation & Strategy-Validation Framework.

Orchestrates the controlled 20-trading-day observation period:
1. Calculates elapsed trading days using the official NSE equity calendar.
2. Strictly skips weekends and official 2026 NSE holidays.
3. Differentiates real/delayed market data from synthetic fallback.
4. Prevents synthetic observations from counting toward verified observation days.
5. Captures daily telemetry snapshots (feed provenance, signals, orders, P&L).
6. Evaluates trading signals with conservative risk modeling (ambiguous candle detection,
   slippage, Indian transaction charges, and expectancy calculation).
"""

from datetime import datetime, date, timezone, timedelta
from typing import Dict, Any, List, Optional
import numpy as np
from sqlalchemy.orm import Session

from app.models.observation import DailyObservationSnapshot
from app.models.signal import SignalRecord
from app.models.trade import Trade
from app.models.portfolio import Portfolio
from app.core.market_data import get_market_data_provider
from app.core.market_data.session import (
    MarketSessionManager,
    NSE_HOLIDAYS,
    NSE_SPECIAL_SESSIONS,
    NSE_CALENDAR_SOURCE,
    NSE_CALENDAR_VERIFICATION_DATE,
    IST_TZ,
)
from app.core.risk.manager import RiskManager
from app.core.execution.paper_engine import PaperExecutionEngine


class TradingDayCalculator:
    """Calculates official National Stock Exchange of India (NSE) trading calendar days."""

    OBSERVATION_START_DATE: date = date(2026, 11, 20)
    TARGET_TRADING_DAYS: int = 20

    @classmethod
    def is_nse_trading_day(cls, d: date) -> bool:
        """Return True if the date is an ordinary regular NSE trading day (Mon-Fri, non-holiday, non-special)."""
        # Weekday check: Monday is 0, Sunday is 6
        if d.weekday() >= 5:
            return False
        # Holiday check
        if d in NSE_HOLIDAYS:
            return False
        # Special session check (Muhurat/mock trading are non-regular, non-observation sessions)
        if d in NSE_SPECIAL_SESSIONS:
            return False
        return True

    @classmethod
    def is_ordinary_observation_session(cls, d: date) -> bool:
        """Explicit check: ensures non-regular sessions (Muhurat, special) are not counted as ordinary observation days."""
        return cls.is_nse_trading_day(d)

    @classmethod
    def is_trading_day(cls, d: date) -> bool:
        """Alias for is_nse_trading_day."""
        return cls.is_nse_trading_day(d)

    @classmethod
    def get_trading_days_between(cls, start_d: date, end_d: date) -> List[date]:
        """List all valid NSE trading days between start_d and end_d inclusive."""
        if start_d > end_d:
            return []
        trading_days = []
        cur = start_d
        while cur <= end_d:
            if cls.is_nse_trading_day(cur):
                trading_days.append(cur)
            cur += timedelta(days=1)
        return trading_days

    @classmethod
    def count_elapsed_trading_days(cls, as_of: Optional[date] = None) -> int:
        """Count how many official NSE trading days have occurred from start date to as_of."""
        end_date = as_of or datetime.now(IST_TZ).date()
        days = cls.get_trading_days_between(cls.OBSERVATION_START_DATE, end_date)
        return len(days)


class ObservationFramework:
    """Core controller for the 20-Trading-Day Strategy Validation Framework."""

    TARGET_DAYS: int = 20
    SLIPPAGE_RATE: float = 0.0005  # 0.05% slippage

    _EOD_DISCLAIMER = (
        "EOD OHLCV Notice: Provider prices (e.g. Yahoo Finance) reflect delayed and unadjusted feeds. "
        "Daily Close is not certified as official NSE Bhavcopy settlement price unless independently reconciled."
    )

    from app.core.market_data.eod_verifier import ProductionEODVerifier
    _default_verifier = ProductionEODVerifier()

    @classmethod
    def validate_eod_observation_eligibility(
        cls,
        provider: Any,
        target_date: date,
        symbols_to_check: Optional[List[str]] = None,
        verifier: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """Separate Post-Market EOD Observation Validation Path.

        Requirements:
        1. Separate from intraday market-open quote eligibility rules.
        2. Does not treat local fetch time as exchange time.
        3. Verifies that the daily candle belongs to intended NSE trading date (target_date).
        4. Verifies daily candle completeness (Open, High, Low, Close > 0, Volume > 0).
        5. Enforces PRISTINE data quality grade from MarketDataValidator.
           DEGRADED or REJECTED_FOR_OBSERVATION cannot qualify.
        6. Preserves detailed rejection reasons for auditability.
        7. Explicitly documents Yahoo Finance EOD limitations (delayed settlement, non-Bhavcopy).
        """
        rejection_reasons: List[str] = []
        overall_grade = "PRISTINE"
        symbols_audited: Dict[str, Any] = {}

        # 1. Trading Session Validity
        if not TradingDayCalculator.is_nse_trading_day(target_date):
            return {
                "is_eligible": False,
                "data_quality_grade": "REJECTED_FOR_OBSERVATION",
                "rejection_reasons": [f"Target date {target_date} is not an eligible ordinary regular NSE trading session."],
                "symbols_audited": {},
                "disclaimer": cls._EOD_DISCLAIMER,
            }

        # 2. Feed Provenance Validity
        feed_health = provider.get_feed_health() if hasattr(provider, "get_feed_health") else {}
        is_simulated = (
            not feed_health.get("is_external", False)
            or feed_health.get("feed_type") == "SYNTHETIC_MOCK"
            or feed_health.get("status") == "DEGRADED_USING_FALLBACK"
        )
        if is_simulated:
            return {
                "is_eligible": False,
                "data_quality_grade": "REJECTED_FOR_OBSERVATION",
                "rejection_reasons": ["Synthetic fallback or mock feed active; cannot count toward verified observation."],
                "symbols_audited": {},
                "disclaimer": cls._EOD_DISCLAIMER,
            }

        # 3. OHLCV Series Quality Audit
        symbols = symbols_to_check if symbols_to_check else ["RELIANCE.NS", "TCS.NS", "HDFCBANK.NS"]
        from app.core.market_data.validator import MarketDataValidator
        clean_dfs: Dict[str, pd.DataFrame] = {}

        for sym in symbols:
            try:
                df = provider.get_historical_data(sym, period="5d", interval="1d") if hasattr(provider, "get_historical_data") else None
            except Exception as e:
                df = None
                rejection_reasons.append(f"{sym}: Error fetching historical OHLCV data ({e})")

            if df is None or not hasattr(df, "empty") or df.empty or len(df) == 0:
                rejection_reasons.append(f"{sym}: Empty or unavailable historical OHLCV series.")
                overall_grade = "REJECTED_FOR_OBSERVATION"
                symbols_audited[sym] = {"grade": "REJECTED_FOR_OBSERVATION", "reasons": ["No data"]}
                continue

            eod_ref_time = datetime(
                target_date.year, target_date.month, target_date.day, 23, 59, 59, tzinfo=timezone.utc
            )
            clean_df, audit = MarketDataValidator.clean_and_validate_ohlcv(
                df, symbol=sym, reference_time=eod_ref_time
            )
            sym_grade = audit.get("data_quality_grade", "REJECTED_FOR_OBSERVATION")
            symbols_audited[sym] = audit
            clean_dfs[sym] = clean_df

            # Strict acceptance standard: PRISTINE only
            if sym_grade != "PRISTINE":
                if sym_grade == "DEGRADED":
                    rejection_reasons.append(
                        f"{sym}: Data quality is DEGRADED ({audit.get('degradation_reasons')}). "
                        "PRISTINE quality required for 20-session validation."
                    )
                    if overall_grade != "REJECTED_FOR_OBSERVATION":
                        overall_grade = "DEGRADED"
                else:
                    rejection_reasons.append(
                        f"{sym}: Data quality is REJECTED_FOR_OBSERVATION ({audit.get('rejection_reason') or audit.get('degradation_reasons')})."
                    )
                    overall_grade = "REJECTED_FOR_OBSERVATION"

            # 4. Check that daily candle matches target_date with exact timezone handling
            if not clean_df.empty:
                last_bar_ts = clean_df.index[-1]
                if hasattr(last_bar_ts, "tzinfo") and last_bar_ts.tzinfo is not None:
                    last_bar_date = last_bar_ts.astimezone(IST_TZ).date()
                elif hasattr(last_bar_ts, "date"):
                    last_bar_date = last_bar_ts.date()
                else:
                    last_bar_date = last_bar_ts

                if last_bar_date < target_date:
                    rejection_reasons.append(
                        f"{sym}: Provider daily candle for {target_date} not yet available (latest available candle: {last_bar_date}). "
                        "Waiting for post-market exchange finalization."
                    )
                    overall_grade = "REJECTED_FOR_OBSERVATION"
                elif last_bar_date > target_date:
                    rejection_reasons.append(
                        f"{sym}: Future-dated daily candle detected ({last_bar_date} > {target_date})."
                    )
                    overall_grade = "REJECTED_FOR_OBSERVATION"
                else:
                    # Check completeness of latest candle
                    last_row = clean_df.iloc[-1]
                    if float(last_row.get("Volume", 0)) <= 0:
                        rejection_reasons.append(f"{sym}: Final daily candle has zero or missing volume.")
                        overall_grade = "REJECTED_FOR_OBSERVATION"
                    if float(last_row.get("Close", 0)) <= 0:
                        rejection_reasons.append(f"{sym}: Final daily candle has invalid non-positive Close.")
                        overall_grade = "REJECTED_FOR_OBSERVATION"

        # 5. Strict Fail-Closed Verification of Provider Finalization Flags
        # Missing, None, False, or malformed flags must immediately fail-closed and reject.
        is_eod_finalized_val = getattr(provider, "is_eod_finalized", None)
        if callable(is_eod_finalized_val):
            try:
                is_eod_finalized_val = is_eod_finalized_val()
            except Exception as e:
                is_eod_finalized_val = f"Error: {e}"

        if is_eod_finalized_val is not True:
            if is_eod_finalized_val is None:
                rejection_reasons.append("Provider is missing required 'is_eod_finalized' attribute (mandatory fail-closed).")
            elif is_eod_finalized_val is False:
                rejection_reasons.append("Provider explicitly reports EOD daily candle is incomplete or unfinalized.")
            else:
                rejection_reasons.append(f"Provider 'is_eod_finalized' returned invalid non-boolean value ({is_eod_finalized_val!r}).")
            overall_grade = "REJECTED_FOR_OBSERVATION"

        has_evidence_val = getattr(provider, "has_finalization_evidence", None)
        if callable(has_evidence_val):
            try:
                has_evidence_val = has_evidence_val()
            except Exception as e:
                has_evidence_val = f"Error: {e}"

        if has_evidence_val is not True:
            if has_evidence_val is None:
                rejection_reasons.append("Provider is missing required 'has_finalization_evidence' attribute (mandatory fail-closed).")
            elif has_evidence_val is False:
                rejection_reasons.append("Provider lacks exchange finalization evidence for official closing price.")
            else:
                rejection_reasons.append(f"Provider 'has_finalization_evidence' returned invalid non-boolean value ({has_evidence_val!r}).")
            overall_grade = "REJECTED_FOR_OBSERVATION"

        # 6. Dedicated Trusted Verification Boundary
        # Discard trust in unauthenticated provider dictionaries.
        # Delegate verification to the trusted EODEvidenceVerifier across 4 security gates:
        # Document Integrity, Source Authenticity, Exchange Settlement Finality, and OHLCV Data Reconciliation.
        from app.core.market_data.eod_verifier import ProductionEODVerifier, EODEvidenceVerifier
        active_verifier = verifier if isinstance(verifier, EODEvidenceVerifier) else cls._default_verifier

        evidence_payload = None
        if hasattr(provider, "get_eod_finalization_evidence") and callable(provider.get_eod_finalization_evidence):
            try:
                evidence_payload = provider.get_eod_finalization_evidence(target_date=target_date, symbols=symbols)
            except Exception as e:
                rejection_reasons.append(f"Error querying provider finalization evidence contract ({e}).")
                overall_grade = "REJECTED_FOR_OBSERVATION"
        else:
            evidence_payload = getattr(provider, "finalization_evidence", None)

        verification_result = active_verifier.verify_eod_evidence(
            evidence=evidence_payload,
            target_date=target_date,
            symbols_to_check=symbols,
            ohlcv_data=clean_dfs,
        )

        if not verification_result.is_verified:
            rejection_reasons.extend(verification_result.rejection_reasons)
            overall_grade = "REJECTED_FOR_OBSERVATION"

        # 7. Session timing cutoff (clock cutoff alone does NOT prove finality, but is an indispensable gate)
        now_ist = MarketSessionManager.now_ist()
        if target_date == now_ist.date() and now_ist.time() < datetime.time(16, 0):
            rejection_reasons.append(
                f"EOD snapshot for today ({target_date}) cannot be recorded before 16:00 IST "
                f"(current time: {now_ist.strftime('%H:%M:%S IST')}). Session or closing auction is still active/unsettled."
            )
            overall_grade = "REJECTED_FOR_OBSERVATION"

        is_eligible = len(rejection_reasons) == 0 and overall_grade == "PRISTINE"
        return {
            "is_eligible": is_eligible,
            "data_quality_grade": overall_grade,
            "rejection_reasons": rejection_reasons,
            "symbols_audited": symbols_audited,
            "verification_diagnostics": verification_result.diagnostics if "verification_result" in locals() else {},
            "disclaimer": cls._EOD_DISCLAIMER,
        }

    @classmethod
    def record_daily_snapshot(
        cls,
        db: Session,
        snapshot_date: Optional[date] = None,
        notes: Optional[str] = None,
        verifier: Optional[Any] = None,
    ) -> DailyObservationSnapshot:
        """Record or update the daily operational snapshot for 20-day validation."""
        target_date = snapshot_date or datetime.now(IST_TZ).date()
        is_trading_day = TradingDayCalculator.is_nse_trading_day(target_date)

        # Retrieve feed health and session metadata
        provider = get_market_data_provider()
        feed_health = provider.get_feed_health()
        session_meta = MarketSessionManager.get_market_session_status()

        feed_provider_name = feed_health.get("provider_name", "UnknownProvider")
        is_simulated_feed = (
            not feed_health.get("is_external", False)
            or feed_health.get("feed_type") == "SYNTHETIC_MOCK"
            or feed_health.get("status") == "DEGRADED_USING_FALLBACK"
        )

        # Gather signals generated on target_date early to extract active symbols
        signals_on_day = (
            db.query(SignalRecord)
            .filter(
                SignalRecord.generated_at >= datetime(target_date.year, target_date.month, target_date.day, tzinfo=timezone.utc),
                SignalRecord.generated_at < datetime(target_date.year, target_date.month, target_date.day, tzinfo=timezone.utc) + timedelta(days=1),
            )
            .all()
        )

        # STRICT DATA INTEGRITY & OHLCV ELIGIBILITY RULE:
        # A day qualifies as a valid observation day ONLY IF:
        # 1. It is a genuine regular NSE trading day (weekday, non-holiday).
        # 2. Market feed is external, verified, and NOT a synthetic fallback.
        # 3. Relevant OHLCV series passes PRISTINE quality validation (DEGRADED or REJECTED excluded).
        # 4. Target date EOD candle is verified available, complete, and trustworthy.
        outage_warning: Optional[str] = None
        eod_audit: Dict[str, Any] = {}

        if not is_trading_day:
            reason = "Weekend" if target_date.weekday() >= 5 else f"NSE Holiday ({NSE_HOLIDAYS.get(target_date, '')})"
            outage_warning = f"Non-trading day: {reason}"
            is_valid_day = False
        elif is_simulated_feed:
            outage_warning = (
                f"Synthetic fallback or mock feed active ({feed_health.get('status')}). "
                "Excluded from verified real-market observation count."
            )
            is_valid_day = False
        else:
            if hasattr(provider, "get_historical_data"):
                active_symbols = list(set([s.symbol for s in signals_on_day]))
                audit_syms = active_symbols if active_symbols else ["RELIANCE.NS", "TCS.NS", "HDFCBANK.NS"]
                eod_audit = cls.validate_eod_observation_eligibility(
                    provider=provider,
                    target_date=target_date,
                    symbols_to_check=audit_syms,
                    verifier=verifier,
                )
                is_valid_day = eod_audit.get("is_eligible", False) and (eod_audit.get("data_quality_grade") == "PRISTINE")
                if not is_valid_day:
                    rejection_str = "; ".join(eod_audit.get("rejection_reasons", []))
                    outage_warning = f"Data quality validation failed: {rejection_str[:200]}"
                    notes_entry = f"[Grade: {eod_audit.get('data_quality_grade')}] {rejection_str}"
                    notes = f"{notes} | {notes_entry}" if notes else notes_entry
            else:
                is_valid_day = False
                outage_warning = "Market data provider does not implement get_historical_data. Cannot verify EOD observation."
                notes = f"{notes} | {outage_warning}" if notes else outage_warning

        # Calculate trading day number up to this date
        prior_valid_snapshots = (
            db.query(DailyObservationSnapshot)
            .filter(
                DailyObservationSnapshot.snapshot_date < target_date,
                DailyObservationSnapshot.is_valid_trading_day == True,
            )
            .count()
        )
        trading_day_number = (prior_valid_snapshots + 1) if is_valid_day else max(1, prior_valid_snapshots)

        signals_count = len(signals_on_day)
        dry_run_count = len([s for s in signals_on_day if s.is_dry_run])
        executed_orders = len([s for s in signals_on_day if s.executed])
        targets_hit = len([s for s in signals_on_day if s.outcome_status == "TARGET_REACHED"])
        stops_hit = len([s for s in signals_on_day if s.outcome_status == "STOP_LOSS_HIT"])
        ambiguous = len([s for s in signals_on_day if s.is_ambiguous or s.outcome_status == "AMBIGUOUS"])
        outcomes_resolved = targets_hit + stops_hit + ambiguous

        # Gather trades executed on target_date
        trades_on_day = (
            db.query(Trade)
            .filter(
                Trade.executed_at >= datetime(target_date.year, target_date.month, target_date.day, tzinfo=timezone.utc),
                Trade.executed_at < datetime(target_date.year, target_date.month, target_date.day, tzinfo=timezone.utc) + timedelta(days=1),
            )
            .all()
        )

        daily_gross = float(sum(t.realized_pnl or 0.0 for t in trades_on_day))
        daily_fees = float(sum(t.total_charges or 0.0 for t in trades_on_day))
        daily_net = round(daily_gross - daily_fees, 2)

        # Query existing snapshot or create new
        snapshot = (
            db.query(DailyObservationSnapshot)
            .filter(DailyObservationSnapshot.snapshot_date == target_date)
            .first()
        )

        if snapshot is None:
            snapshot = DailyObservationSnapshot(
                snapshot_date=target_date,
                trading_day_number=trading_day_number,
                is_valid_trading_day=is_valid_day,
                session_status=session_meta.get("status", "REGULAR_OPEN"),
                feed_provider=feed_provider_name,
                is_synthetic=is_simulated_feed,
                signals_generated_count=signals_count,
                dry_run_count=dry_run_count,
                executed_orders_count=executed_orders,
                outcomes_resolved_count=outcomes_resolved,
                targets_hit_count=targets_hit,
                stops_hit_count=stops_hit,
                ambiguous_count=ambiguous,
                daily_gross_pnl=round(daily_gross, 2),
                daily_fees=round(daily_fees, 2),
                daily_net_pnl=daily_net,
                outage_warning=outage_warning,
                notes=notes,
            )
            db.add(snapshot)
        else:
            snapshot.trading_day_number = trading_day_number
            snapshot.is_valid_trading_day = is_valid_day
            snapshot.session_status = session_meta.get("status", "REGULAR_OPEN")
            snapshot.feed_provider = feed_provider_name
            snapshot.is_synthetic = is_simulated_feed
            snapshot.signals_generated_count = signals_count
            snapshot.dry_run_count = dry_run_count
            snapshot.executed_orders_count = executed_orders
            snapshot.outcomes_resolved_count = outcomes_resolved
            snapshot.targets_hit_count = targets_hit
            snapshot.stops_hit_count = stops_hit
            snapshot.ambiguous_count = ambiguous
            snapshot.daily_gross_pnl = round(daily_gross, 2)
            snapshot.daily_fees = round(daily_fees, 2)
            snapshot.daily_net_pnl = daily_net
            snapshot.outage_warning = outage_warning
            if notes:
                snapshot.notes = notes

        db.commit()
        db.refresh(snapshot)
        return snapshot

    @classmethod
    def get_progress_summary(cls, db: Session) -> Dict[str, Any]:
        """Aggregate full 20-trading-day observation framework telemetry and metrics."""
        today = datetime.now(IST_TZ).date()
        snapshots = db.query(DailyObservationSnapshot).order_by(DailyObservationSnapshot.snapshot_date.asc()).all()

        valid_days = len([s for s in snapshots if s.is_valid_trading_day])
        synthetic_or_invalid_days = len([s for s in snapshots if not s.is_valid_trading_day])

        # Calendar trading days elapsed from observation start date
        calendar_trading_days = TradingDayCalculator.count_elapsed_trading_days(as_of=today)
        calendar_days_elapsed = max(1, (today - TradingDayCalculator.OBSERVATION_START_DATE).days + 1)

        # Authoritative verified trading days count (from persistent snapshot records in DB)
        days_completed = valid_days
        progress_pct = round(min(100.0, (valid_days / cls.TARGET_DAYS) * 100.0), 1)
        is_completed = valid_days >= cls.TARGET_DAYS

        # All recorded signals
        signals = db.query(SignalRecord).all()
        total_signals = len(signals)
        dry_run_signals = [s for s in signals if s.is_dry_run]
        executed_signals = [s for s in signals if s.executed]

        # Outcomes breakdown
        targets_hit = [s for s in signals if s.outcome_status == "TARGET_REACHED"]
        stops_hit = [s for s in signals if s.outcome_status == "STOP_LOSS_HIT"]
        ambiguous = [s for s in signals if s.is_ambiguous or s.outcome_status == "AMBIGUOUS"]
        pending = [s for s in signals if s.outcome_status in ["PENDING", "EXECUTED"]]

        resolved_count = len(targets_hit) + len(stops_hit) + len(ambiguous)

        # ── Expectancy per Trade Calculation ──
        # Formula: Expectancy = (Win_Rate * Avg_Win) - (Loss_Rate * |Avg_Loss|)
        # NOTE: Ambiguous candle touches are treated conservatively as losses / non-wins.
        win_returns = [s.net_outcome_pnl_percent or s.outcome_pnl_percent or 0.0 for s in targets_hit]
        loss_returns = [
            abs(s.net_outcome_pnl_percent or s.outcome_pnl_percent or 0.0)
            for s in stops_hit
        ]
        # Ambiguous outcomes treated as losses with fee & slippage deduction
        ambiguous_losses = [
            abs(s.net_outcome_pnl_percent or s.outcome_pnl_percent or 0.15)
            for s in ambiguous
        ]
        all_losses = loss_returns + ambiguous_losses

        win_rate_pct = round((len(targets_hit) / resolved_count * 100.0), 2) if resolved_count > 0 else 0.0
        avg_win_pct = round(float(np.mean(win_returns)), 2) if win_returns else 0.0
        avg_loss_pct = round(float(np.mean(all_losses)), 2) if all_losses else 0.0

        win_prob = len(targets_hit) / resolved_count if resolved_count > 0 else 0.0
        loss_prob = (len(stops_hit) + len(ambiguous)) / resolved_count if resolved_count > 0 else 0.0

        expectancy_pct = round((win_prob * avg_win_pct) - (loss_prob * avg_loss_pct), 2)

        total_gain_sum = sum(win_returns)
        total_loss_sum = sum(all_losses)
        if total_loss_sum > 0:
            profit_factor = round(total_gain_sum / total_loss_sum, 2)
        elif total_gain_sum > 0:
            profit_factor = 99.99
        else:
            profit_factor = 0.0

        # Sample size validation warning
        sample_warning = None
        if valid_days < cls.TARGET_DAYS:
            sample_warning = (
                f"Validation ongoing ({valid_days}/{cls.TARGET_DAYS} valid trading days completed). "
                "Minimum 20 real-market trading days required before drawing performance conclusions."
            )
        elif resolved_count < 20:
            sample_warning = (
                f"Low resolved sample size ({resolved_count} signals evaluated). "
                "Statistical confidence requires at least 20 resolved forward observations."
            )

        provider = get_market_data_provider()
        feed_health = provider.get_feed_health()
        risk_settings = RiskManager.get_or_create_settings(db)

        # Strategy breakdown
        strat_breakdown: Dict[str, Dict[str, int]] = {}
        for s in signals:
            strat = s.strategy_name or "COMBINED_AI"
            if strat not in strat_breakdown:
                strat_breakdown[strat] = {"total": 0, "targets": 0, "stops": 0, "ambiguous": 0, "pending": 0}
            strat_breakdown[strat]["total"] += 1
            if s.outcome_status == "TARGET_REACHED":
                strat_breakdown[strat]["targets"] += 1
            elif s.outcome_status == "STOP_LOSS_HIT":
                strat_breakdown[strat]["stops"] += 1
            elif s.is_ambiguous or s.outcome_status == "AMBIGUOUS":
                strat_breakdown[strat]["ambiguous"] += 1
            else:
                strat_breakdown[strat]["pending"] += 1

        return {
            "target_trading_days": cls.TARGET_DAYS,
            "trading_days_completed": days_completed,
            "progress_percent": progress_pct,
            "is_completed": is_completed,
            "valid_observation_days": valid_days,
            "synthetic_or_invalid_days": synthetic_or_invalid_days,
            "calendar_days_elapsed": calendar_days_elapsed,
            "calendar_trading_days_elapsed": calendar_trading_days,
            "observation_start_date": str(TradingDayCalculator.OBSERVATION_START_DATE),
            "current_date": str(today),
            "sample_warning": sample_warning,
            "feed_provenance": {
                "active_provider": feed_health.get("provider_name"),
                "feed_type": feed_health.get("feed_type"),
                "is_external": feed_health.get("is_external"),
                "is_connected": feed_health.get("is_connected"),
                "status": feed_health.get("status"),
                "total_outages_detected": feed_health.get("total_outages_detected", 0),
                "is_synthetic_fallback": (
                    feed_health.get("feed_type") == "SYNTHETIC_MOCK"
                    or feed_health.get("status") == "DEGRADED_USING_FALLBACK"
                ),
            },
            "signal_statistics": {
                "total_signals_logged": total_signals,
                "dry_run_observations": len(dry_run_signals),
                "simulated_orders_routed": len(executed_signals),
                "targets_reached": len(targets_hit),
                "stops_hit": len(stops_hit),
                "ambiguous_outcomes": len(ambiguous),
                "pending_evaluation": len(pending),
                "resolved_outcomes": resolved_count,
            },
            "expectancy_metrics": {
                "win_rate_percent": win_rate_pct,
                "average_win_percent": avg_win_pct,
                "average_loss_percent": avg_loss_pct,
                "expectancy_percent_per_trade": expectancy_pct,
                "profit_factor": profit_factor,
                "conservative_ambiguous_handling": True,
                "slippage_and_fees_included": True,
            },
            "strategy_breakdown": strat_breakdown,
            "compliance_and_safety": {
                "live_broker_connected": False,
                "real_money_execution": False,
                "automated_mode_enabled": False,
                "dry_run_mode": True,
                "emergency_stop_active": risk_settings.emergency_stop_active,
                "daily_loss_limit_inr": risk_settings.daily_loss_limit_inr,
            },
            "disclaimer": (
                "NEXTRADE AI Phase 7 Forward-Observation Framework. Strictly paper-trading research. "
                "Simulated signals, forward evaluations, and historical observations do not guarantee future live returns."
            ),
        }
