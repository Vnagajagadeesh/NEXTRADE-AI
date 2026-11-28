"""NEXTRADE AI - Test Configuration and Fixtures.

ARCHITECTURE DECISION: Due to Windows IocpProactor + asyncio incompatibility with
starlette.testclient in sandbox environments, all tests use direct service-layer calls
with injected SQLAlchemy sessions. This is the correct testing strategy regardless —
it tests business logic, not HTTP transport.
"""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from unittest.mock import patch, MagicMock

from app.database import Base
from app.core.market_data.mock_adapter import MockMarketDataProvider

# In-memory SQLite for isolated test execution
SQLALCHEMY_TEST_DATABASE_URL = "sqlite:///:memory:"

engine = create_engine(
    SQLALCHEMY_TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Shared mock provider — deterministic, zero-network
MOCK_PROVIDER = MockMarketDataProvider(seed=42)


@pytest.fixture(scope="session", autouse=True)
def setup_test_db():
    """Create all tables in-memory once per test session."""
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def db():
    """
    Provide a fresh rolled-back database session per test.
    Guarantees full isolation between tests.
    """
    connection = engine.connect()
    transaction = connection.begin()
    session = TestingSessionLocal(bind=connection)
    yield session
    session.close()
    transaction.rollback()
    connection.close()


@pytest.fixture(autouse=True)
def mock_market_provider():
    """
    Globally replace the market data provider with MockMarketDataProvider
    for every test. Prevents any yfinance / network calls.
    """
    with patch(
        "app.core.market_data._data_provider_instance",
        MOCK_PROVIDER,
    ):
        with patch(
            "app.core.execution.paper_engine.get_market_data_provider",
            return_value=MOCK_PROVIDER,
        ):
            with patch(
                "app.core.signals.generator.get_market_data_provider",
                return_value=MOCK_PROVIDER,
            ):
                with patch(
                    "app.api.v1.market_data.get_market_data_provider",
                    return_value=MOCK_PROVIDER,
                ):
                    with patch(
                        "app.api.v1.analysis.get_market_data_provider",
                        return_value=MOCK_PROVIDER,
                    ):
                        with patch(
                            "app.api.v1.prediction.get_market_data_provider",
                            return_value=MOCK_PROVIDER,
                        ):
                            yield MOCK_PROVIDER
