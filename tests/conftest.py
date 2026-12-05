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


@pytest.fixture()
def isolated_paper_db(db):
    """
    Seed an isolated in-memory paper-trading baseline for database-invariance tests.
    Replaces direct disk access to data/paper_trading.db so tests pass in clean environments.
    """
    from app.models.portfolio import Portfolio, Position
    from app.models.order import Order, OrderSide, OrderType, OrderStatus
    from app.models.trade import Trade

    portfolio = Portfolio(
        id=1,
        name="Primary Paper Portfolio",
        initial_capital=1000.0,
        cash_balance=643.56,
        currency="INR",
        is_paper=True,
    )
    db.add(portfolio)
    db.flush()

    order1 = Order(
        order_id="ORD-BASE-001",
        portfolio_id=portfolio.id,
        symbol="RELIANCE.NS",
        side=OrderSide.BUY,
        order_type=OrderType.MARKET,
        quantity=1,
        price=350.0,
        execution_price=350.0,
        status=OrderStatus.FILLED,
        is_paper=True,
    )
    order2 = Order(
        order_id="ORD-BASE-002",
        portfolio_id=portfolio.id,
        symbol="TCS.NS",
        side=OrderSide.BUY,
        order_type=OrderType.LIMIT,
        quantity=1,
        price=350.0,
        execution_price=0.0,
        status=OrderStatus.CANCELLED,
        is_paper=True,
    )
    db.add_all([order1, order2])
    db.flush()

    trade1 = Trade(
        trade_id="TRD-BASE-001",
        order_id=order1.id,
        portfolio_id=portfolio.id,
        symbol="RELIANCE.NS",
        side=OrderSide.BUY,
        quantity=1,
        price=350.0,
        gross_amount=350.0,
        net_amount=356.44,
        is_paper=True,
    )
    trade2 = Trade(
        trade_id="TRD-BASE-002",
        order_id=order2.id,
        portfolio_id=portfolio.id,
        symbol="TCS.NS",
        side=OrderSide.BUY,
        quantity=0,
        price=0.0,
        gross_amount=0.0,
        net_amount=0.0,
        is_paper=True,
    )
    pos1 = Position(
        portfolio_id=portfolio.id,
        symbol="TATASTEEL.NS",
        exchange="NSE",
        quantity=2,
        average_price=178.0,
        current_price=178.0,
    )
    db.add_all([trade1, trade2, pos1])
    db.flush()
    yield db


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
