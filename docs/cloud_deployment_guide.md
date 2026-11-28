# NEXTRADE AI — Cloud Deployment & Operations Guide

## Overview

NEXTRADE AI is an **Assisted Manual Trading & Cloud AI Decision Intelligence Platform**. 
- It autonomously monitors the NSE equity market, evaluates setups against disciplined quantitative indicators, and dispatches detailed actionable trade alerts directly to your private Telegram chat.
- **You manually execute trades through your official Groww mobile app or website.**
- **`LIVE_TRADING_ENABLED=False` and `PAPER_TRADING_ENABLED=False` are hardcoded safety locks.** NEXTRADE AI never submits, modifies, or cancels broker orders.

---

## 1. Cloud Architecture

A production deployment runs three coordinated services:

```mermaid
graph TD
    TelegramUser[Telegram User / Groww App] <-->|Commands & Alerts| TelegramWorker[Telegram Background Worker & Scheduler]
    TelegramWorker -->|Scan & Sizing| ResearchEngine[AI Research & Decision Engine]
    ResearchEngine -->|Read-Only Data| GrowwAPI[Groww Broker API Read-Only]
    ResearchEngine -->|Historical Data| MarketFeed[NSE Market Data / yfinance]
    FastAPI[FastAPI Backend Server :8000] -->|Health & Webhook| TelegramWorker
    Streamlit[Streamlit UI :8501] -->|Inspection| FastAPI
    TelegramWorker -->|Audit Logs| SQLiteDB[(Persistent SQLite DB)]
```

1. **FastAPI Backend (`:8000`)**: Core REST API, webhook listener, and system health checks.
2. **Telegram Worker & Scheduler (`telegram_worker`)**: Autonomous background process that polls Telegram commands and triggers scheduled market reports in `Asia/Kolkata` time.
3. **Streamlit UI (`:8501`)**: Optional web inspection dashboard for detailed interactive charts and research platform.

---

## 2. Docker Compose Deployment (Recommended)

### Step 1: Clone and Configure

On your cloud server (e.g. AWS EC2 Ubuntu 24.04 or DigitalOcean Droplet):

```bash
git clone <your-repo-url> /opt/nextrade-ai
cd /opt/nextrade-ai
cp .env.example .env
nano .env
```

Set your credentials in `.env`:
```env
TELEGRAM_BOT_TOKEN="your_token_from_botfather"
TELEGRAM_CHAT_ID="your_telegram_chat_id"
TELEGRAM_ENABLED=true
GROWW_API_KEY="your_groww_key"
GROWW_API_SECRET="your_groww_secret"
LIVE_TRADING_ENABLED=false
PAPER_TRADING_ENABLED=false
```

### Step 2: Build and Start Containers

```bash
docker compose up -d --build
```

### Step 3: Verify Container Health

```bash
docker compose ps
docker compose logs -f telegram_worker
curl http://localhost:8000/api/v1/health
```

---

## 3. Telegram Webhook vs Polling

- **Secure Polling (Default):** Zero inbound open ports or public domain required. Ideal for secure private cloud instances. Simply leave `TELEGRAM_WEBHOOK_URL` empty.
- **HTTPS Webhook:** If you attach a domain with SSL (e.g., via Nginx or Cloudflare):
  ```env
  TELEGRAM_WEBHOOK_URL="https://yourdomain.com/api/v1/telegram/webhook"
  TELEGRAM_WEBHOOK_SECRET="your_generated_secret_token"
  ```
  Register the webhook via curl or the API endpoint `POST /api/v1/telegram/webhook/set`.

---

## 4. Market Schedule (`Asia/Kolkata` Timezone)

The scheduler automatically fires on NSE trading days:
- **08:45 AM IST:** Pre-Market Intelligence (Pivots, support/resistance, global regime).
- **09:20 AM IST:** Opening Market Assessment (Trend confirmation & initial volatility).
- **09:35 AM – 03:25 PM IST:** Periodic intraday scans & qualified opportunity alerts.
- **03:35 PM IST:** Market Closing Report (Closing indices, advances/declines).
- **06:00 PM IST:** Evening Research & Fundamental Summary.

---

## 5. Security & Safety Checklist

- [x] `LIVE_TRADING_ENABLED=False` hardcoded.
- [x] Maximum first-trade total debit capped at ₹500.00.
- [x] Verified available cash check before sizing plans.
- [x] NSE Equity CNC delivery only (no intraday, F&O, leverage).
- [x] Bot tokens and broker keys masked in all logs and outputs.
- [x] Unauthorized Telegram IDs strictly rejected.
- [x] Duplicate alerts suppressed within a 4-hour window.
- [x] Price staleness warnings explicitly displayed on all alerts.
