"""NEXTRADE AI - Secure EOD Evidence Verification Architecture.

Establishes an independent, trusted verification boundary for End-Of-Day (EOD)
settlement finality. Decouples evidence validation from data providers so that
self-asserted provider metadata, fabricated dictionaries, or unauthenticated
records can never qualify an observation session.

Distinguishes four independent verification gates:
1. Document Integrity (cryptographic hash matches unaltered artifact bytes).
2. Source Authenticity (origin authority identity and credentials verified).
3. Exchange Settlement Finality (NSE exchange, trading date, finality status, timing).
4. OHLCV Data Reconciliation (deterministic cross-check of vendor candles against official settlement).
"""

from abc import ABC, abstractmethod
import datetime
import hashlib
import logging
from typing import Dict, Any, List, Optional, Set
import pandas as pd

from app.core.market_data.session import IST_TZ

logger = logging.getLogger(__name__)


class EODEvidenceArtifact:
    """Standardized container for EOD settlement evidence artifacts."""

    def __init__(
        self,
        exchange: str = "NSE",
        target_date: Optional[datetime.date] = None,
        record_id: Optional[str] = None,
        source_identity: Optional[str] = None,
        authentication_method: Optional[str] = None,
        raw_artifact_bytes: Optional[bytes] = None,
        artifact_hash_sha256: Optional[str] = None,
        published_at_utc: Optional[datetime.datetime] = None,
        status: str = "FINALIZED",
        symbols_settlement_data: Optional[Dict[str, Dict[str, Any]]] = None,
        authenticity_signature: Optional[str] = None,
    ):
        self.exchange = exchange
        self.target_date = target_date
        self.record_id = record_id
        self.source_identity = source_identity
        self.authentication_method = authentication_method
        self.raw_artifact_bytes = raw_artifact_bytes
        self.artifact_hash_sha256 = artifact_hash_sha256
        self.published_at_utc = published_at_utc
        self.status = status
        self.symbols_settlement_data = symbols_settlement_data or {}
        self.authenticity_signature = authenticity_signature

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "EODEvidenceArtifact":
        """Construct artifact from dictionary with type normalization."""
        if not isinstance(data, dict):
            return cls(status="INVALID_MALFORMED")

        raw_bytes = data.get("raw_artifact_bytes")
        if isinstance(raw_bytes, str):
            raw_bytes = raw_bytes.encode("utf-8")

        target_date = data.get("target_date")
        if isinstance(target_date, str):
            try:
                target_date = datetime.date.fromisoformat(target_date)
            except Exception:
                target_date = None

        pub_utc = data.get("published_at_utc")
        if isinstance(pub_utc, str):
            try:
                pub_utc = datetime.datetime.fromisoformat(pub_utc.replace("Z", "+00:00"))
            except Exception:
                pub_utc = None

        return cls(
            exchange=data.get("exchange", "UNKNOWN"),
            target_date=target_date,
            record_id=data.get("record_id"),
            source_identity=data.get("source_identity") or data.get("evidence_source"),
            authentication_method=data.get("authentication_method"),
            raw_artifact_bytes=raw_bytes,
            artifact_hash_sha256=data.get("artifact_hash_sha256") or data.get("sha256"),
            published_at_utc=pub_utc,
            status=data.get("status", "UNSPECIFIED"),
            symbols_settlement_data=data.get("symbols_settlement_data") or data.get("symbols_evidence") or {},
            authenticity_signature=data.get("authenticity_signature") or data.get("signature"),
        )


