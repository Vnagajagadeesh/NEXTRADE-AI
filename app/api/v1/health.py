"""NEXTRADE AI - Health API Endpoint."""

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session
from sqlalchemy import text

from app.config import settings
from app.database import get_db
from app.schemas.health import HealthResponse

router = APIRouter(tags=["System Health"])


@router.get("/health", response_model=HealthResponse)
def get_health_status(request: Request, db: Session = Depends(get_db)):
    """System health check endpoint verifying database connectivity and safety mode."""
    db_ok = False
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False

    worker_active = getattr(request.app.state, "telegram_worker_active", False)

    return HealthResponse(
        status="healthy" if db_ok else "degraded",
        app_name=settings.APP_NAME,
        version=settings.APP_VERSION,
        database_connected=db_ok,
        paper_trading_only=True,
        environment=settings.ENVIRONMENT,
        telegram_configured=settings.is_telegram_configured(),
        telegram_enabled=settings.is_notifications_enabled,
        telegram_worker_active=worker_active,
    )
