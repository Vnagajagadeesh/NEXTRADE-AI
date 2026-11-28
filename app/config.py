"""NEXTRADE AI - Application Configuration.

Loads settings from environment variables or .env file.
Enforces strict paper-trading safety constraints.
"""

from typing import List, Optional
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration settings."""

    # Project Information
    APP_NAME: str = "NEXTRADE AI"
    APP_VERSION: str = "1.0.0"
    ENVIRONMENT: str = "development"
    DEBUG: bool = True

    # Server Configuration
    API_HOST: str = "127.0.0.1"
    API_PORT: int = 8000
    API_V1_PREFIX: str = "/api/v1"
    ALLOWED_ORIGINS: str = "http://localhost:8501,http://127.0.0.1:8501,http://localhost:3000"

    @property
    def allowed_origins_list(self) -> List[str]:
        """Convert comma-separated origins string to a clean list."""
        return [item.strip() for item in self.ALLOWED_ORIGINS.split(",") if item.strip()]

    # Database Configuration (SQLite default, PostgreSQL compatible)
    DATABASE_URL: str = "sqlite:///./data/paper_trading.db"

    # Real-Money Trading Readiness Policy: Paper trading disabled, Live trading guarded
    PAPER_TRADING_ENABLED: bool = False
    LIVE_TRADING_ENABLED: bool = False

    # Portfolio Settings
    DEFAULT_INITIAL_CAPITAL: float = 1000.0
    CURRENCY: str = "INR"

    # Risk Management Defaults
    MAX_CAPITAL_PER_TRADE_PERCENT: float = 25.0
    MAX_PORTFOLIO_DRAWDOWN_PERCENT: float = 10.0
    DAILY_LOSS_LIMIT_INR: float = 200.0
    EMERGENCY_STOP_ACTIVE: bool = False

    # Market Data
    DATA_PROVIDER: str = "yfinance"
    CACHE_TTL_SECONDS: int = 300

    # Streamlit Config
    STREAMLIT_SERVER_PORT: int = 8501
    STREAMLIT_BACKEND_URL: str = "http://127.0.0.1:8000/api/v1"

    # Groww Broker Integration (Phase 11.1 - READ-ONLY)
    GROWW_API_KEY: Optional[str] = None
    GROWW_API_SECRET: Optional[str] = None

    # Telegram AI Trading Assistant Configuration
    TELEGRAM_BOT_TOKEN: Optional[str] = None
    TELEGRAM_CHAT_ID: Optional[str] = None  # Comma-separated if multiple authorized chat IDs
    TELEGRAM_ENABLED: bool = False
    TELEGRAM_NOTIFICATIONS_ENABLED: Optional[bool] = None
    TELEGRAM_WEBHOOK_URL: Optional[str] = None
    TELEGRAM_WEBHOOK_SECRET: Optional[str] = None
    RUN_TELEGRAM_WORKER: bool = False  # When True, FastAPI lifespan runs background Telegram worker

    @property
    def is_notifications_enabled(self) -> bool:
        """Check if Telegram notifications are enabled."""
        if self.TELEGRAM_NOTIFICATIONS_ENABLED is not None:
            return self.TELEGRAM_NOTIFICATIONS_ENABLED
        return self.TELEGRAM_ENABLED

    # Real-time Licensed NSE Market Data Provider (Optional)
    REALTIME_NSE_PROVIDER: Optional[str] = None  # e.g. "truedata", "kite", "upstox", "groww_live"
    REALTIME_NSE_API_KEY: Optional[str] = None
    REQUIRE_LIVE_PRICE_FOR_EXECUTION: bool = True

    @property
    def authorized_telegram_chat_ids(self) -> List[str]:
        """Return list of authorized Telegram chat IDs."""
        if not self.TELEGRAM_CHAT_ID:
            return []
        return [cid.strip() for cid in str(self.TELEGRAM_CHAT_ID).split(",") if cid.strip()]

    def is_telegram_configured(self) -> bool:
        """Check if Telegram bot credentials and chat ID are configured."""
        return bool(self.TELEGRAM_BOT_TOKEN and self.TELEGRAM_CHAT_ID)

    def masked_telegram_token(self) -> str:
        """Mask Telegram Bot Token for safe logging/display."""
        if not self.TELEGRAM_BOT_TOKEN:
            return "UNCONFIGURED"
        raw = str(self.TELEGRAM_BOT_TOKEN).strip()
        if len(raw) <= 8:
            return "***"
        return f"{raw[:4]}...{raw[-4:]}"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()

# Runtime validation to prevent unauthorized live trading
if settings.LIVE_TRADING_ENABLED:
    raise RuntimeError(
        "CRITICAL SAFETY VIOLATION: LIVE_TRADING_ENABLED is True. "
        "Explicit user confirmation and full operational readiness are strictly required before live execution."
    )
