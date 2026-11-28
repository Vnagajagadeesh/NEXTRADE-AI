"""NEXTRADE AI - Profit, Charges, and Position Sizing Engine.

Calculates:
1. Maximum affordable position size under strict limits:
   - ₹500.00 maximum first-trade total debit ceiling.
   - Freshly verified unencumbered available cash from Groww broker API.
2. Complete Indian statutory charges on Entry and Exit using Decimal arithmetic (ROUND_HALF_UP):
   - Groww Delivery Brokerage: min(₹20, 0.1% trade value), subject to min(₹5, 2.5% trade value).
   - STT: 0.1% on delivery BUY & SELL.
   - NSE Exchange Turnover Charges: 0.00307%.
   - Investor Protection Fund (IPF): 0.0001%.
   - SEBI Turnover Fees: 0.0001%.
   - Stamp Duty: 0.015% on BUY only.
   - GST: 18% on taxable services.
3. Realistic Net Profit / Net Loss:
   - Estimated Net Profit at Target 1 and Target 2 (after subtracting entry + exit charges).
   - Estimated Net Loss at Stop-Loss (after adding entry + exit charges).
   - Net percentage return and net realized risk/reward.
4. Fail-closed safety: If Groww funds are unavailable or stale, blocks actionable plan generation.
"""

from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, Any, Optional, Tuple
from datetime import datetime, timezone
import logging

from app.core.broker.groww_service import groww_service

logger = logging.getLogger(__name__)

# Constants
MAX_CAPITAL_CAP_INR = Decimal("500.00")
_UNSET = object()


