"""NEXTRADE AI - Real Orders API Endpoints.

Queries live orders from Groww API and durable registered order intents.
Simulated paper order execution is completely disabled.
"""

from typing import List, Optional
from datetime import datetime, timezone
import logging
from fastapi import APIRouter, HTTPException, Query

from app.core.broker.groww_service import groww_service
from app.core.broker.persistent_order_store import persistent_order_store
from app.schemas.order import OrderCreate, OrderResponse

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Real Orders (Groww)"])


@router.post("/orders", response_model=OrderResponse)
def submit_paper_order(order_in: OrderCreate):
    """Simulated paper trading order submission is strictly removed.

    Real orders must be previewed via `/broker/groww/order/preview`,
    validated via `/broker/groww/order/pre-submission-check`, and
    confirmed via `/broker/groww/order/execute`.
    """
    raise HTTPException(
        status_code=400,
        detail=(
            "Simulated paper trading orders are removed. "
            "Use the official Groww Order workflow (/broker/groww/order/execute) "
            "with explicit user confirmation."
        ),
    )


@router.get("/orders", response_model=List[OrderResponse])
def get_orders(
    portfolio_id: Optional[int] = None,
    limit: int = Query(50, ge=1, le=500),
):
    """Retrieve actual broker orders from Groww and registered client intents."""
    now = datetime.now(timezone.utc)
    orders: List[OrderResponse] = []

    # 1. Fetch live orders from Groww API
    if groww_service.is_authenticated and groww_service._client:
        try:
            res = groww_service._client.get_order_list(segment="CASH", page_size=limit)
            raw_orders = res.get("order_list", []) if isinstance(res, dict) else []
            idx = 1
            for o in raw_orders:
                created_str = o.get("created_at") or o.get("trade_date")
                try:
                    dt = datetime.fromisoformat(str(created_str).replace("Z", "+00:00")) if created_str else now
                except Exception:
                    dt = now

                orders.append(
                    OrderResponse(
                        id=idx,
                        order_id=o.get("groww_order_id", f"GRO_{idx}"),
                        portfolio_id=1,
                        symbol=o.get("trading_symbol", "UNKNOWN"),
                        side=o.get("transaction_type", "BUY"),
                        order_type=o.get("order_type", "LIMIT"),
                        quantity=int(o.get("quantity", 1)),
                        price=float(o.get("price", 0.0)),
                        execution_price=float(o.get("average_fill_price", 0.0)),
                        status=o.get("order_status", "ACKED"),
                        rejection_reason=o.get("rejection_reason"),
                        is_paper=False,
                        source="GROWW_BROKER_API",
                        client_order_id=o.get("order_reference_id"),
                        created_at=dt,
                        updated_at=dt,
                    )
                )
                idx += 1
        except Exception as e:
            logger.warning("Failed to query Groww order list: %s", e)

    return orders[:limit]


@router.get("/orders/{order_id}", response_model=OrderResponse)
def get_order_by_id(order_id: str):
    """Fetch order details from Groww broker or persistent intent store."""
    intent = persistent_order_store.get_order_intent(order_id)
    now = datetime.now(timezone.utc)

    if intent:
        try:
            dt = datetime.fromisoformat(intent["created_at_utc"].replace("Z", "+00:00"))
        except Exception:
            dt = now

        return OrderResponse(
            id=1,
            order_id=intent["order_reference_id"],
            portfolio_id=1,
            symbol=intent["trading_symbol"],
            side=intent["transaction_type"],
            order_type="LIMIT",
            quantity=intent["quantity"],
            price=intent["limit_price"],
            execution_price=0.0,
            status=intent["status"],
            rejection_reason=intent.get("reconciliation_notes"),
            is_paper=False,
            source="GROWW_ORDER_INTENT_STORE",
            client_order_id=intent["order_reference_id"],
            created_at=dt,
            updated_at=dt,
        )

    # Fallback to Groww API inquiry
    if groww_service.is_authenticated and groww_service._client:
        try:
            status_resp = groww_service._client.get_order_status(segment="CASH", groww_order_id=order_id)
            if isinstance(status_resp, dict) and status_resp.get("order_status"):
                return OrderResponse(
                    id=1,
                    order_id=order_id,
                    portfolio_id=1,
                    symbol=status_resp.get("trading_symbol", "UNKNOWN"),
                    side=status_resp.get("transaction_type", "BUY"),
                    order_type=status_resp.get("order_type", "LIMIT"),
                    quantity=int(status_resp.get("quantity", 1)),
                    price=float(status_resp.get("price", 0.0)),
                    execution_price=float(status_resp.get("average_fill_price", 0.0)),
                    status=status_resp.get("order_status", "UNKNOWN"),
                    rejection_reason=status_resp.get("rejection_reason"),
                    is_paper=False,
                    source="GROWW_BROKER_API",
                    client_order_id=status_resp.get("order_reference_id"),
                    created_at=now,
                    updated_at=now,
                )
        except Exception:
            pass

    raise HTTPException(status_code=404, detail=f"Order '{order_id}' not found.")
