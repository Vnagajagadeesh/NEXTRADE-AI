# NEXTRADE AI - Architecture Specification

## 1. System Overview

NEXTRADE AI is architected as a modular, decoupled quantitative research and paper-trading platform designed for Indian equity markets.

```
+-------------------------------------------------------------------------+
|                         STREAMLIT DASHBOARD (UI)                        |
|   Overview | Market Watch | AI Analysis | Signals | Paper Trading | ...  |
+-------------------------------------------------------------------------+
                                    |
                    HTTP REST API / Direct Service Adapter
                                    v
+-------------------------------------------------------------------------+
|                            FASTAPI BACKEND                              |
|   /health | /universe | /market-data | /analysis | /predict | /orders   |
+-------------------------------------------------------------------------+
                                    |
      +-----------------------------+-----------------------------+
      |                             |                             |
      v                             v                             v
+------------------+     +--------------------+     +---------------------+
| MARKET DATA CORE |     |  EXECUTION ENGINE  |     |   QUANTITATIVE AI   |
| - YFinanceAdapter|     | - PaperEngine      |     | - TechnicalIndics   |
| - MockAdapter    |     | - IndianCostCalc   |     | - BaselineAIModel   |
+------------------+     | - RiskManager      |     | - SignalGenerator   |
                         +--------------------+     +---------------------+
                                    |
                                    v
                         +--------------------+
                         | SQLALCHEMY STORAGE |
                         | SQLite (WAL Mode)  |
                         | (Postgres Ready)   |
                         +--------------------+
```

## 2. Core Architectural Principles

1. **Provider Independence**: Market data consumers interact strictly with the abstract `MarketDataProvider` base class. Providers can be switched seamlessly via `DATA_PROVIDER=yfinance` or `DATA_PROVIDER=mock`.
2. **Idempotency & Safety**: All orders require unique client tokens (`client_order_id`) to prevent duplicate simulated executions. Live execution is structurally disabled at startup.
3. **Regulatory Fidelity**: Indian cash delivery charges (STT, NSE turnover charges, SEBI fees, GST at 18%, Stamp Duty on buy turnover) are calculated down to the paisa.
4. **Decoupled Database Sessions**: Database connectivity is isolated with Write-Ahead Logging (WAL) and 30-second busy timeouts to ensure SQLite handles concurrent requests smoothly.
