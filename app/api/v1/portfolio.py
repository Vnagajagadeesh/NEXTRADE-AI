"""NEXTRADE AI - Real Groww Portfolio API Endpoints.

Retrieves actual equity demat holdings, live unencumbered cash balances,
and open trading positions directly from the authenticated Groww broker account.
Never substitutes sample data, mock responses, or locally simulated balances.
"""

from typing import Optional, List
from datetime import datetime, timezone
import logging
from fastapi import APIRouter, HTTPException

from app.core.broker.groww_service import groww_service
from app.schemas.portfolio import PortfolioDetail, PositionSchema

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Real Portfolio (Groww)"])


@router.get("/portfolio", response_model=PortfolioDetail)
def get_portfolio():
    """Retrieve real Groww broker portfolio valuation, cash balance, and demat holdings.

    Source of Truth: Actual Groww API margin details and demat holdings.
    """
    now = datetime.now(timezone.utc)

    if not groww_service.is_configured:
        return PortfolioDetail(
            id=1,
            name="Groww Account (Unconfigured)",
            initial_capital=0.0,
            cash_balance=None,
            funds_status="CREDENTIALS_MISSING",
            broker_status="NOT_CONFIGURED",
            invested_capital=0.0,
            current_portfolio_value=0.0,
            total_unrealized_pnl=0.0,
            total_realized_pnl=0.0,
            total_pnl=0.0,
            total_return_percent=0.0,
            positions_count=0,
            is_paper=False,
            is_live=False,
            broker="GROWW",
            error="Groww credentials not configured. Please set GROWW_API_KEY and GROWW_API_SECRET.",
            created_at=now,
            updated_at=now,
            positions=[],
        )

    # Ensure authenticated
    if not groww_service.is_authenticated:
        auth_res = groww_service.authenticate()
        if not auth_res.get("success"):
            err_status = auth_res.get("status", "AUTH_FAILED")
            return PortfolioDetail(
                id=1,
                name=f"Groww Account ({err_status})",
                initial_capital=0.0,
                cash_balance=None,
                funds_status=err_status,
                broker_status=err_status,
                invested_capital=0.0,
                current_portfolio_value=0.0,
                total_unrealized_pnl=0.0,
                total_realized_pnl=0.0,
                total_pnl=0.0,
                total_return_percent=0.0,
                positions_count=0,
                is_paper=False,
                is_live=False,
                broker="GROWW",
                error=auth_res.get("message", "Groww authentication failed."),
                created_at=now,
                updated_at=now,
                positions=[],
            )

    # 1. Fetch live margins / clear cash
    margin_res = groww_service.get_available_margin()
    if margin_res.get("success") and margin_res.get("clear_cash") is not None:
        clear_cash: Optional[float] = float(margin_res["clear_cash"])
        funds_status = "VERIFIED"
        funds_retrieved_at = margin_res.get("retrieved_at_utc")
        funds_error = None
    else:
        clear_cash = None
        funds_status = margin_res.get("status", "API_ERROR")
        funds_retrieved_at = margin_res.get("retrieved_at_utc")
        funds_error = margin_res.get("message", "Could not retrieve available margin from Groww.")

    # 2. Fetch live demat holdings
    holdings_resp = groww_service.get_holdings()
    raw_holdings = holdings_resp.get("data", []) if holdings_resp.get("success") else []

    positions_list: List[PositionSchema] = []
    total_invested = 0.0
    total_market_val = 0.0
    total_unrealized = 0.0

    idx = 1
    for h in raw_holdings:
        qty = int(h.get("quantity", 0))
        if qty <= 0:
            continue
        avg_p = float(h.get("average_price", 0.0))
        ltp = float(h.get("ltp", h.get("current_price", avg_p)))
        invested = qty * avg_p
        mkt_val = qty * ltp
        pnl = mkt_val - invested

        total_invested += invested
        total_market_val += mkt_val
        total_unrealized += pnl

        positions_list.append(
            PositionSchema(
                id=idx,
                symbol=h.get("trading_symbol", ""),
                exchange="NSE",
                quantity=qty,
                average_price=avg_p,
                current_price=ltp,
                unrealized_pnl=round(pnl, 2),
                realized_pnl=0.0,
                market_value=round(mkt_val, 2),
                created_at=now,
                updated_at=now,
            )
        )
        idx += 1

    effective_cash = clear_cash if clear_cash is not None else 0.0
    total_portfolio_val = round(effective_cash + total_market_val, 2)
    ret_pct = round((total_unrealized / total_invested * 100), 2) if total_invested > 0 else 0.0

    return PortfolioDetail(
        id=1,
        name="Groww Live Demat Portfolio",
        currency="INR",
        initial_capital=round(effective_cash + total_invested, 2),
        cash_balance=round(clear_cash, 2) if clear_cash is not None else None,
        funds_status=funds_status,
        funds_retrieved_at=funds_retrieved_at,
        broker_status="AUTHENTICATED",
        invested_capital=round(total_invested, 2),
        current_portfolio_value=total_portfolio_val,
        total_unrealized_pnl=round(total_unrealized, 2),
        total_realized_pnl=0.0,
        total_pnl=round(total_unrealized, 2),
        total_return_percent=ret_pct,
        positions_count=len(positions_list),
        is_paper=False,
        is_live=True,
        broker="GROWW",
        error=funds_error,
        created_at=now,
        updated_at=now,
        positions=positions_list,
    )


@router.post("/portfolio/reset")
def reset_portfolio_disabled():
    """Virtual portfolio reset is strictly removed in Real Trading mode."""
    raise HTTPException(
        status_code=400,
        detail="Virtual portfolio reset is removed. NEXTRADE AI is operating in Real Groww Trading mode.",
    )
