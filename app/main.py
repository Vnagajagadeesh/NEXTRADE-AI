"""NEXTRADE AI - FastAPI Application Server.

Production-grade modular backend for AI-powered Indian equity market analysis & paper trading.
Features:
- Strict Paper Trading only safety policies.
- Comprehensive REST APIs.
- CORS protection.
- OpenAPI Interactive Documentation (/docs, /redoc).
"""

import sys
import asyncio
import logging

# Ensure reliable Windows asyncio threadpool execution
if sys.platform == "win32":
    try:
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    except Exception:
        pass

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.database import init_db
from app.api.v1.router import api_router

# Configure logging
logging.basicConfig(
    level=logging.INFO if not settings.DEBUG else logging.DEBUG,
    format="%(asctime)s - [%(levelname)s] - %(name)s - %(message)s",
)
logger = logging.getLogger("nextrade_ai")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifecycle events: initialize database on startup."""
    logger.info("Initializing NEXTRADE AI database schema...")
    init_db()
    logger.info("Database schema initialized successfully.")
    logger.info(
        f"NEXTRADE AI started. MODE: REAL TRADING READINESS. Live Trading: {settings.LIVE_TRADING_ENABLED}"
    )
    yield
    logger.info("Shutting down NEXTRADE AI server.")


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description=(
        "Production-grade intelligent Indian equity market analysis and real Groww trading platform.\n\n"
        "**SAFETY NOTICE**: Real trading mode with strict safety locks. Live order placement requires explicit authorization."
    ),
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

# CORS Middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount API v1 router
app.include_router(api_router, prefix=settings.API_V1_PREFIX)


@app.get("/")
def root():
    """Root redirect / index."""
    return {
        "app": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "mode": "REAL_TRADING_READINESS",
        "broker": "GROWW",
        "currency": "INR (₹)",
        "docs": "/docs",
        "health": f"{settings.API_V1_PREFIX}/health",
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host=settings.API_HOST,
        port=settings.API_PORT,
        reload=settings.DEBUG,
    )
