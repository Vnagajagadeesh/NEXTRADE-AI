"""NEXTRADE AI - Health & Config Tests (pure unit, no HTTP transport)."""

from app.config import settings
from app.database import init_db
from sqlalchemy import text


def test_config_app_name():
    assert settings.APP_NAME == "NEXTRADE AI"


def test_config_live_trading_disabled():
    """Safety invariant: live trading must always be False."""
    assert settings.LIVE_TRADING_ENABLED is False


def test_config_paper_trading_disabled():
    """Safety invariant: paper trading is removed, real trading readiness active."""
    assert settings.PAPER_TRADING_ENABLED is False


def test_config_default_capital():
    assert settings.DEFAULT_INITIAL_CAPITAL == 1000.0


def test_config_currency_inr():
    assert settings.CURRENCY == "INR"


def test_database_connectivity(db):
    """Database session executes queries successfully."""
    result = db.execute(text("SELECT 1")).fetchone()
    assert result[0] == 1


def test_database_all_tables_exist(db):
    """All required tables are created."""
    from sqlalchemy import inspect
    from app.database import Base
    import app.models.portfolio  # noqa
    import app.models.order  # noqa
    import app.models.trade  # noqa
    import app.models.risk  # noqa

    Base.metadata.create_all(bind=db.bind)
    inspector = inspect(db.bind)
    tables = inspector.get_table_names()
    for expected in ["portfolios", "positions", "orders", "trades", "risk_settings"]:
        assert expected in tables, f"Missing table: {expected}"
