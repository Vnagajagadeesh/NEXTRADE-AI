# NEXTRADE AI — Security & Vulnerability Disclosure Policy

## 1. Safety Policies & Operational Guarantees

NEXTRADE AI is engineered with defense-in-depth safety boundaries:

1. **Non-Negotiable Live Execution Lock**:
   - `LIVE_TRADING_ENABLED=false` and `PAPER_TRADING_ENABLED=false` are hardcoded defaults validated at startup in `app/config.py` (setting `LIVE_TRADING_ENABLED=true` raises `RuntimeError` at import time).
   - While `/api/v1/broker/groww/order/execute` exists as a guarded endpoint in `app/api/v1/broker.py`, it is hard-blocked by `LIVE_TRADING_ENABLED=false` (`EXECUTION_BLOCKED_SAFETY_LOCK`), requires explicit `CONFIRM_BUY_NSE_CNC_LIMIT` confirmation, and enforces a strict ₹500.00 maximum debit cap.
   - All equity orders are intended to be manually keyed by the user into the official Groww mobile app or website.

2. **Read-Only Broker Credentials**:
   - Groww API credentials (`GROWW_API_KEY`, `GROWW_API_SECRET`) are utilized exclusively for reading verified cash balances and demat holdings.
   - Broker tokens automatically expire and invalidate daily at 6:00 AM IST to enforce daily session freshness.
   - If broker authentication is lost or tokens expire, the system fails closed and marks available funds as `UNAVAILABLE` (never fabricating a ₹0.00 balance).

3. **Telegram Assistant Access Control**:
   - The Telegram bot operates on a strict allowlist configured via `TELEGRAM_CHAT_ID`.
   - Incoming updates from unauthorized chat IDs or user IDs are immediately rejected with an access-denied response.
   - Sensitive portfolio cash values, holdings, and risk parameters are never transmitted to unauthorized chats.

4. **Zero-Price Safeguard**:
   - Signals and trade sizing engines strictly validate that market price, stop-loss, and target levels are positive numbers with a minimum Risk/Reward ratio of 1.50:1.
   - The platform never defaults missing or unverified prices to ₹0.00.

---

## 2. Credential & Secret Management

- **Environment Isolation**: All credentials, tokens, and secrets must be injected through environment variables or local `.env` files.
- **Git Exclusion**: `.env`, `.env.*`, `*.db`, `*.sqlite`, `*.pem`, `*.key`, and `logs/` are strictly ignored by `.gitignore`.
- **Pre-Commit Auditing**: Contributors must run `python scripts/audit_secrets.py` prior to staging changes to verify that no tokens or secrets are committed.

---

## 3. Reporting a Vulnerability

If you discover a potential security vulnerability or credential leakage risk within NEXTRADE AI:

1. **Do not create a public GitHub issue.**
2. Send an advisory detailing:
   - Description of the vulnerability.
   - Affected files and line numbers.
   - Reproduction steps or proof of concept.
   - Potential impact.
3. The maintainer will investigate, remediate, and issue a patch promptly.
