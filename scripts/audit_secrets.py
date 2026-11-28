"""NEXTRADE AI - Secret & Credential Pre-Commit Audit Tool.
Scans all tracked and candidate files for leaked credentials, tokens, or keys.
"""

import os
import re

PATTERNS = [
    ("Private Key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("Telegram Bot Token", re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b")),
    ("Generic Secret Assignment", re.compile(r"(?i)(?:api[_-]?key|secret|token|password|passwd|auth[_-]?token)\s*[:=]\s*['\"][A-Za-z0-9_\-]{16,}['\"]")),
    ("Groww API Secret", re.compile(r"(?i)groww_api_(?:key|secret)\s*=\s*['\"][^'\"]{6,}['\"]")),
    ("Telegram Token Assignment", re.compile(r"(?i)telegram_bot_token\s*=\s*['\"][^'\"]{10,}['\"]")),
]

EXCLUDE_DIRS = {".git", "venv", ".venv", "__pycache__", ".pytest_cache", "data", "logs"}
EXCLUDE_FILES = {".env", ".env.local", "paper_trading.db", "test.db", "audit_secrets.py"}

def run_audit():
    findings = []
    scanned_count = 0

    for root, dirs, files in os.walk("."):
        dirs[:] = [d for d in dirs if d not in EXCLUDE_DIRS]
        for file in files:
            if file in EXCLUDE_FILES or file.endswith((".pyc", ".pyo", ".db", ".sqlite", ".sqlite3", ".png", ".jpg", ".ico", ".pdf")):
                continue
            filepath = os.path.join(root, file)
            scanned_count += 1
            try:
                with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
                    content = f.read()
                    for name, p in PATTERNS:
                        matches = p.findall(content)
                        # Filter out known safe placeholders and test mocks
                        filtered_matches = [
                            m for m in matches 
                            if not any(token in str(m).lower() for token in ["your_", "mock_", "placeholder", "test_", "<your", "example"])
                        ]
                        if filtered_matches:
                            findings.append((filepath, name, filtered_matches[:2]))
            except Exception as e:
                pass

    print(f"Total files audited: {scanned_count}")
    print(f"Total potential secret findings: {len(findings)}")
    for path, name, matches in findings:
        sample = str(matches)[0:80]
        print(f"  [FLAGGED] {path} -> {name}: {sample}")

    # Also audit git commit history
    history_findings = []
    try:
        import subprocess
        log_diff = subprocess.check_output(["git", "log", "-p"], encoding="utf-8", errors="ignore")
        for name, p in PATTERNS:
            matches = p.findall(log_diff)
            filtered = [
                m for m in matches 
                if not any(token in str(m).lower() for token in ["your_", "mock_", "placeholder", "test_", "<your", "example"])
            ]
            if filtered:
                history_findings.append((name, len(filtered)))
    except Exception as e:
        print(f"Git history audit note: {e}")

    print(f"Total Git history secret findings: {len(history_findings)}")
    for name, count in history_findings:
        print(f"  [FLAGGED IN HISTORY] {name} ({count} occurrence(s))")

    return len(findings) == 0 and len(history_findings) == 0

if __name__ == "__main__":
    success = run_audit()
    exit(0 if success else 1)
