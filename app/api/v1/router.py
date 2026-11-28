"""NEXTRADE AI - API v1 Router Aggregator."""

from fastapi import APIRouter

from app.api.v1.health import router as health_router
from app.api.v1.universe import router as universe_router
from app.api.v1.market_data import router as market_data_router
from app.api.v1.analysis import router as analysis_router
from app.api.v1.prediction import router as prediction_router
from app.api.v1.signals import router as signals_router
from app.api.v1.orders import router as orders_router
from app.api.v1.portfolio import router as portfolio_router
from app.api.v1.trades import router as trades_router
from app.api.v1.risk import router as risk_router
from app.api.v1.screening import router as screening_router
from app.api.v1.backtest import router as backtest_router
from app.api.v1.automated_trading import router as automated_trading_router
from app.api.v1.performance import router as performance_router
from app.api.v1.observation import router as observation_router
from app.api.v1.broker import router as broker_router
from app.api.v1.monitor import router as monitor_router
from app.api.v1.research import router as research_router
from app.api.v1.telegram import router as telegram_router

api_router = APIRouter()

api_router.include_router(health_router)
api_router.include_router(universe_router)
api_router.include_router(market_data_router)
api_router.include_router(analysis_router)
api_router.include_router(prediction_router)
api_router.include_router(signals_router)
api_router.include_router(orders_router)
api_router.include_router(portfolio_router)
api_router.include_router(trades_router)
api_router.include_router(risk_router)
api_router.include_router(screening_router)
api_router.include_router(backtest_router)
api_router.include_router(automated_trading_router)
api_router.include_router(performance_router)
api_router.include_router(observation_router)
api_router.include_router(broker_router)
api_router.include_router(monitor_router)
api_router.include_router(research_router)
api_router.include_router(telegram_router)
