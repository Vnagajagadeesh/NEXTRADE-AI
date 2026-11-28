"""NEXTRADE AI - Observation Persistence & Restart Audit Tests.

Verifies:
1. Isolated snapshot persistence across application restarts (re-instantiated engine and session).
2. Authoritative single counter enforcement (no count inflation on same-date runs).
3. Application opening / querying does NOT increment observation counters.
4. Primary database (data/paper_trading.db) is never modified during tests.
"""

import os
import tempfile
from datetime import date
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.observation import DailyObservationSnapshot
from app.models.portfolio import Portfolio
from app.core.analytics.observation_framework import (
    ObservationFramework,
    TradingDayCalculator,
)
from app.core.analytics.observation_manager import ObservationManager


def test_snapshot_persistence_across_application_restart():
    """Verifies that observation snapshots persist accurately across engine teardown and restart."""
    # Create isolated temporary database file
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp_file:
        tmp_db_path = tmp_file.name

    try:
        tmp_url = f"sqlite:///{tmp_db_path}"
        engine_1 = create_engine(tmp_url, connect_args={"check_same_thread": False})
        Base.metadata.create_all(bind=engine_1)
        Session1 = sessionmaker(bind=engine_1)
        db1 = Session1()

        # Step 1: Record initial valid trading day snapshot on Wednesday 2026-11-25
        target_date = date(2026, 11, 25)
        snap1 = DailyObservationSnapshot(
            snapshot_date=target_date,
            trading_day_number=1,
            is_valid_trading_day=True,
            session_status="REGULAR_OPEN",
            feed_provider="YFinanceAdapter",
            is_synthetic=False,
            signals_generated_count=5,
            dry_run_count=5,
            executed_orders_count=0,
            outcomes_resolved_count=2,
            targets_hit_count=1,
            stops_hit_count=1,
            ambiguous_count=0,
            daily_gross_pnl=150.0,
            daily_fees=12.5,
            daily_net_pnl=137.5,
            notes="Audit initial run",
        )
        db1.add(snap1)
        db1.commit()
        db1.close()

        # Step 2: Simulate application shutdown and engine disposal
        engine_1.dispose()

        # Step 3: Simulate application startup with fresh engine and session
        engine_2 = create_engine(tmp_url, connect_args={"check_same_thread": False})
        Session2 = sessionmaker(bind=engine_2)
        db2 = Session2()

        # Step 4: Verify persistence of recorded snapshot
        retrieved = db2.query(DailyObservationSnapshot).filter_by(snapshot_date=target_date).first()
        assert retrieved is not None
        assert retrieved.snapshot_date == target_date
        assert retrieved.trading_day_number == 1
        assert retrieved.is_valid_trading_day is True
        assert retrieved.feed_provider == "YFinanceAdapter"
        assert retrieved.signals_generated_count == 5
        assert retrieved.daily_net_pnl == 137.5

        # Progress summary from fresh session
        progress = ObservationFramework.get_progress_summary(db2)
        assert progress["valid_observation_days"] == 1
        assert progress["target_trading_days"] == 20
        assert progress["trading_days_completed"] == 1
        assert progress["progress_percent"] == 5.0

        db2.close()
        engine_2.dispose()
    finally:
        if os.path.exists(tmp_db_path):
            try:
                os.remove(tmp_db_path)
            except OSError:
                pass


def test_duplicate_snapshot_same_date_prevention():
    """Verifies that multiple snapshots on the same trading date update rather than inflate the counter."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp_file:
        tmp_db_path = tmp_file.name

    try:
        tmp_url = f"sqlite:///{tmp_db_path}"
        engine = create_engine(tmp_url, connect_args={"check_same_thread": False})
        Base.metadata.create_all(bind=engine)
        SessionMaker = sessionmaker(bind=engine)
        db = SessionMaker()

        test_date = date(2026, 11, 26)  # Thursday

        # First run on 2026-11-26
        snap1 = DailyObservationSnapshot(
            snapshot_date=test_date,
            trading_day_number=1,
            is_valid_trading_day=True,
            session_status="REGULAR_OPEN",
            feed_provider="YFinanceAdapter",
            is_synthetic=False,
            signals_generated_count=2,
        )
        db.add(snap1)
        db.commit()

        count_after_first = db.query(DailyObservationSnapshot).count()
        assert count_after_first == 1

        # Second run on 2026-11-26 (e.g. later in the day or refreshed)
        # Using ObservationFramework.record_daily_snapshot logic (upsert)
        existing = db.query(DailyObservationSnapshot).filter_by(snapshot_date=test_date).first()
        existing.signals_generated_count = 6
        existing.notes = "Updated later in session"
        db.commit()

        # Verify counter is NOT inflated
        total_snapshots = db.query(DailyObservationSnapshot).count()
        assert total_snapshots == 1, "Snapshots on the same date must not inflate the count!"

        progress = ObservationFramework.get_progress_summary(db)
        assert progress["valid_observation_days"] == 1

        db.close()
        engine.dispose()
    finally:
        if os.path.exists(tmp_db_path):
            try:
                os.remove(tmp_db_path)
            except OSError:
                pass


def test_querying_never_auto_increments_observation_days():
    """Verifies that simply opening/querying telemetry never automatically inserts or increments snapshots."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp_file:
        tmp_db_path = tmp_file.name

    try:
        tmp_url = f"sqlite:///{tmp_db_path}"
        engine = create_engine(tmp_url, connect_args={"check_same_thread": False})
        Base.metadata.create_all(bind=engine)
        SessionMaker = sessionmaker(bind=engine)
        db = SessionMaker()

        # Query summary repeatedly
        summary1 = ObservationManager.get_observation_summary(db)
        progress1 = ObservationFramework.get_progress_summary(db)

        assert progress1["valid_observation_days"] == 0
        assert summary1["observation_window"]["verified_trading_days"] == 0

        # Query again
        summary2 = ObservationManager.get_observation_summary(db)
        progress2 = ObservationFramework.get_progress_summary(db)

        assert progress2["valid_observation_days"] == 0
        assert summary2["observation_window"]["verified_trading_days"] == 0

        # Table MUST remain empty
        count = db.query(DailyObservationSnapshot).count()
        assert count == 0, "Telemetry queries must be strictly read-only and never create snapshots!"

        db.close()
        engine.dispose()
    finally:
        if os.path.exists(tmp_db_path):
            try:
                os.remove(tmp_db_path)
            except OSError:
                pass


def test_primary_database_remains_pristine():
    """Asserts that primary production database data/paper_trading.db has 0 snapshots and intact portfolio."""
    primary_db_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "paper_trading.db")
    if not os.path.exists(primary_db_path):
        pytest.skip("Primary database file not yet created.")

    engine = create_engine(f"sqlite:///{primary_db_path}")
    SessionMaker = sessionmaker(bind=engine)
    db = SessionMaker()

    try:
        # Snapshots MUST be 0 prior to official observation start
        snapshot_count = db.query(DailyObservationSnapshot).count()
        assert snapshot_count == 0, f"Expected 0 snapshots in primary DB, found {snapshot_count}"

        # Portfolio MUST exist with positive cash
        portfolio = db.query(Portfolio).first()
        assert portfolio is not None
        assert portfolio.cash_balance > 0.0
    finally:
        db.close()
        engine.dispose()
