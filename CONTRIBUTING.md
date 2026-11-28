# Contributing to NEXTRADE AI

Thank you for your interest in contributing to **NEXTRADE AI**! 

NEXTRADE AI is an autonomous NSE equity research, market intelligence, and trading decision-support platform engineered with strict financial risk and security guardrails.

---

## 1. Non-Negotiable Safety Principles

Before submitting any Pull Request or proposing code changes, you must ensure that your modifications adhere strictly to these principles:

1. **Assisted Manual Trading Only**:
   - `LIVE_TRADING_ENABLED=False` and `PAPER_TRADING_ENABLED=False` must remain unchanged.
   - Never implement automated order placement, modification, or cancellation routines.
   - The user executes every trade manually via official Groww applications.

2. **Capital Protection & Sizing**:
   - Maximum first-trade total debit is capped at **₹500.00**, inclusive of estimated statutory fees.
   - Sizing calculations must require verified unencumbered available cash from Groww.
   - Short selling is prohibited. SELL signals must only be emitted for verified existing holdings (`existing_holding_qty > 0`).

3. **Data Integrity & Zero-Price Prevention**:
   - Missing, null, stale, or zero prices must never be defaulted to `₹0.00`.
   - Delayed market data must be explicitly labeled `[DELAYED/RESEARCH ONLY]`. Never describe delayed data as live.
   - If market data is unavailable, return `WAIT — DATA UNAVAILABLE`.

4. **Zero Credential Exposure**:
   - Never commit `.env` files, API keys, tokens, database files, or private chat IDs.
   - Use `scripts/audit_secrets.py` to scan for potential credential leakage before staging.

---

## 2. Development Workflow

### Setting Up Local Environment
```powershell
# Clone the repository
git clone <your-repo-url>
cd NEXTRADE-AI

# Create virtual environment
python -m venv venv
.\venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Configure environment placeholders
Copy-Item .env.example .env
```

### Running Tests
All new features, indicator calculations, and fixes must be accompanied by comprehensive unit and regression tests:

```powershell
# Run zero-price safety tests
pytest tests/test_zero_price_safety.py -v

# Run autonomous research platform tests
pytest tests/test_autonomous_research_platform.py -v

# Run Telegram assistant tests
pytest tests/test_telegram_assistant.py -v

# Run all test suites
pytest
```

### Running the Pre-Commit Secret Audit
```powershell
python scripts/audit_secrets.py
```
*Ensure that the audit passes with zero detected secret findings.*

---

## 3. Code Style & Standards

- **Python Version**: Python 3.12+ (tested with Python 3.13).
- **Type Annotations**: Comprehensive typing (`typing.Dict`, `typing.List`, `typing.Optional`, etc.).
- **Docstrings**: Clear docstrings explaining analytical inputs, regulatory constraints, and mathematical formulations.
- **Decimal Arithmetic**: Use `decimal.Decimal` with `ROUND_HALF_UP` for all statutory fee and capital sizing calculations.

---

## 4. Pull Request Guidelines

1. Create a feature branch from `main`:
   ```bash
   git checkout -b feature/your-feature-name
   ```
2. Make concise, verifiable commits.
3. Verify that 100% of test suites pass without warnings or regressions.
4. Ensure documentation (`README.md`, `.env.example`, etc.) is updated if configuration parameters change.
5. Submit your PR with a thorough description of changes and test outputs.