class EODEvidenceVerificationResult:
    """Detailed diagnostic outcome of independent EOD evidence verification."""

    def __init__(
        self,
        is_verified: bool = False,
        document_integrity_verified: bool = False,
        source_authenticity_verified: bool = False,
        settlement_finality_verified: bool = False,
        ohlcv_reconciliation_verified: bool = False,
        rejection_reasons: Optional[List[str]] = None,
        diagnostics: Optional[Dict[str, Any]] = None,
    ):
        self.is_verified = is_verified
        self.document_integrity_verified = document_integrity_verified
        self.source_authenticity_verified = source_authenticity_verified
        self.settlement_finality_verified = settlement_finality_verified
        self.ohlcv_reconciliation_verified = ohlcv_reconciliation_verified
        self.rejection_reasons = rejection_reasons or []
        self.diagnostics = diagnostics or {}

    def to_dict(self) -> Dict[str, Any]:
        return {
            "is_verified": self.is_verified,
            "document_integrity_verified": self.document_integrity_verified,
            "source_authenticity_verified": self.source_authenticity_verified,
            "settlement_finality_verified": self.settlement_finality_verified,
            "ohlcv_reconciliation_verified": self.ohlcv_reconciliation_verified,
            "rejection_reasons": self.rejection_reasons,
            "diagnostics": self.diagnostics,
        }


class EODEvidenceVerifier(ABC):
    """Abstract interface for independent EOD evidence verification."""

    @abstractmethod
    def verify_eod_evidence(
        self,
        evidence: Any,
        target_date: datetime.date,
        symbols_to_check: List[str],
        ohlcv_data: Dict[str, pd.DataFrame],
    ) -> EODEvidenceVerificationResult:
        """Perform independent verification across all four security gates."""
        pass


class ProductionEODVerifier(EODEvidenceVerifier):
    """Default production verifier.
    
    SECURITY POLICY:
    NEXTRADE AI does not hold an active direct regulatory clearing feed or
    authenticated NSE SFTP Bhavcopy clearance key in this development milestone.
    Therefore, the production verifier has NO active authenticated settlement authority.
    In accordance with strict fail-closed security policy, it rejects all provider
    evidence for official 20-session observation counting.
    """

    def verify_eod_evidence(
        self,
        evidence: Any,
        target_date: datetime.date,
        symbols_to_check: List[str],
        ohlcv_data: Dict[str, pd.DataFrame],
    ) -> EODEvidenceVerificationResult:
        rejection_message = (
            "Production EOD Verifier: No authenticated official NSE regulatory settlement authority "
            "is configured. In accordance with strict fail-closed security policy, unverified "
            "or self-asserted evidence cannot qualify an observation session for the authoritative "
            "20-day validation counter."
        )
        logger.warning(rejection_message)
        return EODEvidenceVerificationResult(
            is_verified=False,
            document_integrity_verified=False,
            source_authenticity_verified=False,
            settlement_finality_verified=False,
            ohlcv_reconciliation_verified=False,
            rejection_reasons=[rejection_message],
            diagnostics={
                "verifier_type": "ProductionEODVerifier",
                "configured_authority": None,
                "fail_closed_reason": "UNCONFIGURED_AUTHORITY",
            },
        )


