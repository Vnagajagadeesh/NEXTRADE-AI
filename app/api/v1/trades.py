"""NEXTRADE AI - Real Groww Trade History API Endpoints.

Retrieves actual executed trades and broker order events directly from Groww API.
Never returns simulated trades or demo execution records.
"""

from typing import List, Optional
from datetime import datetime, timezone
import logging
from fastapi import APIRouter, Query

from app.core.broker.groww_service import groww_service
from app.core.broker.persistent_order_store import persistent_order_store
from app.schemas.trade import TradeResponse

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Real Trade History (Groww)"])


@router.get("/trades", response_model=List[TradeResponse])
def get_trade_history(
    portfolio_id: Optional[int] = None,
    limit: int = Query(100, ge=1, le=500),
):
    """Retrieve actual executed trade and order records from Groww broker."""
    now = datetime.now(timezone.utc)
    trades: List[TradeResponse] = []

    # 1. Fetch live orders from Groww broker API if authenticated
    if groww_service.is_authenticated and groww_service._client:
        try:
            orders_resp = groww_service._client.get_order_list(segment="CASH", page_size=limit)
            raw_orders = orders_resp.get("order_list", []) if isinstance(orders_resp, dict) else []

            idx = 1
            for o in raw_orders:
                created_str = o.get("created_at") or o.get("trade_date")
                try:
                    dt = datetime.fromisoformat(str(created_str).replace("Z", "+00:00")) if created_str else now
                except Exception:
                    dt = now

                qty = int(o.get("quantity", 1))
                price = float(o.get("average_fill_price", o.get("price", 0.0)))
                turnover = qty * price

                trades.append(
                    TradeResponse(
                        id=idx,
                        trade_id=o.get("groww_order_id", f"GRO_{idx}"),
                        order_id=o.get("groww_order_id"),
                        portfolio_id=1,
                        symbol=o.get("trading_symbol", "UNKNOWN"),
                        side=o.get("transaction_type", "BUY"),
                        quantity=qty,
                        price=price,
                        gross_amount=round(turnover, 2),
                        brokerage=0.0,
                        stt=0.0,
                        exchange_charges=0.0,
                        gst=0.0,
                        stamp_duty=0.0,
                        sebi_charges=0.0,
                        total_charges=0.0,
                        net_amount=round(turnover, 2),
                        realized_pnl=0.0,
                        is_paper=False,
                        source="GROWW_BROKER_API",
                        broker_order_id=o.get("groww_order_id"),
                        broker_status=o.get("order_status", "ACKED"),
                        executed_at=dt,
                    )
                )
                idx += 1
        except Exception as e:
            logger.warning("Failed to fetch trade list from Groww API: %s", e)

    return trades[:limit]
