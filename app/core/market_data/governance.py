"""NEXTRADE AI - Centralized Data Governance & Source Transparency Framework (Phase 32).

Standardizes market-data classification across the entire pipeline:
- VERIFIED LIVE
- DELAYED
- END OF DAY
- HISTORICAL
- UNVERIFIED
- INVALID
"""

from datetime import datetime, timezone
from typing import Any, Dict, Optional
import math

DATA_CLASSIFICATIONS = (
    "VERIFIED LIVE",
    "DELAYED",
    "END OF DAY",
    "HISTORICAL",
    "UNVERIFIED",
    "INVALID",
)

FRESHNESS_CLASSES = ("FRESH", "DELAYED", "STALE", "HISTORICAL", "INVALID", "UNKNOWN")

VERIFIED_LIVE_PROVIDERS = frozenset({"GROWW_LIVE", "NSE_LIVE", "LIVE_FEED", "TRUEDATA", "KITE_LIVE", "UPSTOX_LIVE"})
SYNTHETIC_PROVIDERS = frozenset({"MockMarketDataProvider", "SYNTHETIC_FALLBACK", "SIMULATED_MOCK_FEED", "MOCK"})


class DataGovernanceClassifier:
    """Centralized provenance and data-quality classifier."""

    @staticmethod
    def classify_observation(
        provider: str,
        instrument: str,
        price: Optional[float],
        timestamp: Optional[str] = None,
        timezone_name: str = "Asia/Kolkata",
        exchange: str = "NSE",
        is_live: bool = False,
        is_eod: bool = False,
        is_stale: bool = False,
        is_synthetic: bool = False,
    ) -> Dict[str, Any]:
        """Classify a market-data observation into canonical governance categories."""
        prov_str = str(provider or "UNAVAILABLE").strip()
        price_valid = (
            price is not None
            and isinstance(price, (int, float))
            and not math.isnan(price)
            and not math.isinf(price)
            and price > 0
        )

        if not price_valid:
            classification = "INVALID"
            validation_status = "FAILED_INVALID_OR_MISSING_PRICE"
            missing_status = "PRICE_MISSING_OR_NON_POSITIVE"
        elif is_synthetic or prov_str in SYNTHETIC_PROVIDERS:
            classification = "UNVERIFIED"
            validation_status = "REJECTED_SYNTHETIC_FALLBACK"
            missing_status = "EXTERNAL_FEED_UNAVAILABLE"
        elif is_stale:
            classification = "HISTORICAL"
            validation_status = "REJECTED_STALE_DATA"
            missing_status = "FRESH_QUOTE_MISSING"
        elif is_live and prov_str in VERIFIED_LIVE_PROVIDERS:
            classification = "VERIFIED LIVE"
            validation_status = "PASSED"
            missing_status = "NONE"
        elif is_eod:
            classification = "END OF DAY"
            validation_status = "PASSED_RESEARCH_ONLY"
            missing_status = "LIVE_INTRADAY_FEED_UNAVAILABLE"
        else:
            classification = "DELAYED"
            validation_status = "PASSED_RESEARCH_ONLY"
            missing_status = "LIVE_INTRADAY_FEED_UNAVAILABLE"

        return {
            "provider": prov_str,
            "instrument": str(instrument).strip().upper(),
            "exchange": exchange,
            "price": round(float(price), 2) if price_valid else None,
            "timestamp": timestamp,
            "timezone": timezone_name,
            "classification": classification,
            "validation_status": validation_status,
            "missing_data_status": missing_status,
        }


