"""NEXTRADE AI - Database Connection & Session Management.

Provides an engine and session factory supporting SQLite locally and PostgreSQL in production.
Enforces Write-Ahead Logging (WAL) and busy timeouts for robust concurrent SQLite operation.
"""

from pathlib import Path
from sqlalchemy import create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker

from app.config import settings

# Ensure data directory exists for SQLite
db_url = settings.DATABASE_URL
is_sqlite = db_url.startswith("sqlite")

if is_sqlite:
    path_part = db_url.replace("sqlite:///", "")
    db_file_path = Path(path_part).resolve()
    db_file_path.parent.mkdir(parents=True, exist_ok=True)
    connect_args = {"check_same_thread": False, "timeout": 30}
else:
    connect_args = {}

engine = create_engine(
    db_url,
    connect_args=connect_args,
    echo=False,  # Keep logs clean and avoid thread blocking on stdout
)

# Enable WAL mode and busy timeout for SQLite concurrency
if is_sqlite:
    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def check_sqlite_integrity() -> bool:
    """Run non-destructive SQLite PRAGMA quick_check (Phase 73)."""
    if not is_sqlite:
        return True
    with engine.connect() as conn:
        try:
            row = conn.exec_driver_sql("PRAGMA quick_check").fetchone()
            return bool(row and str(row[0]).lower() == "ok")
        except Exception:
            return False


def get_db():
    """FastAPI dependency for yielding database sessions."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    """Initialize database tables and run safe incremental migrations."""
    # Import all models to ensure they are registered with Base.metadata
    from app.models import portfolio, order, trade, risk, signal, observation  # noqa: F401

    Base.metadata.create_all(bind=engine)

    # Safe schema migration for SQLite: add missing columns if upgrading
    if is_sqlite:
        with engine.connect() as conn:
            cursor = conn.connection.cursor()
            try:
                # Check columns in signal_records
                cursor.execute("PRAGMA table_info(signal_records)")
                existing_cols = {row[1] for row in cursor.fetchall()}
                if existing_cols:
                    if "is_dry_run" not in existing_cols:
                        cursor.execute("ALTER TABLE signal_records ADD COLUMN is_dry_run BOOLEAN DEFAULT 1 NOT NULL")
                    if "data_source" not in existing_cols:
                        cursor.execute("ALTER TABLE signal_records ADD COLUMN data_source VARCHAR(50) DEFAULT 'SYNTHETIC_MOCK'")
                    if "market_session_status" not in existing_cols:
                        cursor.execute("ALTER TABLE signal_records ADD COLUMN market_session_status VARCHAR(50) DEFAULT 'REGULAR_OPEN'")
                    if "source_timestamp" not in existing_cols:
                        cursor.execute("ALTER TABLE signal_records ADD COLUMN source_timestamp VARCHAR(50)")
                    if "is_ambiguous" not in existing_cols:
                        cursor.execute("ALTER TABLE signal_records ADD COLUMN is_ambiguous BOOLEAN DEFAULT 0 NOT NULL")
                    if "bars_to_outcome" not in existing_cols:
                        cursor.execute("ALTER TABLE signal_records ADD COLUMN bars_to_outcome INTEGER")
                    if "slippage_and_fees_pct" not in existing_cols:
                        cursor.execute("ALTER TABLE signal_records ADD COLUMN slippage_and_fees_pct FLOAT DEFAULT 0.15 NOT NULL")
                    if "net_outcome_pnl_percent" not in existing_cols:
                        cursor.execute("ALTER TABLE signal_records ADD COLUMN net_outcome_pnl_percent FLOAT")
                    conn.connection.commit()
            except Exception:
                pass
            finally:
                cursor.close()
