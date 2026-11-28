"""NEXTRADE AI - Recommendation Audit Persistence Store.

Records and queries recommendation history with immutable timestamps.
"""

from typing import Dict, Any, List, Optional
import uuid
import json
import logging
from datetime import datetime, timezone
from app.database import SessionLocal, engine, Base
from app.models.recommendation import RecommendationRecord

logger = logging.getLogger(__name__)

# Ensure recommendation table is created and migrated for nullable price columns
try:
    RecommendationRecord.__table__.create(bind=engine, checkfirst=True)
    with engine.connect() as _conn:
        if "sqlite" in str(engine.url):
            _info = _conn.exec_driver_sql("PRAGMA table_info(recommendation_audit_records)").fetchall()
            if _info:
                _cols = {row[1]: row[3] for row in _info}
                if _cols.get("market_price") == 1:
                    _conn.exec_driver_sql("ALTER TABLE recommendation_audit_records RENAME TO _rec_audit_old")
                    RecommendationRecord.__table__.create(bind=engine, checkfirst=True)
                    _conn.exec_driver_sql("""
                        INSERT INTO recommendation_audit_records (
                            id, recommendation_id, symbol, company_name, decision, composite_score,
                            market_regime, market_price, entry_price, stop_loss, target_1, target_2,
                            risk_reward_ratio, decision_reason, technical_reasoning, fundamental_reasoning,
                            invalidating_conditions, recommendation_expiry_date, price_source, created_at
                        )
                        SELECT id, recommendation_id, symbol, company_name, decision, composite_score,
                               market_regime, market_price, entry_price, stop_loss, target_1, target_2,
                               risk_reward_ratio, decision_reason, technical_reasoning, fundamental_reasoning,
                               invalidating_conditions, recommendation_expiry_date, price_source, created_at
                        FROM _rec_audit_old
                    """)
                    _conn.exec_driver_sql("DROP TABLE _rec_audit_old")
                    _conn.commit()
except Exception as _e:
    logger.debug("Table check/migration: %s", _e)


class RecommendationStore:
    """Thread-safe persistence layer for recommendation records."""

    @staticmethod
    def record_recommendation(decision: Dict[str, Any]) -> str:
        """Persist a newly evaluated recommendation into the audit database."""
        db = SessionLocal()
        rec_id = f"REC_{decision['symbol'].replace('.NS', '')}_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
        try:
            mp = decision.get("market_price")
            if mp is None:
                mp = decision.get("current_price")
            mp_val = float(mp) if (mp is not None and float(mp) > 0) else None

            dec = decision.get("decision", "WAIT")
            reason = decision.get("decision_reason", "")

            # Critical safety check: A BUY signal with missing/zero price must never be persisted as BUY
            if dec == "BUY" and (mp_val is None or mp_val <= 0):
                dec = "WAIT"
                reason = "FORCED WAIT: Rejection of BUY record due to missing or unverified market price."

            ep = decision.get("suggested_entry_price") or decision.get("entry_price") or mp_val
            ep_val = float(ep) if (ep is not None and float(ep) > 0) else None
            sl = decision.get("stop_loss")
            sl_val = float(sl) if (sl is not None and float(sl) > 0) else None
            t1 = decision.get("target_1")
            t1_val = float(t1) if (t1 is not None and float(t1) > 0) else None
            t2 = decision.get("target_2")
            t2_val = float(t2) if (t2 is not None and float(t2) > 0) else None
            rr = decision.get("risk_reward_ratio")
            rr_val = float(rr) if (rr is not None and float(rr) > 0) else None

            record = RecommendationRecord(
                recommendation_id=rec_id,
                symbol=decision["symbol"],
                company_name=decision.get("company_name", decision["symbol"]),
                decision=dec,
                composite_score=float(decision.get("composite_score", 0.0)),
                market_regime=decision.get("market_regime", "UNCERTAIN"),
                market_price=mp_val,
                entry_price=ep_val,
                stop_loss=sl_val,
                target_1=t1_val,
                target_2=t2_val,
                risk_reward_ratio=rr_val,
                decision_reason=reason,
                technical_reasoning=decision.get("technical_reasoning", ""),
                fundamental_reasoning=decision.get("fundamental_reasoning", ""),
                invalidating_conditions=json.dumps(decision.get("invalidating_conditions", [])),
                recommendation_expiry_date=decision.get("recommendation_expiry_date", ""),
                price_source=decision.get("price_source", "YFINANCE"),
            )
            db.add(record)
            db.commit()
            return rec_id
        except Exception as e:
            db.rollback()
            logger.error("Failed to persist recommendation record: %s", e)
            return rec_id
        finally:
            db.close()

    @staticmethod
    def get_history(limit: int = 50, symbol: Optional[str] = None) -> List[Dict[str, Any]]:
        """Retrieve recent recommendations in reverse chronological order."""
        db = SessionLocal()
        try:
            query = db.query(RecommendationRecord)
            if symbol:
                query = query.filter(RecommendationRecord.symbol == symbol.strip().upper())
            records = query.order_by(RecommendationRecord.created_at.desc()).limit(limit).all()

            results = []
            for r in records:
                results.append({
                    "recommendation_id": r.recommendation_id,
                    "symbol": r.symbol,
                    "company_name": r.company_name,
                    "decision": r.decision,
                    "composite_score": r.composite_score,
                    "market_regime": r.market_regime,
                    "market_price": r.market_price,
                    "entry_price": r.entry_price,
                    "stop_loss": r.stop_loss,
                    "target_1": r.target_1,
                    "target_2": r.target_2,
                    "risk_reward_ratio": r.risk_reward_ratio,
                    "decision_reason": r.decision_reason,
                    "price_source": r.price_source,
                    "recommendation_expiry_date": r.recommendation_expiry_date,
                    "created_at_utc": r.created_at.isoformat() if r.created_at else None,
                })
            return results
        finally:
            db.close()

    get_latest_recommendations = get_history


recommendation_store = RecommendationStore()
