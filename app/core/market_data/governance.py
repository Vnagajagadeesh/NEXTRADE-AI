"""NEXTRADE AI - Centralized Data Governance & Source Transparency Framework (Phase 32).

Standardizes market-data classification across the entire pipeline:
- VERIFIED LIVE
- DELAYED
- END OF DAY
- HISTORICAL
- UNVERIFIED
- INVALID
"""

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
