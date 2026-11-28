"""NEXTRADE AI - Research Signal Lifecycle Manager & Quality Governance Scorer (Phases 61 & 65).

- Phase 61: Tracks research observation states (CREATED, UNDER_REVIEW, CONFIRMED, INVALIDATED, EXPIRED, SUPERSEDED, INSUFFICIENT_DATA).
- Phase 65: Unified Research Quality Scoring & hard-block gating for incomplete/stale/delayed data.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

LIFECYCLE_STATES = (
    "CREATED",
    "UNDER_REVIEW",
    "CONFIRMED",
    "INVALIDATED",
    "EXPIRED",
    "SUPERSEDED",
    "INSUFFICIENT_DATA",
)


class ResearchLifecycleManager:
    """Tracks state transitions for research observations (not trade orders)."""

    def __init__(self):
        self._records: Dict[str, Dict[str, Any]] = {}

    def create_observation(self, obs_id: str, symbol: str, source_timestamp: Optional[str]) -> Dict[str, Any]:
        now_iso = datetime.now(timezone.utc).isoformat()
        rec = {
            "obs_id": obs_id,
            "symbol": symbol.strip().upper(),
            "state": "CREATED",
            "created_at_utc": now_iso,
            "source_timestamp": source_timestamp,
            "transitions": [{"to_state": "CREATED", "at_utc": now_iso, "reason": "Initial research observation"}],
        }
        self._records[obs_id] = rec
        return rec

    def transition(self, obs_id: str, new_state: str, reason: str) -> Dict[str, Any]:
        if new_state not in LIFECYCLE_STATES:
            raise ValueError(f"Invalid lifecycle state: {new_state}")
        rec = self._records.get(obs_id)
        if not rec:
            raise KeyError(f"Observation {obs_id} not found")
        now_iso = datetime.now(timezone.utc).isoformat()
        rec["state"] = new_state
        rec["transitions"].append({"to_state": new_state, "at_utc": now_iso, "reason": reason})
        return rec


class ResearchQualityScorer:
    """Unified Research Quality Scoring & BUY Hard-Block Governance (Phase 65)."""

    @staticmethod
    def score(research_data: Dict[str, Any], market_intel: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if not research_data or research_data.get("status") in ("INSUFFICIENT_DATA", "DATA_UNAVAILABLE"):
            return {
                "quality_score": 0.0,
                "quality_classification": "INSUFFICIENT_DATA",
                "actionable_buy_allowed": False,
                "supporting_evidence": [],
                "missing_evidence": ["Verified OHLCV price history"],
                "warnings": ["Research data unavailable or stale."],
                "rejection_reasons": ["Missing or invalid market data."],
            }

        tech = research_data.get("technical_analysis") or {}
        fund = research_data.get("fundamental_analysis") or {}
        is_live = bool(research_data.get("is_live_price", False))
        is_stale = bool(research_data.get("is_stale", False))
        cmp_val = research_data.get("current_price") or research_data.get("market_price")

        supporting: List[str] = []
        missing: List[str] = []
        warnings: List[str] = []
        rejections: List[str] = []

        score = 0.0
        if cmp_val and cmp_val > 0 and not is_stale:
            score += 25.0
            supporting.append("Valid non-zero price present.")
        else:
            rejections.append("Price missing, zero, or stale.")

        if is_live:
            score += 20.0
            supporting.append("Verified live quote source.")
        else:
            warnings.append("Delayed/EOD feed; not eligible for live execution.")
            rejections.append("Actionable BUY hard-blocked on delayed data.")

        if tech.get("rsi_14") is not None and tech.get("ema_50") is not None:
            score += 25.0
            supporting.append("Core technical indicators available.")
        else:
            missing.append("Core technical indicators")

        if fund.get("classification", "Insufficient Data") != "Insufficient Data":
            score += 15.0
            supporting.append(f"Fundamentals classified as {fund.get('classification')}.")
        else:
            missing.append("Fundamental coverage")

        if (market_intel or {}).get("regime") not in (None, "UNCERTAIN"):
            score += 15.0
            supporting.append(f"Market regime context: {(market_intel or {}).get('regime')}.")
        else:
            missing.append("Market regime context")

        q_class = "HIGH" if score >= 80 else ("MODERATE" if score >= 55 else ("LOW" if score > 0 else "INSUFFICIENT_DATA"))
        return {
            "quality_score": round(score, 1),
            "quality_classification": q_class,
            "actionable_buy_allowed": len(rejections) == 0,
            "supporting_evidence": supporting,
            "missing_evidence": missing,
            "warnings": warnings,
            "rejection_reasons": rejections,
            "disclaimer": "High research quality does NOT guarantee profitability.",
        }
