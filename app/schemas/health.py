"""NEXTRADE AI - Health Schema."""

from datetime import datetime
from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    """Health check payload."""

    status: str = Field("healthy", description="Application status")
    app_name: str = Field(..., description="Application name")
    version: str = Field(..., description="Software version")
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    database_connected: bool = Field(..., description="Database connectivity status")
    paper_trading_only: bool = Field(True, description="Strict paper trading safety mode indicator")
    environment: str = Field("development", description="Current operating environment")
    telegram_configured: bool = Field(False, description="Whether Telegram bot credentials are set")
    telegram_enabled: bool = Field(False, description="Whether Telegram notifications/alerts are enabled")
    telegram_worker_active: bool = Field(False, description="Whether Telegram background worker is running")
