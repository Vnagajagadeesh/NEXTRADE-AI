# NEXTRADE AI

**Autonomous NSE Equity Market Intelligence, Research & Trading Decision Support Platform**

[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688.svg)](https://fastapi.tiangolo.com/)
[![Streamlit](https://img.shields.io/badge/Streamlit-1.32%2B-FF4B4B.svg)](https://streamlit.io/)
[![Execution Mode](https://img.shields.io/badge/Mode-Assisted%20Manual%20Execution-orange.svg)](#safety--non-negotiable-safeguards)
[![First Trade Cap](https://img.shields.io/badge/First%20Trade%20Cap-%E2%82%B9500-success.svg)](#statutory-charges--500-capital-ceiling)

---

## ⚠️ Important Safety & Regulatory Notice

> **ASSISTED MANUAL EXECUTION ONLY**
> 
> NEXTRADE AI is an **autonomous research and decision-intelligence platform**, **NOT an automated trading bot**.
> - **Zero Automated Order Placement**: NEXTRADE AI **never** places, modifies, or cancels broker orders.
> - **Hardcoded Safety Locks**: `LIVE_TRADING_ENABLED=False` and `PAPER_TRADING_ENABLED=False` are enforced at startup.
> - **Manual Execution in Official Groww App**: Every trading decision, order entry, and confirmation is made manually by the user within the official Groww application or web portal.
> - **Read-Only Broker Integration**: Groww API connectivity is strictly read-only for fetching verified available cash and demat portfolio holdings.
> - **Strict Risk Ceiling**: The maximum first-trade debit is capped at **₹500.00**, inclusive of all Indian statutory charges (STT, GST, SEBI fees, exchange turnover charges, stamp duty).
> - **No Guaranteed Returns**: Quantitative indicators and AI conviction scores are probabilistic research tools and do not constitute financial advice.

---

## 🌟 Key Features

1. **Autonomous Market Intelligence Engine**:
   - Continuous regime detection: `BULLISH`, `BEARISH`, `SIDEWAYS`, or `HIGH VOLATILITY`.
   - NIFTY 50 and sector leadership/lagging analysis.
   - Market breadth monitoring (advances, declines, percentage above 50-day EMA).
   - Dynamic pivot points, Fibonacci support/resistance, and volatility tracking.

2. **Rigorous Multi-Disciplinary Stock Research**:
   - Technical Confluence: EMA (12, 26, 50, 200), SMA (20, 50, 200), RSI (14), MACD (12, 26, 9), ATR (14), Bollinger Bands, and relative volume breakout detection.
   - Fundamental Health: Balance sheet stability, ROE, ROCE, P/E, P/B, profit margins, and debt-to-equity ratios.
   - News and Corporate Catalyst Monitoring: Earnings calendar tracking and material announcements.

3. **Strict Decision Engine (`BUY`, `SELL`, `HOLD`, `WAIT`)**:
   - Quantitative conviction scoring (0 to 100) with a strict minimum threshold of 70.0 for BUY candidates.
   - Compulsory minimum Risk/Reward ratio of **1.50:1**.
   - **Zero-Price Signal Elimination**: Complete fail-closed validation guaranteeing that missing, null, stale, or zero market prices can never emit a BUY signal.
   - **Sell-Only-For-Holdings Rule**: Short selling is strictly barred; SELL recommendations apply solely to verified demat holdings (`existing_holding_qty > 0`).

4. **Telegram AI Trading Assistant**:
   - Secure Telegram Bot API integration with polling worker (no open ports required).
   - Authorized chat ID allowlist: unauthorized messages and commands are immediately rejected.
   - Interactive commands: `/start`, `/help`, `/market`, `/scan`, `/topstocks`, `/signals`, `/analyse SYMBOL`, `/portfolio`, `/risk`, `/report`, `/status`, `/pause`, `/resume`.
   - Automated market bell scheduler in `Asia/Kolkata` timezone (Pre-Market 8:45 AM, Open 9:20 AM, Mid-day scans, Close 3:35 PM, Evening research).

5. **Statutory Charges & ₹500 Capital Ceiling Engine**:
   - Exact Indian regulatory cost calculation using `ROUND_HALF_UP` Decimal arithmetic:
     - Groww Delivery Brokerage: `min(₹20, 0.1% trade value)`
     - STT: 0.1% on delivery Buy and Sell
     - NSE Exchange Turnover Charges: 0.00307%
     - Investor Protection Fund (IPF): 0.0001%
     - SEBI Turnover Fees: 0.0001%
     - Stamp Duty: 0.015% (Buy only)
     - GST: 18% on taxable brokerage and turnover charges
   - Verifies unencumbered available cash from Groww before generating trade sizing.

6. **Interactive Multi-Pane Streamlit Dashboard**:
   - Modern Dark Navy (`#0A1128`) and Cyan (`#00F0FF`) visual design.
   - Live overview, technical charts, opportunities scanner, Groww portfolio inspector, and backtest visualizer.

---

## 🏗️ Architecture

```mermaid
graph TD
    User([Telegram User]) <-->|Commands & Alerts| TelWorker[Telegram Worker & Scheduler]
    TelWorker -->|Scan Universe & Sizing| DecisionEngine[Decision & Risk Engine]
    DecisionEngine -->|Multi-Disciplinary Research| ResearchEngine[Stock Research Engine]
    ResearchEngine -->|Historical & Delayed Data| YFinance[Yahoo Finance Provider]
    ResearchEngine -->|Read-Only Margin & Holdings| GrowwBroker[Groww Read-Only API]
    DecisionEngine -->|Charges & Position Sizing| SizingEngine[₹500 Position Calculator]
    DecisionEngine -->|Immutable Audit Log| SQLite[(Audit Database SQLite)]
    FastAPI[FastAPI Backend :8000] -->|Health & Telemetry| TelWorker
    Streamlit[Streamlit UI :8501] -->|Inspection & Visualization| FastAPI
```

---

## 🛠️ Technology Stack

- **Backend**: Python 3.12+ (tested on Python 3.13), FastAPI, Uvicorn, Pydantic v2
- **Data & Quantitative Analysis**: Pandas, NumPy, Scikit-Learn, yfinance
- **Broker Interface**: Official Groww API Client (strictly read-only mode)
- **Messaging**: Official Telegram Bot API (HTTP-based polling and webhook options)
- **Frontend**: Streamlit, Plotly
- **Database**: SQLite (WAL mode enabled) / PostgreSQL-ready via SQLAlchemy
- **Containerization**: Docker, Docker Compose

---

## 🚀 Installation & Local Setup (Windows)

### 1. Prerequisites
- **Python 3.12+** installed and available in PATH.
- **Git** installed.
- PowerShell 5.1+ or PowerShell Core.

### 2. Clone the Repository
```powershell
cd D:\
git clone <your-repo-url> NEXTRADE-AI
cd NEXTRADE-AI
```

### 3. Create and Activate Virtual Environment
```powershell
python -m venv venv
.\venv\Scripts\activate
```

### 4. Install Dependencies
```powershell
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 5. Configure Environment Variables
Copy `.env.example` to `.env`:
```powershell
Copy-Item .env.example .env
```

Edit `.env` to configure your credentials:
```env
# Mandatory for Telegram Assistant
TELEGRAM_BOT_TOKEN="your_bot_token_from_botfather"
TELEGRAM_CHAT_ID="your_telegram_chat_id"
TELEGRAM_ENABLED=true

# Optional for Groww Read-Only Cash & Portfolio Inspection
GROWW_API_KEY="your_groww_read_only_key"
GROWW_API_SECRET="your_groww_read_only_secret"

# Non-Negotiable Safety Locks (Must remain false)
LIVE_TRADING_ENABLED=false
PAPER_TRADING_ENABLED=false
```

---

## 💻 Running the Services

### Service 1: Telegram Autonomous Worker & Scheduler
In your primary PowerShell terminal:
```powershell
.\venv\Scripts\activate
python -m app.services.telegram.worker
```
*The worker starts polling Telegram for authorized commands and activates market schedules.*

### Service 2: FastAPI Backend Server
In a second terminal:
```powershell
.\venv\Scripts\activate
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```
- Interactive OpenAPI Docs: `http://127.0.0.1:8000/docs`
- Health Endpoint: `http://127.0.0.1:8000/api/v1/health`

### Service 3: Streamlit Research Dashboard
In a third terminal:
```powershell
.\venv\Scripts\activate
streamlit run dashboard\streamlit_app.py
```
- Dashboard URL: `http://localhost:8501`

---

## 🐳 Docker Deployment

A multi-container setup running FastAPI, the Telegram Worker, and Streamlit can be deployed with Docker Compose:

```bash
# Build and run all services in background
docker compose up -d --build

# View logs from Telegram worker
docker compose logs -f telegram_worker

# Check service status
docker compose ps
```

---

## 🧪 Testing & Quality Assurance

Run the complete test suite including safety validations:

```powershell
# Run zero-price safety tests
pytest tests/test_zero_price_safety.py -v

# Run autonomous platform tests
pytest tests/test_autonomous_research_platform.py -v

# Run Telegram assistant tests
pytest tests/test_telegram_assistant.py -v

# Run full project test suite
pytest
```

---

## 🔒 Security Practices

- **Zero Hardcoded Secrets**: All API keys, tokens, and credentials load strictly from environment variables.
- **Fail-Closed Authorization**: Telegram assistant silently drops and logs messages from any chat ID not present in `TELEGRAM_CHAT_ID`.
- **Read-Only Broker Guardrails**: No order creation, modification, or cancellation functions exist in the Groww service.
- **Token Invalidation**: Groww broker sessions automatically invalidate daily at 6:00 AM IST to ensure fresh authentication checks.
- For reporting vulnerabilities, consult [SECURITY.md](SECURITY.md).

---

## ⚖️ Disclaimer

*NEXTRADE AI is developed exclusively for technical analysis, educational equity research, and manual trading decision support. The authors and contributors are not SEBI-registered financial advisers. Past performance or indicator confluence is not indicative of future market returns. You bear full personal responsibility for every trade executed in your Groww account.*
