# NEXTRADE AI — Production Recovery & Security Operations Runbook (Phase 34)

## 1. Duplicate Polling Worker (`HTTP 409 Conflict`)
- **Symptom:** Logs show `[FAILURE_ALERT] DUPLICATE WORKER DETECTED (HTTP 409 Conflict #N)`.
- **Cause:** More than one process is polling the same `TELEGRAM_BOT_TOKEN` (e.g., local laptop terminal + Railway worker, or `replicas > 1`).
- **Resolution:**
  1. Stop any local `python -m app.services.telegram.worker` process.
  2. Confirm Railway service `numReplicas` is `1` (enforced in `railway.json`).
  3. Worker automatically backs off 15 seconds and resumes cleanly once the duplicate stops.

## 2. Telegram Token or Groww Credential Compromise
1. **Telegram:** Open `@BotFather` in Telegram, send `/revoke`, select your bot, copy the new token, and update `TELEGRAM_BOT_TOKEN` privately in Railway Variables. Never paste tokens in chat, logs, or `.env.example`.
2. **Groww:** Revoke the API key/secret in your Groww Developer portal and update `GROWW_API_KEY` / `GROWW_API_SECRET` in Railway Variables.

## 3. SQLite Persistence & Backup / Recovery (`/app/data/paper_trading.db`)
- **Volume:** Railway mounts persistent storage at `/app/data` (`DATABASE_URL=sqlite:////app/data/paper_trading.db`), running in `WAL` mode.
- **Zero-Downtime Backup:** Use SQLite's online backup API (`sqlite3 /app/data/paper_trading.db ".backup /app/data/backup_$(date +%F).db"`) so WAL frames are flushed safely.
- **State Recovery:** `TelegramBotState` stores pause state, watchlist symbols, `last_completed_slot`, and `last_evaluated_regime`. `TelegramNotificationLog` prevents duplicate alerts across container restarts.

## 4. Safety Lock Invariants
- `LIVE_TRADING_ENABLED=False` and `PAPER_TRADING_ENABLED=False` are enforced at import time in `app/config.py`.
- Maximum first-trade debit is hardcoded to `Decimal("500.00")` in `PositionSizingEngine` and `GrowwOrderService`.
