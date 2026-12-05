# NEXTRADE AI - Risk Management Specification

## 1. Overview
The NEXTRADE AI Risk Management Engine enforces pre-trade boundaries on all simulated paper orders.

## 2. Pre-Trade Risk Checks

1. **Emergency Stop Halt**: If the system emergency stop switch is engaged, all simulated buy/sell orders are immediately rejected with `EMERGENCY_STOP_TRIGGERED`.
2. **Max Capital Allocation Per Trade**: BUY orders cannot exceed a configurable percentage (default: 25%) of current total portfolio value.
3. **Daily Loss Limit**: Cumulative realized losses within the current trading day cannot exceed `DAILY_LOSS_LIMIT_INR` (default: ₹200.00). If exceeded, further BUY orders are blocked.
4. **Sufficient Virtual Cash**: BUY orders require cash balance equal to `gross_amount + total_simulated_charges`.
5. **Holding Sufficiency**: SELL orders require existing position quantity `>= requested_quantity`.

## 3. Statutory Indian Equity Fees Simulated

| Charge | Rate | Applies To |
|---|---|---|
| **Brokerage** | ₹0.00 (or flat ₹20) | Both Buy & Sell |
| **STT (Securities Transaction Tax)** | 0.10% on turnover | Both Buy & Sell (Delivery) |
| **Exchange Turnover Fee (NSE)** | 0.00307% on turnover | Both Buy & Sell |
| **SEBI Turnover Charges** | ₹10 / crore (0.0001%) | Both Buy & Sell |
| **Stamp Duty** | 0.015% on turnover | BUY only |
| **GST** | 18% on (Brokerage + Exchange + SEBI) | Both Buy & Sell |
