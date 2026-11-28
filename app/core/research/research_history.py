"""NEXTRADE AI - Research History & Performance Attribution Tracker (Phase 43).

Tracks chronological research observations (strictly separate from broker order history):
- Records symbol, timestamp, research classification, provider, data class, and reference price
- Updates subsequent observed price outcomes without look-ahead bias
- Reports classification attribution and sample/missing-data limitations
"""

from datetime import datetime, timezone
import json
from typing import Any, Dict, List, Optional

from app.services.telegram.deduplicator import NotificationDeduplicator

RESEARCH_HISTORY_KEY = "research_observation_history"
MAX_HISTORY_RECORDS = 200


class ResearchHistoryTracker:
    """Chronological research observation ledger backed by TelegramBotState."""

    def __init__(self, deduplicator: Optional[NotificationDeduplicator] = None):
        self.dedup = deduplicator or NotificationDeduplicator()

    def _load(self) -> List[Dict[str, Any]]:
        raw = self.dedup.get_state(RESEARCH_HISTORY_KEY)
        if not raw:
            return []
        try:
            data = json.loads(raw)
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def _save(self, records: List[Dict[str, Any]]) -> bool:
        return self.dedup.set_state(RESEARCH_HISTORY_KEY, json.dumps(records[-MAX_HISTORY_RECORDS:]))

    def record_observation(
        self,
        symbol: str,
        classification: str,
        data_provider: str,
        data_classification: str,
        reference_price: Optional[float],
        indicators: Optional[Dict[str, Any]] = None,
        observed_at_utc: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Append a chronological research observation, preventing same-day exact duplicates."""
        records = self._load()
        ts = observed_at_utc or datetime.now(timezone.utc).isoformat()
        day_str = ts[:10]
        clean_sym = symbol.strip().upper()

        # Duplicate prevention: same symbol + classification + day
        for existing in records:
            if (
                existing.get("symbol") == clean_sym
                and existing.get("classification") == classification
                and str(existing.get("observed_at_utc", ""))[:10] == day_str
            ):
                return existing

        entry = {
            "record_type": "RESEARCH_OBSERVATION_ONLY",
            "is_historical_record": True,
            "symbol": clean_sym,
            "observed_at_utc": ts,
            "classification": classification,
            "data_provider": data_provider,
            "data_classification": data_classification,
            "reference_price": float(reference_price) if (reference_price is not None and reference_price > 0) else None,
            "indicators": indicators or {},
            "subsequent_price": None,
            "observed_change_pct": None,
        }
        records.append(entry)
        self._save(records)
        return entry

    def prune_old_observations(self, keep_last_n: int = MAX_HISTORY_RECORDS) -> int:
        """Safe retention cleanup retaining the most recent keep_last_n records."""
        records = self._load()
        if len(records) <= keep_last_n:
            return 0
        removed = len(records) - keep_last_n
        self._save(records[-keep_last_n:])
        return removed

    def get_history(self, symbol: Optional[str] = None) -> List[Dict[str, Any]]:
        """Return chronological research observations."""
        records = self._load()
        if symbol:
            clean = symbol.strip().upper()
            return [r for r in records if r.get("symbol") == clean]
        return records

    def update_subsequent_price(self, symbol: str, subsequent_price: float) -> int:
        """Update open observations with a subsequent verified price (no look-ahead)."""
        if subsequent_price is None or subsequent_price <= 0:
            return 0
        clean = symbol.strip().upper()
        records = self._load()
        updated = 0
        for rec in records:
            if rec.get("symbol") == clean and rec.get("subsequent_price") is None:
                ref = rec.get("reference_price")
                if ref and ref > 0:
                    rec["subsequent_price"] = round(float(subsequent_price), 2)
                    rec["observed_change_pct"] = round(((float(subsequent_price) - ref) / ref) * 100.0, 2)
                    updated += 1
        if updated:
            self._save(records)
        return updated

    def evaluate_attribution(self) -> Dict[str, Any]:
        """Summarize observed classification attribution with explicit limitation disclosures."""
        records = self._load()
        evaluated = [r for r in records if r.get("observed_change_pct") is not None]
        missing_outcomes = len(records) - len(evaluated)

        by_class: Dict[str, List[float]] = {}
        for r in evaluated:
            by_class.setdefault(r.get("classification", "UNKNOWN"), []).append(float(r["observed_change_pct"]))

        summary = {
            cls_name: {
                "count": len(vals),
                "mean_change_pct": round(sum(vals) / len(vals), 2),
                "positive_rate_pct": round((sum(1 for v in vals if v > 0) / len(vals)) * 100.0, 1),
            }
            for cls_name, vals in by_class.items()
        }

        return {
            "total_observations": len(records),
            "evaluated_observations": len(evaluated),
            "missing_outcome_observations": missing_outcomes,
            "by_classification": summary,
            "by_provider": self._group_attribution(evaluated, "data_provider"),
            "small_sample_warning": len(evaluated) < 30,
            "limitation_notice": "Research observation attribution only; excludes transaction costs, slippage, and live execution.",
        }

    @staticmethod
    def _group_attribution(evaluated: List[Dict[str, Any]], field: str) -> Dict[str, Dict[str, Any]]:
        grouped: Dict[str, List[float]] = {}
        for r in evaluated:
            grouped.setdefault(str(r.get(field, "UNKNOWN")), []).append(float(r["observed_change_pct"]))
        return {
            k: {
                "count": len(vals),
                "mean_change_pct": round(sum(vals) / len(vals), 2),
                "positive_rate_pct": round((sum(1 for v in vals if v > 0) / len(vals)) * 100.0, 1),
            }
            for k, vals in grouped.items()
        }