class ConfiguredTestVerifier(EODEvidenceVerifier):
    """Test-only reference verifier with full cryptographic and data-linkage verification.
    
    NOTE: Isolated from production runtime and NOT selectable through environment variables.
    Used exclusively in deterministic automated tests to verify authentic multi-gate evaluation.
    """

    def __init__(
        self,
        authorized_sources: Optional[Set[str]] = None,
        authorized_keys: Optional[Dict[str, str]] = None,
        require_exact_close_match: bool = True,
    ):
        self._authorized_sources = authorized_sources or {"NSE_BHAVCOPY_REGULATORY_CLEARING", "NSE_OFFICIAL_TRADE_CLEARING"}
        self._authorized_keys = authorized_keys or {"NSE_BHAVCOPY_REGULATORY_CLEARING": "TEST_VALID_AUTH_SECRET_2026"}
        self._require_exact_close_match = require_exact_close_match

    def verify_eod_evidence(
        self,
        evidence: Any,
        target_date: datetime.date,
        symbols_to_check: List[str],
        ohlcv_data: Dict[str, pd.DataFrame],
    ) -> EODEvidenceVerificationResult:
        reasons: List[str] = []
        diagnostics: Dict[str, Any] = {}

        if not isinstance(evidence, EODEvidenceArtifact):
            if isinstance(evidence, dict) and evidence:
                artifact = EODEvidenceArtifact.from_dict(evidence)
            else:
                return EODEvidenceVerificationResult(
                    is_verified=False,
                    rejection_reasons=["Provider returned missing, None, or empty finalization evidence report."],
                )
        else:
            artifact = evidence

        # ── Gate 1: Document Integrity Verification ──
        doc_integrity = False
        if not artifact.raw_artifact_bytes:
            reasons.append("Document integrity failure: Missing original artifact bytes.")
        elif not artifact.artifact_hash_sha256:
            reasons.append("Document integrity failure: Missing artifact SHA-256 digest.")
        else:
            computed_sha = hashlib.sha256(artifact.raw_artifact_bytes).hexdigest()
            if computed_sha.lower() != artifact.artifact_hash_sha256.lower():
                reasons.append(
                    f"Document integrity failure: Artifact SHA-256 digest mismatch "
                    f"(computed {computed_sha} != claimed {artifact.artifact_hash_sha256})."
                )
            else:
                doc_integrity = True
        diagnostics["document_integrity_verified"] = doc_integrity

        # ── Gate 2: Source Authenticity Verification ──
        source_auth = False
        if not artifact.source_identity:
            reasons.append("Source authenticity failure: Missing source authority identity.")
        elif artifact.source_identity not in self._authorized_sources:
            reasons.append(
                f"Source authenticity failure: Unrecognized or untrusted evidence source ('{artifact.source_identity}')."
            )
        elif not artifact.authentication_method or artifact.authentication_method in ["NONE", "UNAUTHENTICATED"]:
            reasons.append(
                f"Source authenticity failure: Evidence from '{artifact.source_identity}' is unauthenticated ({artifact.authentication_method})."
            )
        else:
            expected_key = self._authorized_keys.get(artifact.source_identity)
            if not expected_key or artifact.authenticity_signature != expected_key:
                reasons.append(
                    f"Source authenticity failure: Invalid or unverified credentials for authority '{artifact.source_identity}'."
                )
            else:
                source_auth = True
        diagnostics["source_authenticity_verified"] = source_auth

        # ── Gate 3: Exchange Settlement Finality Verification ──
        finality = False
        finality_failures: List[str] = []

        if artifact.exchange != "NSE":
            finality_failures.append(f"Exchange mismatch: Evidence is for '{artifact.exchange}', expected 'NSE'.")

        if artifact.target_date is None:
            finality_failures.append("Settlement finality failure: Missing trading date in evidence.")
        elif artifact.target_date != target_date:
            finality_failures.append(
                f"Settlement finality failure: Finalization evidence date mismatch (evidence date {artifact.target_date} != requested {target_date})."
            )

        if not artifact.record_id or not str(artifact.record_id).strip():
            finality_failures.append("Settlement finality failure: Missing official record or circular identifier.")

        if artifact.status != "FINALIZED":
            finality_failures.append(
                f"Settlement finality failure: Evidence status is '{artifact.status}' (requires 'FINALIZED'; preliminary or revoked evidence rejected)."
            )

        now_utc = datetime.datetime.now(datetime.timezone.utc)
        max_allowed_pub_utc = now_utc + datetime.timedelta(seconds=60)
        if artifact.target_date and artifact.target_date > now_utc.date():
            max_allowed_pub_utc = datetime.datetime.combine(
                artifact.target_date, datetime.time(23, 59, 59, tzinfo=datetime.timezone.utc)
            )

        if artifact.published_at_utc is None:
            finality_failures.append("Settlement finality failure: Missing publication timestamp.")
        elif artifact.published_at_utc > max_allowed_pub_utc:
            finality_failures.append(
                f"Settlement finality failure: Future publication timestamp detected ({artifact.published_at_utc.isoformat()} > {max_allowed_pub_utc.isoformat()})."
            )
        else:
            # Check timing: closing auction settles after 15:40 IST
            pub_ist = artifact.published_at_utc.astimezone(IST_TZ)
            if artifact.target_date == pub_ist.date() and pub_ist.time() < datetime.time(15, 40):
                finality_failures.append(
                    f"Settlement finality failure: Publication timestamp {pub_ist.strftime('%H:%M:%S IST')} is prior to 15:40 IST auction settlement."
                )

        if finality_failures:
            reasons.extend(finality_failures)
        else:
            finality = True
        diagnostics["settlement_finality_verified"] = finality

        # ── Gate 4: OHLCV Data Reconciliation ──
        reconciled = False
        reconcile_failures: List[str] = []

        if not artifact.symbols_settlement_data or not isinstance(artifact.symbols_settlement_data, dict):
            reconcile_failures.append("OHLCV reconciliation failure: Missing per-symbol settlement data dictionary.")
        else:
            for sym in symbols_to_check:
                if sym not in artifact.symbols_settlement_data:
                    reconcile_failures.append(f"{sym}: Lacks verified finalization evidence in provider evidence report.")
                    continue

                sym_record = artifact.symbols_settlement_data[sym]
                if not isinstance(sym_record, dict) or sym_record is False:
                    # Malformed or shallow boolean
                    reconcile_failures.append(f"{sym}: Lacks verified finalization evidence in provider evidence report.")
                    continue

                # Verify equity cash series
                series = sym_record.get("series", "EQ")
                if series not in ["EQ", "BE", "SM"]:
                    reconcile_failures.append(f"{sym}: Non-equity series '{series}' detected (must be delivery equity cash).")

                # Verify OHLCV cross-linkage
                if sym not in ohlcv_data or ohlcv_data[sym] is None or ohlcv_data[sym].empty:
                    reconcile_failures.append(f"{sym}: No audited OHLCV series available for reconciliation.")
                    continue

                df = ohlcv_data[sym]
                vendor_close = float(df.iloc[-1]["Close"])
                official_close = sym_record.get("official_close_price")

                if official_close is None or float(official_close) <= 0:
                    reconcile_failures.append(f"{sym}: Missing or non-positive official closing settlement price in evidence.")
                else:
                    official_close = float(official_close)
                    # Check corporate action adjustment or LTP difference
                    is_adjusted = sym_record.get("is_adjusted", False)
                    ca_factor = float(sym_record.get("corporate_action_factor", 1.0))
                    ltp = sym_record.get("last_traded_price")

                    # If exact match is required
                    if self._require_exact_close_match:
                        # If vendor price equals official close or reconciled via declared factor
                        expected_close = round(official_close / ca_factor, 2) if is_adjusted and ca_factor > 0 else official_close
                        if abs(vendor_close - expected_close) > 0.05:
                            # Mismatch between vendor OHLCV Close and official settlement Close
                            reconcile_failures.append(
                                f"{sym}: OHLCV reconciliation failure: Evaluated vendor Close (₹{vendor_close:.2f}) "
                                f"does not reconcile with verified settlement Close (₹{official_close:.2f}, expected ₹{expected_close:.2f})."
                            )

        if reconcile_failures:
            reasons.extend(reconcile_failures)
        else:
            reconciled = True
        diagnostics["ohlcv_reconciliation_verified"] = reconciled

        is_verified = doc_integrity and source_auth and finality and reconciled
        return EODEvidenceVerificationResult(
            is_verified=is_verified,
            document_integrity_verified=doc_integrity,
            source_authenticity_verified=source_auth,
            settlement_finality_verified=finality,
            ohlcv_reconciliation_verified=reconciled,
            rejection_reasons=reasons,
            diagnostics=diagnostics,
        )
