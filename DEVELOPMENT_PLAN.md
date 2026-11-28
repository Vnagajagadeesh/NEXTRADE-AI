# NEXTRADE AI - Development Plan & Milestone Roadmap

## Milestone Status

| Stage | Milestone | Status | Details |
|---|---|---|---|
| **Stage 1** | **Foundations, Architecture & Shell** | ✅ COMPLETE | FastAPI backend, SQLite WAL DB, models, 10 Streamlit views, 67 unit tests |
| **Stage 2** | **Virtual Portfolio & Execution Fidelity** | ✅ COMPLETE | Order idempotency, Indian statutory cost simulation (STT, GST, SEBI), average cost accounting, risk limits, 77 unit tests |
| **Stage 3** | **Indicators, Screening, ML Pipeline & Backtesting** | ✅ COMPLETE | EMA 20/50/200, Volume ratio & OBV, Support/Resistance pivots, ML pipeline with chronological splits, historical backtesting with slippage, 92 unit tests, 12/12 HTTP smoke tests |
| **Stage 4** | **Advanced Analytics & Future Live Broker** | ⏳ PLANNED | Deep backtesting, Walk-forward optimization, future compliant Groww broker integration (live trading) |

---

## Safety Policy for Subsequent Milestones
- Advanced ML models must provide empirical walk-forward backtest statistics and never claim guaranteed profitability.
- Live broker integration will remain strictly opt-in and require explicit user credential configuration in future milestones.