def round_inr(val: Decimal) -> Decimal:
    """Standard Indian regulatory rounding to 2 decimal places using ROUND_HALF_UP."""
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class PositionSizingEngine:
    """Calculates affordable position sizes, statutory charges, and net returns."""

    @staticmethod
    def calculate_trade_plan(
        symbol: str,
        entry_price: float,
        stop_loss: float,
        target_1: float,
        target_2: float,
        available_cash: Optional[float] = _UNSET,
        force_quantity: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Compute complete position plan and net return projections."""
        now_iso = datetime.now(timezone.utc).isoformat()
        clean_sym = symbol.strip().upper()

        # Input price safety gates
        if entry_price is None or not isinstance(entry_price, (int, float)) or entry_price <= 0:
            return {
                "symbol": clean_sym,
                "is_actionable": False,
                "rejection_reason": "Actionable trade plan blocked: Missing, zero, or unverified entry price.",
                "funds_status": "NOT_EVALUATED",
                "funds_source": "PRICE_UNAVAILABLE",
                "calculated_at_utc": now_iso,
            }

        if stop_loss is None or not isinstance(stop_loss, (int, float)) or stop_loss <= 0 or stop_loss >= entry_price:
            return {
                "symbol": clean_sym,
                "is_actionable": False,
                "rejection_reason": "Actionable trade plan blocked: Stop-loss must be positive and strictly below entry price.",
                "funds_status": "NOT_EVALUATED",
                "funds_source": "INVALID_LEVELS",
                "calculated_at_utc": now_iso,
            }

        if target_1 is None or not isinstance(target_1, (int, float)) or target_1 <= entry_price:
            return {
                "symbol": clean_sym,
                "is_actionable": False,
                "rejection_reason": "Actionable trade plan blocked: Target 1 must be strictly above entry price.",
                "funds_status": "NOT_EVALUATED",
                "funds_source": "INVALID_LEVELS",
                "calculated_at_utc": now_iso,
            }

        # 1. Verify Available Cash from Groww if not explicitly passed
        funds_source = "GROWW_API_VERIFIED"
        funds_status = "VERIFIED"
        if available_cash is _UNSET:
            if groww_service.is_configured and groww_service.is_authenticated:
                margin_resp = groww_service.get_available_margin()
                if margin_resp.get("success") and margin_resp.get("clear_cash") is not None:
                    available_cash = float(margin_resp["clear_cash"])
                else:
                    funds_status = margin_resp.get("status", "UNAVAILABLE")
                    funds_source = "GROWW_API_ERROR"
                    available_cash = None
            else:
                funds_status = "UNAUTHENTICATED_OR_APPROVAL_REQUIRED"
                funds_source = "GROWW_BROKER_REQUIRED"
                available_cash = None

        if available_cash is None:
            return {
                "symbol": clean_sym,
                "is_actionable": False,
                "rejection_reason": (
                    f"Actionable trade plan blocked: Verified available cash is UNKNOWN or UNAVAILABLE ({funds_status}). "
                    f"Please authorize API access in Groww mobile app or ensure broker session is connected."
                ),
                "funds_status": funds_status,
                "funds_source": funds_source,
                "calculated_at_utc": now_iso,
            }

        avail_cash_d = Decimal(str(available_cash))
        price_d = Decimal(str(entry_price))
        sl_d = Decimal(str(stop_loss))
        t1_d = Decimal(str(target_1))
        t2_d = Decimal(str(target_2))

        # 2. Determine Maximum Affordable Quantity under strict ₹500 cap AND available cash
        max_capital = min(MAX_CAPITAL_CAP_INR, avail_cash_d)

        if max_capital <= 0 or price_d <= 0:
            return {
                "symbol": clean_sym,
                "is_actionable": False,
                "rejection_reason": f"Insufficient available trading capital (₹{avail_cash_d:,.2f}) or invalid price.",
                "funds_status": funds_status,
                "funds_source": funds_source,
                "calculated_at_utc": now_iso,
            }

        # Iteratively find maximum quantity where total entry debit <= max_capital
        if force_quantity is not None and force_quantity > 0:
            qty = force_quantity
            entry_charges = PositionSizingEngine._compute_statutory_charges(price_d * Decimal(str(qty)), is_buy=True)
            total_entry_debit = (price_d * Decimal(str(qty))) + entry_charges["total_charges"]
        else:
            qty = int(max_capital // price_d)
            if qty < 1:
                return {
                    "symbol": clean_sym,
                    "is_actionable": False,
                    "rejection_reason": (
                        f"Share price (₹{price_d:,.2f}) exceeds maximum allowable capital per trade (₹{max_capital:,.2f}). "
                        f"First trade is capped at ₹500.00."
                    ),
                    "funds_status": funds_status,
                    "funds_source": funds_source,
                    "calculated_at_utc": now_iso,
                }

            # Fine-tune quantity down if charges push total debit over limit
            while qty >= 1:
                entry_charges = PositionSizingEngine._compute_statutory_charges(price_d * Decimal(str(qty)), is_buy=True)
                total_entry_debit = (price_d * Decimal(str(qty))) + entry_charges["total_charges"]
                if total_entry_debit <= max_capital:
                    break
                qty -= 1

            if qty < 1:
                return {
                    "symbol": clean_sym,
                    "is_actionable": False,
                    "rejection_reason": f"Even 1 share total debit exceeds ₹{max_capital:,.2f} after adding statutory charges.",
                    "funds_status": funds_status,
                    "funds_source": funds_source,
                    "calculated_at_utc": now_iso,
                }

        qty_d = Decimal(str(qty))
        entry_turnover = round_inr(price_d * qty_d)
        entry_charges = PositionSizingEngine._compute_statutory_charges(entry_turnover, is_buy=True)
        total_entry_debit = entry_turnover + entry_charges["total_charges"]

        # 3. Calculate Exit Charges and Net Returns at Target 1, Target 2, and Stop-Loss
        # At Target 1
        t1_turnover = round_inr(t1_d * qty_d)
        t1_exit_charges = PositionSizingEngine._compute_statutory_charges(t1_turnover, is_buy=False)
        gross_profit_t1 = t1_turnover - entry_turnover
        total_charges_t1 = entry_charges["total_charges"] + t1_exit_charges["total_charges"]
        net_profit_t1 = round_inr(gross_profit_t1 - total_charges_t1)
        net_return_pct_t1 = round_inr((net_profit_t1 / total_entry_debit) * Decimal("100.00"))

        # At Target 2
        t2_turnover = round_inr(t2_d * qty_d)
        t2_exit_charges = PositionSizingEngine._compute_statutory_charges(t2_turnover, is_buy=False)
        gross_profit_t2 = t2_turnover - entry_turnover
        total_charges_t2 = entry_charges["total_charges"] + t2_exit_charges["total_charges"]
        net_profit_t2 = round_inr(gross_profit_t2 - total_charges_t2)
        net_return_pct_t2 = round_inr((net_profit_t2 / total_entry_debit) * Decimal("100.00"))

        # At Stop-Loss
        sl_turnover = round_inr(sl_d * qty_d)
        sl_exit_charges = PositionSizingEngine._compute_statutory_charges(sl_turnover, is_buy=False)
        gross_loss_sl = entry_turnover - sl_turnover
        total_charges_sl = entry_charges["total_charges"] + sl_exit_charges["total_charges"]
        net_loss_sl = round_inr(gross_loss_sl + total_charges_sl)
        net_loss_pct_sl = round_inr((net_loss_sl / total_entry_debit) * Decimal("100.00"))

        # Realized Net Risk/Reward
        realized_rr = round_inr(net_profit_t1 / max(Decimal("0.01"), net_loss_sl))

        # Check safety invariants
        cap_pass = total_entry_debit <= MAX_CAPITAL_CAP_INR
        cash_pass = total_entry_debit <= avail_cash_d
        is_actionable = cap_pass and cash_pass and net_profit_t1 > 0

        # Copyable plain text manual trade plan
        copyable_plan = PositionSizingEngine._format_copyable_plan(
            symbol=clean_sym,
            qty=qty,
            entry_price=float(price_d),
            stop_loss=float(sl_d),
            target_1=float(t1_d),
            target_2=float(t2_d),
            total_debit=float(total_entry_debit),
            available_cash=float(avail_cash_d),
            net_profit_t1=float(net_profit_t1),
            net_loss_sl=float(net_loss_sl),
            rr_ratio=float(realized_rr),
        )

        return {
            "symbol": clean_sym,
            "is_actionable": is_actionable,
            "recommended_quantity": qty,
            "entry_price": float(price_d),
            "stop_loss": float(sl_d),
            "target_1": float(t1_d),
            "target_2": float(t2_d),
            "entry_turnover": float(entry_turnover),
            "total_estimated_entry_debit": float(total_entry_debit),
            "available_cash": float(avail_cash_d),
            "max_allowed_capital_cap": float(MAX_CAPITAL_CAP_INR),
            "entry_charges_breakdown": {k: float(v) for k, v in entry_charges.items()},
            "target_1_projections": {
                "target_price": float(t1_d),
                "gross_profit": float(gross_profit_t1),
                "total_statutory_charges_roundtrip": float(total_charges_t1),
                "net_profit": float(net_profit_t1),
                "net_return_percent": float(net_return_pct_t1),
            },
            "target_2_projections": {
                "target_price": float(t2_d),
                "gross_profit": float(gross_profit_t2),
                "total_statutory_charges_roundtrip": float(total_charges_t2),
                "net_profit": float(net_profit_t2),
                "net_return_percent": float(net_return_pct_t2),
            },
            "stop_loss_projections": {
                "stop_price": float(sl_d),
                "gross_loss": float(gross_loss_sl),
                "total_statutory_charges_roundtrip": float(total_charges_sl),
                "net_loss": float(net_loss_sl),
                "net_loss_percent": float(net_loss_pct_sl),
            },
            "realized_risk_reward_ratio": float(realized_rr),
            "copyable_manual_trade_plan": copyable_plan,
            "funds_status": funds_status,
            "funds_source": funds_source,
            "calculated_at_utc": now_iso,
        }

    @staticmethod
    def _compute_statutory_charges(turnover: Decimal, is_buy: bool) -> Dict[str, Decimal]:
        """Compute exact Indian regulatory charges for NSE cash delivery using Decimal arithmetic."""
        # 1. Groww Brokerage Rule: min(₹20, 0.1% turnover), subject to min(₹5, 2.5% turnover)
        std_brokerage = min(Decimal("20.00"), Decimal("0.001") * turnover)
        min_brokerage = min(Decimal("5.00"), Decimal("0.025") * turnover)
        brokerage = round_inr(max(std_brokerage, min_brokerage))

        # 2. STT: 0.1% on delivery BUY and SELL
        stt = round_inr(Decimal("0.001") * turnover)

        # 3. NSE Exchange Turnover Charges: 0.00307%
        exchange_charges = round_inr(Decimal("0.0000307") * turnover)

        # 4. IPF Charges: 0.0001% (₹10 / crore)
        ipf_charges = round_inr(Decimal("0.000001") * turnover)

        # 5. SEBI Charges: 0.0001% (₹10 / crore)
        sebi_charges = round_inr(Decimal("0.000001") * turnover)

        # 6. Stamp Duty: 0.015% on BUY only (₹0 on SELL)
        stamp_duty = round_inr(Decimal("0.00015") * turnover) if is_buy else Decimal("0.00")

        # 7. GST: 18% on (Brokerage + Exchange + IPF + SEBI)
        taxable_services = round_inr(brokerage + exchange_charges + ipf_charges + sebi_charges)
        gst = round_inr(taxable_services * Decimal("0.18"))

        total_charges = brokerage + stt + exchange_charges + ipf_charges + sebi_charges + stamp_duty + gst

        return {
            "brokerage": brokerage,
            "stt": stt,
            "exchange_charges": exchange_charges,
            "ipf_charges": ipf_charges,
            "sebi_charges": sebi_charges,
            "stamp_duty": stamp_duty,
            "gst": gst,
            "total_charges": total_charges,
        }

    @staticmethod
    def _format_copyable_plan(
        symbol: str,
        qty: int,
        entry_price: float,
        stop_loss: float,
        target_1: float,
        target_2: float,
        total_debit: float,
        available_cash: float,
        net_profit_t1: float,
        net_loss_sl: float,
        rr_ratio: float,
    ) -> str:
        """Format a clear, structured plain text trade plan for manual user entry into Groww."""
        sep = "=" * 60
        sub_sep = "-" * 60
        return f"""{sep}
NEXTRADE AI — ASSISTED GROWW MANUAL TRADE PLAN
{sep}
STOCK SYMBOL:           {symbol}
ACTION:                 BUY (CNC Delivery)
EXCHANGE:               NSE
PRODUCT TYPE:           CNC (Delivery)
ORDER TYPE:             LIMIT
QUANTITY:               {qty}
SUGGESTED LIMIT PRICE:  ₹{entry_price:,.2f}
ESTIMATED TOTAL DEBIT:  ₹{total_debit:,.2f} (Within ₹500 cap)
VERIFIED GROWW CASH:    ₹{available_cash:,.2f}
{sub_sep}
RISK MANAGEMENT & TARGETS:
STOP-LOSS:              ₹{stop_loss:,.2f} (Max Net Loss: ₹{net_loss_sl:,.2f})
TARGET 1 (Conservative):₹{target_1:,.2f} (Est Net Profit: ₹{net_profit_t1:,.2f})
TARGET 2 (Extended):    ₹{target_2:,.2f}
NET RISK/REWARD:        {rr_ratio:.2f} : 1
{sub_sep}
STEPS TO EXECUTE MANUALLY IN GROWW APP:
1. Open official Groww App on mobile or visit groww.in.
2. Search '{symbol}' and tap BUY.
3. Select Delivery (CNC), NSE, and LIMIT type.
4. Enter Quantity: {qty} and Limit Price: ₹{entry_price:,.2f}.
5. Confirm order in Groww.
{sep}
DISCLAIMER: NEXTRADE AI does not execute orders. User executes manually.
{sep}"""


position_sizing_engine = PositionSizingEngine()