class DataSourceRegistry:
    """Centralized registry tracking financial data providers and health (Phase 57)."""

    _sources: Dict[str, Dict[str, Any]] = {
        "YAHOO_FINANCE_DELAYED": {
            "provider_name": "YAHOO_FINANCE_DELAYED",
            "data_type": "EQUITY_OHLCV_AND_FUNDAMENTALS",
            "exchange": "NSE",
            "update_frequency": "~15min delayed / EOD",
            "licensing_status": "UNLICENSED_PUBLIC_RESEARCH_ONLY",
            "classification": "DELAYED",
            "is_available": True,
            "last_success_utc": None,
            "last_failure_utc": None,
            "last_error": None,
            "quality_score": 70.0,
        },
        "GROWW_READONLY_API": {
            "provider_name": "GROWW_READONLY_API",
            "data_type": "PORTFOLIO_MARGIN_AND_HOLDINGS",
            "exchange": "NSE",
            "update_frequency": "ON_DEMAND",
            "licensing_status": "BROKER_ACCOUNT_API",
            "classification": "VERIFIED LIVE",
            "is_available": True,
            "last_success_utc": None,
            "last_failure_utc": None,
            "last_error": None,
            "quality_score": 95.0,
        },
    }

    @classmethod
    def record_success(cls, provider_name: str, data_timestamp: Optional[str] = None) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        entry = cls._sources.setdefault(provider_name, {"provider_name": provider_name, "classification": "DELAYED", "quality_score": 70.0})
        entry["is_available"] = True
        entry["last_success_utc"] = now_iso
        entry["retrieval_timestamp_utc"] = now_iso
        if data_timestamp:
            entry["data_timestamp"] = data_timestamp

    @classmethod
    def record_failure(cls, provider_name: str, error: str) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        entry = cls._sources.setdefault(provider_name, {"provider_name": provider_name, "classification": "UNVERIFIED", "quality_score": 0.0})
        entry["is_available"] = False
        entry["last_failure_utc"] = now_iso
        entry["last_error"] = str(error)[:200]

    @classmethod
    def get_all_sources(cls) -> Dict[str, Dict[str, Any]]:
        return {k: dict(v) for k, v in cls._sources.items()}


class DataFreshnessEngine:
    """Centralized quote & OHLCV freshness validation (Phase 58)."""

    @staticmethod
    def validate_freshness(
        timestamp_utc: Optional[datetime],
        price: Optional[float],
        is_live: bool = False,
        is_synthetic: bool = False,
        max_delayed_minutes: int = 1440,
        max_stale_days: int = 5,
        now_utc: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """Classify observation into FRESH, DELAYED, STALE, HISTORICAL, INVALID, or UNKNOWN."""
        ref_now = now_utc or datetime.now(timezone.utc)
        if (
            price is None
            or not isinstance(price, (int, float))
            or math.isnan(price)
            or math.isinf(price)
            or price <= 0
            or is_synthetic
        ):
            return {"freshness": "INVALID", "is_actionable_live": False, "reason": "Invalid, non-positive, or synthetic price."}

        if timestamp_utc is None:
            return {"freshness": "UNKNOWN", "is_actionable_live": False, "reason": "Missing quote timestamp."}

        ts = timestamp_utc.replace(tzinfo=timezone.utc) if timestamp_utc.tzinfo is None else timestamp_utc.astimezone(timezone.utc)
        if ts > ref_now + __import__("datetime").timedelta(minutes=5):
            return {"freshness": "INVALID", "is_actionable_live": False, "reason": "Future-dated timestamp rejected."}

        age_secs = (ref_now - ts).total_seconds()
        age_days = age_secs / 86400.0

        if age_days > max_stale_days:
            return {"freshness": "HISTORICAL", "is_actionable_live": False, "age_days": round(age_days, 2), "reason": "Observation exceeds max_stale_days."}
        if not is_live:
            freshness = "DELAYED" if (age_secs / 60.0) <= max_delayed_minutes else "STALE"
            return {"freshness": freshness, "is_actionable_live": False, "age_days": round(age_days, 2), "reason": "Non-live research feed."}
        if age_secs <= 120:
            return {"freshness": "FRESH", "is_actionable_live": True, "age_days": round(age_days, 4), "reason": "Fresh live quote."}
        return {"freshness": "STALE", "is_actionable_live": False, "age_days": round(age_days, 2), "reason": "Live quote exceeded 120s freshness threshold."}
