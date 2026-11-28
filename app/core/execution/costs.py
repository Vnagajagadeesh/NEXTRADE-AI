"""NEXTRADE AI - Indian Equity Transaction Cost Simulator.

Accurately simulates statutory and brokerage charges for Indian NSE cash delivery equity trades:
- Brokerage: Zero or flat ₹20 / 0.05%
- STT (Securities Transaction Tax): 0.1% on Buy & Sell (delivery)
- Exchange Turnover Fee (NSE): 0.00307% (effective March 1, 2026 per Circular NSE/FA/73061)
- GST: 18% on (Brokerage + Exchange Fee + SEBI Fee)
- Stamp Duty: 0.015% on Buy turnover
- SEBI Turnover Charges: ₹10 per crore (0.0001%)
"""

from typing import Dict, Any
from app.models.order import OrderSide


def calculate_indian_trade_charges(
    side: OrderSide,
    quantity: int,
    price: float,
    flat_brokerage: float = 0.0,
) -> Dict[str, float]:
    """Calculate exact regulatory and simulated brokerage charges for a trade."""
    turnover = quantity * price

    # 1. Brokerage
    brokerage = round(flat_brokerage, 2)

    # 2. STT (Securities Transaction Tax) - 0.1% on delivery (both buy and sell)
    stt = round(turnover * 0.001, 2)

    # 3. Exchange Turnover Charges (NSE: 0.00307% per side effective March 1, 2026 per Circular NSE/FA/73061)
    # Comprises ₹306.99 transaction charges + ₹0.01 IPFT contribution per crore = ₹307/crore = 0.0000307
    exchange_charges = round(turnover * 0.0000307, 2)

    # 4. SEBI Turnover Charges (₹10 / crore => 0.0001%)
    sebi_charges = round(turnover * 0.000001, 2)

    # 5. Stamp Duty (0.015% on BUY only)
    stamp_duty = round(turnover * 0.00015, 2) if side == OrderSide.BUY else 0.0

    # 6. GST (18% on Brokerage + Exchange Charges + SEBI Charges)
    taxable_services = brokerage + exchange_charges + sebi_charges
    gst = round(taxable_services * 0.18, 2)

    total_charges = round(brokerage + stt + exchange_charges + gst + stamp_duty + sebi_charges, 2)

    if side == OrderSide.BUY:
        net_amount = round(turnover + total_charges, 2)
    else:
        net_amount = round(turnover - total_charges, 2)

    return {
        "turnover": round(turnover, 2),
        "brokerage": brokerage,
        "stt": stt,
        "exchange_charges": exchange_charges,
        "gst": gst,
        "stamp_duty": stamp_duty,
        "sebi_charges": sebi_charges,
        "total_charges": total_charges,
        "net_amount": net_amount,
    }


def calculate_roundtrip_delivery_charges(
    entry_price: float,
    exit_price: float,
    quantity: int = 1,
    flat_brokerage_per_order: float = 0.0,
    slippage_pct_per_leg: float = 0.05,
) -> Dict[str, Any]:
    """Calculate exact roundtrip statutory charges and separate market slippage for Indian delivery equities.

    Statutory Citations & Regulatory Breakdown (Effective 2026):
    - STT (Securities Transaction Tax): 0.1% on BUY turnover AND 0.1% on SELL turnover (Finance Act).
    - Exchange Turnover Fee: NSE Cash Equity 0.00307% on each leg (Circular NSE/FA/73061, effective March 1, 2026).
    - SEBI Turnover Charges: ₹10 per crore (0.0001%) on each leg (SEBI Circular).
    - Stamp Duty: 0.015% on BUY turnover only; zero on SELL (Indian Stamp Act, effective July 1, 2020).
    - GST: 18% on (Brokerage + Exchange Turnover Fee + SEBI Charges). STT and Stamp Duty are taxes, exempt from GST.
    - Slippage: Modeled separately from statutory fees (default 0.05% per leg = 0.10% roundtrip).
    - Notice: A flat 0.15% fee assumption is NOT universally accurate; exact fees vary with entry/exit prices and side.
    """
    buy_charges = calculate_indian_trade_charges(
        side=OrderSide.BUY,
        quantity=quantity,
        price=entry_price,
        flat_brokerage=flat_brokerage_per_order,
    )
    sell_charges = calculate_indian_trade_charges(
        side=OrderSide.SELL,
        quantity=quantity,
        price=exit_price,
        flat_brokerage=flat_brokerage_per_order,
    )

    total_statutory_charges = round(buy_charges["total_charges"] + sell_charges["total_charges"], 2)
    entry_turnover = buy_charges["turnover"]
    exit_turnover = sell_charges["turnover"]
    total_turnover = entry_turnover + exit_turnover

    # Statutory charges as a percentage of entry capital
    statutory_pct = round((total_statutory_charges / entry_turnover) * 100.0, 3) if entry_turnover > 0 else 0.0

    # Separate market slippage (0.05% on entry + 0.05% on exit = ~0.10% total)
    entry_slippage_inr = round(entry_turnover * (slippage_pct_per_leg / 100.0), 2)
    exit_slippage_inr = round(exit_turnover * (slippage_pct_per_leg / 100.0), 2)
    total_slippage_inr = round(entry_slippage_inr + exit_slippage_inr, 2)
    total_slippage_pct = round((slippage_pct_per_leg * 2.0), 3)

    # Gross P&L vs Net P&L
    gross_pnl_inr = round((exit_price - entry_price) * quantity, 2)
    gross_pnl_pct = round(((exit_price - entry_price) / entry_price) * 100.0, 2) if entry_price > 0 else 0.0

    net_pnl_inr = round(gross_pnl_inr - total_statutory_charges - total_slippage_inr, 2)
    net_pnl_pct = round(gross_pnl_pct - statutory_pct - total_slippage_pct, 2)

    return {
        "entry_price": entry_price,
        "exit_price": exit_price,
        "quantity": quantity,
        "gross_pnl_inr": gross_pnl_inr,
        "gross_pnl_pct": gross_pnl_pct,
        "buy_side_charges": buy_charges,
        "sell_side_charges": sell_charges,
        "total_statutory_charges_inr": total_statutory_charges,
        "statutory_charges_pct": statutory_pct,
        "slippage_inr": total_slippage_inr,
        "slippage_pct": total_slippage_pct,
        "total_friction_pct": round(statutory_pct + total_slippage_pct, 3),
        "net_pnl_inr": net_pnl_inr,
        "net_pnl_pct": net_pnl_pct,
        "statutory_breakdown": {
            "total_stt": round(buy_charges["stt"] + sell_charges["stt"], 2),
            "total_exchange": round(buy_charges["exchange_charges"] + sell_charges["exchange_charges"], 2),
            "total_gst": round(buy_charges["gst"] + sell_charges["gst"], 2),
            "total_stamp_duty": round(buy_charges["stamp_duty"], 2),
            "total_sebi": round(buy_charges["sebi_charges"] + sell_charges["sebi_charges"], 2),
            "total_brokerage": round(buy_charges["brokerage"] + sell_charges["brokerage"], 2),
        },
    }
