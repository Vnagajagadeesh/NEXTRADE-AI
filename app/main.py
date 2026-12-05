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
from fastapi import FastAPI, Request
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

# SECURITY: Suppress httpx/httpcore request logging which leaks the full bot token in API URLs
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifecycle events: initialize database on startup and optionally spawn Telegram worker."""
    logger.info("Initializing NEXTRADE AI database schema...")
    init_db()
    logger.info("Database schema initialized successfully.")
    logger.info(
        f"NEXTRADE AI started. MODE: REAL TRADING READINESS. Live Trading: {settings.LIVE_TRADING_ENABLED}"
    )

    worker_task = None
    worker_instance = None
    app.state.telegram_worker_active = False

    if getattr(settings, "RUN_TELEGRAM_WORKER", False):
        try:
            from app.services.telegram.worker import TelegramWorker
            logger.info("Spawning embedded TelegramWorker from FastAPI lifespan...")
            worker_instance = TelegramWorker()
            worker_task = asyncio.create_task(worker_instance.run())
            app.state.telegram_worker_active = True
            logger.info("Embedded TelegramWorker successfully launched in background.")
        except Exception as e:
            logger.error(f"Failed to start embedded TelegramWorker: {e}", exc_info=True)

    yield

    if worker_instance and worker_task:
        logger.info("Stopping embedded TelegramWorker...")
        worker_instance.stop()
        try:
            await asyncio.wait_for(worker_task, timeout=10.0)
        except asyncio.TimeoutError:
            worker_task.cancel()
        except Exception as e:
            logger.warning(f"Error during worker shutdown: {e}")
        app.state.telegram_worker_active = False

    logger.info("Shutting down NEXTRADE AI server.")


_expose_docs = settings.ENVIRONMENT.strip().lower() != "production"

app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description=(
        "Production-grade intelligent Indian equity market analysis and real Groww trading platform.\n\n"
        "**SAFETY NOTICE**: Real trading mode with strict safety locks. Live order placement requires explicit authorization."
    ),
    lifespan=lifespan,
    docs_url="/docs" if _expose_docs else None,
    redoc_url="/redoc" if _expose_docs else None,
    openapi_url="/openapi.json" if _expose_docs else None,
)

# CORS Middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-API-Key"],
)


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    """Attach baseline HTTP security headers and prevent caching of API responses."""
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    if request.url.path.startswith(settings.API_V1_PREFIX):
        response.headers["Cache-Control"] = "no-store"
    return response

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
