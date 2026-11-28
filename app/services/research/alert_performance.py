"""NEXTRADE AI - Alert Outcome & Performance Tracker.

Tracks the subsequent market performance of historical AI recommendations:
- Analyzes whether entry range was touched, Target 1, Target 2, or Stop-Loss was reached.
- Computes Maximum Favorable Excursion (MFE) and Maximum Adverse Excursion (MAE).
- Strictly distinguishes hypothetical research outcomes from verified Groww portfolio trades.
- Never misrepresents theoretical signal results as actual account P&L.
"""

import logging
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, List, Optional
import pandas as pd
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models.recommendation import RecommendationRecord
from app.core.market_data import get_market_data_provider

logger = logging.getLogger(__name__)


class AlertPerformanceTracker:
    """Evaluates outcome of past recommendations against verified subsequent market data."""

    def __init__(self, db_session_factory=SessionLocal):
        self.session_factory = db_session_factory

    def evaluate_recent_recommendations(self, limit: int = 15) -> Dict[str, Any]:
        """Audit and evaluate outcome for recent recommendations."""
        db: Session = self.session_factory()
        try:
            records = (
                db.query(RecommendationRecord)
                .order_by(RecommendationRecord.created_at.desc())
                .limit(limit)
                .all()
            )
            if not records:
                return {
                    "total_evaluated": 0,
                    "target_1_hit": 0,
                    "target_2_hit": 0,
                    "stop_loss_hit": 0,
                    "active_or_expired": 0,
                    "hypothetical_win_rate_pct": 0.0,
                    "details": [],
                    "disclaimer": "Hypothetical signal performance only. Not actual account profit.",
                }

            provider = get_market_data_provider()
            evaluated_list = []
            t1_count = 0
            t2_count = 0
            sl_count = 0
            other_count = 0

            for rec in records:
                sym = rec.symbol
                if not sym.endswith(".NS") and not sym.startswith("^"):
                    clean_sym = f"{sym}.NS"
                else:
                    clean_sym = sym

                outcome = "ACTIVE"
                mfe_pct = 0.0
                mae_pct = 0.0
                high_reached = rec.entry_price
                low_reached = rec.entry_price

                try:
                    df = provider.get_historical_data(clean_sym, period="1mo", interval="1d")
                    if not df.empty and "High" in df.columns:
                        # Filter to candles at or after recommendation creation
                        rec_date = rec.created_at.date() if hasattr(rec.created_at, "date") else datetime.now(timezone.utc).date()
                        subsequent_df = df[df.index.date >= rec_date]

                        if not subsequent_df.empty:
                            high_reached = float(subsequent_df["High"].max())
                            low_reached = float(subsequent_df["Low"].min())

                            mfe_pct = round(((high_reached - rec.entry_price) / rec.entry_price) * 100, 2)
                            mae_pct = round(((low_reached - rec.entry_price) / rec.entry_price) * 100, 2)

                            if rec.decision == "BUY":
                                if low_reached <= rec.stop_loss:
                                    outcome = "STOP_LOSS_REACHED"
                                    sl_count += 1
                                elif high_reached >= rec.target_2:
                                    outcome = "TARGET_2_REACHED"
                                    t2_count += 1
                                    t1_count += 1
                                elif high_reached >= rec.target_1:
                                    outcome = "TARGET_1_REACHED"
                                    t1_count += 1
                                else:
                                    outcome = "ACTIVE"
                                    other_count += 1
                            else:
                                other_count += 1
                except Exception as e:
                    logger.debug("Failed fetching subsequent history for %s: %s", sym, e)
                    other_count += 1

                evaluated_list.append({
                    "recommendation_id": rec.recommendation_id,
                    "symbol": rec.symbol,
                    "decision": rec.decision,
                    "entry_price": rec.entry_price,
                    "stop_loss": rec.stop_loss,
                    "target_1": rec.target_1,
                    "outcome": outcome,
                    "mfe_percent": mfe_pct,
                    "mae_percent": mae_pct,
                    "created_at": rec.created_at.isoformat() if rec.created_at else None,
                })

            resolved = t1_count + sl_count
            win_rate = round((t1_count / resolved) * 100, 1) if resolved > 0 else 0.0

            return {
                "total_evaluated": len(records),
                "target_1_hit": t1_count,
                "target_2_hit": t2_count,
                "stop_loss_hit": sl_count,
                "active_or_expired": other_count,
                "hypothetical_win_rate_pct": win_rate,
                "details": evaluated_list,
                "disclaimer": "HYPOTHETICAL RESEARCH OUTCOMES: Based on market data movements against issued signal levels. Not actual broker fills or account profits.",
            }
        except Exception as e:
            logger.error("Error evaluating alert performance: %s", e)
            return {"error": str(e), "total_evaluated": 0}
        finally:
            db.close()


alert_performance_tracker = AlertPerformanceTracker()
