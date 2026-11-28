"""NEXTRADE AI - HTTP API Integration & Live Smoke Test.

Spawns the real FastAPI uvicorn server in a separate process,
executes actual HTTP requests against all key endpoints,
verifies status codes, JSON responses, and paper-trading safety flags,
and safely terminates the server process.
"""

import subprocess
import sys
import time
import socket
import requests

def find_free_port() -> int:
    """Find an available TCP port for isolated integration testing."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]

SERVER_HOST = "127.0.0.1"
SERVER_PORT = find_free_port()
BASE_URL = f"http://{SERVER_HOST}:{SERVER_PORT}/api/v1"


def run_http_smoke_tests():
    print("=" * 60)
    print("NEXTRADE AI - HTTP INTEGRATION SMOKE TEST")
    print("=" * 60)

    # 1. Start uvicorn server in subprocess with DATA_PROVIDER=mock for fast deterministic testing
    # and dedicated ISOLATED TEMPORARY DATABASE to preserve primary data/paper_trading.db
    print("Starting FastAPI Uvicorn server with isolated temporary database...")
    import os
    import tempfile
    from pathlib import Path

    temp_dir = tempfile.gettempdir()
    temp_db_file = Path(temp_dir) / f"smoke_test_isolated_{int(time.time())}.db"
    test_env = os.environ.copy()
    test_env["DATA_PROVIDER"] = "mock"
    test_env["DATABASE_URL"] = f"sqlite:///{temp_db_file.as_posix()}"
    print(f"Isolated test database: {temp_db_file}")

    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            SERVER_HOST,
            "--port",
            str(SERVER_PORT),
            "--log-level",
            "warning",
        ],
        env=test_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    # Wait for server to bind with retry loop
    server_ready = False
    for attempt in range(25):
        if proc.poll() is not None:
            stderr_out = proc.stderr.read().decode(errors="ignore") if proc.stderr else ""
            stdout_out = proc.stdout.read().decode(errors="ignore") if proc.stdout else ""
            raise RuntimeError(f"Uvicorn server exited prematurely (code {proc.returncode}).\nStderr: {stderr_out}\nStdout: {stdout_out}")
        try:
            r = requests.get(f"{BASE_URL}/health", timeout=1.0)
            if r.status_code == 200:
                server_ready = True
                print(f"Uvicorn server ready on {SERVER_HOST}:{SERVER_PORT} (attempt {attempt+1})")
                break
        except Exception as e:
            if attempt == 0 or attempt % 5 == 0:
                print(f"[Wait attempt {attempt}] {e}")
            time.sleep(0.5)

    if not server_ready:
        if proc.poll() is None:
            proc.terminate()
            stdout_out, stderr_out = proc.communicate(timeout=3)
            print(f"Server stdout: {stdout_out.decode(errors='ignore')}")
            print(f"Server stderr: {stderr_out.decode(errors='ignore')}")
        raise RuntimeError("Uvicorn server failed to become ready within 12 seconds.")

    passed_tests = 0
    total_tests = 0

    try:
        # Test 1: Health endpoint
        total_tests += 1
        print("1. Probing GET /health ...", end=" ")
        r = requests.get(f"{BASE_URL}/health", timeout=10.0)
        assert r.status_code == 200
        data = r.json()
        assert data["status"] == "healthy"
        assert data["paper_trading_only"] is True
        print(f"PASS (Status: {r.status_code}, DB: {data['database_connected']})")
        passed_tests += 1

        # Test 2: Stock Universe endpoint
        total_tests += 1
        print("2. Probing GET /universe ...", end=" ")
        r = requests.get(f"{BASE_URL}/universe?category=NIFTY50", timeout=10.0)
        assert r.status_code == 200
        data = r.json()
        assert data["total"] == 50
        print(f"PASS (Total Stocks: {data['total']})")
        passed_tests += 1

        # Test 3: Market Data Quote
        total_tests += 1
        print("3. Probing GET /market-data/quote/RELIANCE.NS ...", end=" ")
        r = requests.get(f"{BASE_URL}/market-data/quote/RELIANCE.NS", timeout=10.0)
        assert r.status_code == 200
        quote = r.json()
        assert quote["latest_price"] > 0
        assert "disclaimer" in quote
        print(f"PASS (Price: ₹{quote['latest_price']:,.2f})")
        passed_tests += 1

        # Test 4: Technical Analysis
        total_tests += 1
        print("4. Probing GET /analysis/TCS.NS ...", end=" ")
        r = requests.get(f"{BASE_URL}/analysis/TCS.NS", timeout=10.0)
        assert r.status_code == 200
        ind = r.json()
        assert "rsi_14" in ind
        assert "macd" in ind
        print(f"PASS (RSI: {ind['rsi_14']:.1f}, Trend: {ind['trend_sentiment']})")
        passed_tests += 1

        # Test 5: AI Directional Prediction
        total_tests += 1
        print("5. Probing POST /predictions/predict ...", end=" ")
        r = requests.post(
            f"{BASE_URL}/predictions/predict",
            json={"symbol": "INFY.NS", "horizon_days": 5},
            timeout=10.0,
        )
        assert r.status_code == 200
        pred = r.json()
        assert pred["predicted_direction"] in ["UP", "DOWN", "SIDEWAYS"]
        assert pred["is_paper_only"] is True
        print(f"PASS (Predicted: {pred['predicted_direction']}, Conf: {pred['confidence_score']:.1%})")
        passed_tests += 1

        # Test 6: Quantitative Signal Generation
        total_tests += 1
        print("6. Probing GET /signals/HDFCBANK.NS ...", end=" ")
        r = requests.get(f"{BASE_URL}/signals/HDFCBANK.NS", timeout=3.0)
        assert r.status_code == 200
        sig = r.json()
        assert sig["signal_type"] in ["STRONG_BUY", "BUY", "HOLD", "SELL", "STRONG_SELL"]
        print(f"PASS (Signal: {sig['signal_type']}, R:R: 1:{sig['risk_reward_ratio']:.1f})")
        passed_tests += 1

        # Test 7: Virtual Portfolio Summary
        total_tests += 1
        print("7. Probing GET /portfolio ...", end=" ")
        r = requests.get(f"{BASE_URL}/portfolio", timeout=8.0)
        assert r.status_code == 200
        port = r.json()
        assert port["currency"] == "INR"
        assert port["is_paper"] is True
        print(f"PASS (Capital: ₹{port['current_portfolio_value']:,.2f}, Cash: ₹{port['cash_balance']:,.2f})")
        passed_tests += 1

        # Test 8: Submit Simulated Paper Order (BUY 1 TATASTEEL.NS at ~₹150, fits within ₹250 25% risk limit of ₹1000 portfolio)
        total_tests += 1
        print("8. Probing POST /orders (Simulated BUY) ...", end=" ")
        if port["cash_balance"] < 200.0:
            requests.post(f"{BASE_URL}/portfolio/reset", json={"initial_capital": 1000.0}, timeout=5.0)

        order_payload = {
            "symbol": "TATASTEEL.NS",
            "side": "BUY",
            "order_type": "MARKET",
            "quantity": 1,
            "client_order_id": f"SMOKE-ORD-{int(time.time())}",
        }
        r = requests.post(f"{BASE_URL}/orders", json=order_payload, timeout=8.0)
        assert r.status_code == 200
        order = r.json()
        if order["status"] != "FILLED":
            print(f"FAILED (Order Rejected: {order.get('rejection_reason')})")
        assert order["status"] == "FILLED"
        assert order["is_paper"] is True
        print(f"PASS (Order: {order['order_id']}, Status: {order['status']}, Price: ₹{order['execution_price']:,.2f})")
        passed_tests += 1

        # Test 9: Executed Trade History & Fee Breakdown
        total_tests += 1
        print("9. Probing GET /trades ...", end=" ")
        r = requests.get(f"{BASE_URL}/trades", timeout=8.0)
        assert r.status_code == 200
        trades = r.json()
        assert len(trades) >= 1
        t = trades[0]
        assert t["is_paper"] is True
        assert t["stt"] >= 0
        print(f"PASS (Executed Trade: {t['trade_id']}, Total Charges: ₹{t['total_charges']:,.2f})")
        passed_tests += 1

        # Test 10: Risk Management Controls
        total_tests += 1
        print("10. Probing GET /risk/settings ...", end=" ")
        r = requests.get(f"{BASE_URL}/risk/settings", timeout=8.0)
        assert r.status_code == 200
        risk = r.json()
        assert risk["emergency_stop_active"] is False
        print(f"PASS (Emergency Stop: {risk['emergency_stop_active']}, Max Trade%: {risk['max_capital_per_trade_percent']}%)")
        passed_tests += 1

        # Test 11: Market Session Awareness
        total_tests += 1
        print("11. Probing GET /market-data/session ...", end=" ")
        r = requests.get(f"{BASE_URL}/market-data/session", timeout=8.0)
        assert r.status_code == 200
        sess = r.json()
        assert sess["exchange"] == "NSE"
        assert "status" in sess
        print(f"PASS (Status: {sess['status']}, Timezone: {sess['timezone']})")
        passed_tests += 1

        # Test 12: Historical Backtesting Engine
        total_tests += 1
        print("12. Probing POST /backtest/run ...", end=" ")
        bt_payload = {
            "symbol": "RELIANCE.NS",
            "strategy": "RSI_MACD_MOMENTUM",
            "initial_capital": 100000.0,
            "period": "1y",
        }
        r = requests.post(f"{BASE_URL}/backtest/run", json=bt_payload, timeout=8.0)
        assert r.status_code == 200
        bt = r.json()
        assert bt["symbol"] == "RELIANCE.NS"
        assert "total_return_pct" in bt
        assert "sharpe_ratio" in bt
        print(f"PASS (Return: {bt['total_return_pct']:+.2f}%, Sharpe: {bt['sharpe_ratio']:.2f}, Trades: {bt['total_trades']})")
        passed_tests += 1

        # Test 13: Automated Paper Trading Status
        total_tests += 1
        print("13. Probing GET /automated-trading/status ...", end=" ")
        r = requests.get(f"{BASE_URL}/automated-trading/status", timeout=8.0)
        assert r.status_code == 200
        auto_st = r.json()
        assert "automated_mode_enabled" in auto_st
        assert auto_st["safety_mode"] == "STRICT_PAPER_TRADING_ONLY"
        print(f"PASS (Auto Enabled: {auto_st['automated_mode_enabled']}, Strategy: {auto_st['active_strategy']})")
        passed_tests += 1

        # Test 14: Automated Paper Trading Cycle Execution
        total_tests += 1
        print("14. Probing POST /automated-trading/run-cycle ...", end=" ")
        r = requests.post(
            f"{BASE_URL}/automated-trading/run-cycle",
            json={"symbols": ["RELIANCE.NS"], "force_run": True},
            timeout=8.0,
        )
        assert r.status_code == 200
        cycle = r.json()
        assert cycle["status"] == "COMPLETED"
        print(f"PASS (Status: {cycle['status']}, Orders Executed: {cycle['orders_executed']})")
        passed_tests += 1

        # Test 15: Signal History
        total_tests += 1
        print("15. Probing GET /signals/history ...", end=" ")
        r = requests.get(f"{BASE_URL}/signals/history?limit=10", timeout=8.0)
        assert r.status_code == 200
        sig_hist = r.json()
        assert isinstance(sig_hist, list)
        print(f"PASS (Retrieved {len(sig_hist)} persisted signals)")
        passed_tests += 1

        # Test 16: Extended Performance Analytics
        total_tests += 1
        print("16. Probing GET /performance/extended ...", end=" ")
        r = requests.get(f"{BASE_URL}/performance/extended", timeout=8.0)
        assert r.status_code == 200
        perf = r.json()
        assert "financial_summary" in perf
        assert "risk_adjusted_metrics" in perf
        print(f"PASS (Profit Factor: {perf['risk_adjusted_metrics']['profit_factor']}, Sample Sufficient: {perf['is_sample_sufficient']})")
        passed_tests += 1

        # Test 17: Strategy Comparison
        total_tests += 1
        print("17. Probing GET /performance/strategy-comparison ...", end=" ")
        r = requests.get(f"{BASE_URL}/performance/strategy-comparison?symbol=RELIANCE.NS&period=1y", timeout=8.0)
        assert r.status_code == 200
        comp = r.json()
        assert comp["strategies_evaluated"] == 4
        print(f"PASS (Strategies Benchmarked: {comp['strategies_evaluated']})")
        passed_tests += 1

        # Test 18: Daily Monitoring Report
        total_tests += 1
        print("18. Probing GET /performance/daily-report ...", end=" ")
        r = requests.get(f"{BASE_URL}/performance/daily-report", timeout=8.0)
        assert r.status_code == 200
        drep = r.json()
        assert "market_session" in drep
        assert "daily_trading_activity" in drep
        print(f"PASS (Date: {drep['report_date']}, Feed: {drep['market_session']['feed_provenance'][:25]}...)")
        passed_tests += 1

        # Test 19: Market Feed Health Diagnostics
        total_tests += 1
        print("19. Probing GET /market-data/feed-health ...", end=" ")
        r = requests.get(f"{BASE_URL}/market-data/feed-health", timeout=8.0)
        assert r.status_code == 200
        fh = r.json()
        assert "provider_name" in fh
        assert "feed_type" in fh
        print(f"PASS (Provider: {fh['provider_name']}, Feed: {fh['feed_type']}, Status: {fh['status']})")
        passed_tests += 1

        # Test 20: Real-Market Observation Status Telemetry
        total_tests += 1
        print("20. Probing GET /performance/observation-status ...", end=" ")
        r = requests.get(f"{BASE_URL}/performance/observation-status", timeout=8.0)
        assert r.status_code == 200
        obs = r.json()
        assert "observation_window" in obs
        assert "safety_and_compliance" in obs
        assert obs["safety_and_compliance"]["live_broker_connected"] is False
        print(f"PASS (Window: {obs['observation_window']['status']}, Signals: {obs['signal_audit']['total_signals_logged']})")
        passed_tests += 1

        # Test 21: Phase 7 Observation Progress & Expectancy
        total_tests += 1
        print("21. Probing GET /observation/progress ...", end=" ")
        r = requests.get(f"{BASE_URL}/observation/progress", timeout=8.0)
        assert r.status_code == 200
        prog = r.json()
        assert prog["target_trading_days"] == 20
        assert "expectancy_metrics" in prog
        assert "signal_statistics" in prog
        print(f"PASS (Days: {prog['valid_observation_days']}/20, Win Rate: {prog['expectancy_metrics']['win_rate_percent']}%)")
        passed_tests += 1

        # Test 22: Record Observation Snapshot Today
        total_tests += 1
        print("22. Probing POST /observation/snapshot-today ...", end=" ")
        r = requests.post(f"{BASE_URL}/observation/snapshot-today", timeout=8.0)
        assert r.status_code == 200
        snap = r.json()
        assert "snapshot_date" in snap
        assert "trading_day_number" in snap
        print(f"PASS (Snapshot Date: {snap['snapshot_date']}, Provider: {snap['feed_provider']})")
        passed_tests += 1

        # Test 23: Retrieve Historical Snapshots
        total_tests += 1
        print("23. Probing GET /observation/snapshots ...", end=" ")
        r = requests.get(f"{BASE_URL}/observation/snapshots?limit=5", timeout=8.0)
        assert r.status_code == 200
        snaps = r.json()
        assert isinstance(snaps, list)
        assert len(snaps) >= 1
        print(f"PASS (Retrieved {len(snaps)} snapshots)")
        passed_tests += 1

        # Test 24: Conservative Signal Outcomes Evaluation
        total_tests += 1
        print("24. Probing POST /observation/evaluate-outcomes ...", end=" ")
        r = requests.post(f"{BASE_URL}/observation/evaluate-outcomes", timeout=8.0)
        assert r.status_code == 200
        eval_res = r.json()
        assert "evaluated_signals_count" in eval_res
        assert "ambiguous_count" in eval_res
        print(f"PASS (Evaluated: {eval_res['evaluated_signals_count']}, Ambiguous: {eval_res['ambiguous_count']})")
        passed_tests += 1

    finally:
        print("Terminating server process...")
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except Exception:
            proc.kill()
        print("Server process stopped cleanly.")

        # Clean up isolated temporary test database
        for ext in ["", "-wal", "-shm"]:
            f = Path(f"{temp_db_file}{ext}")
            try:
                if f.exists():
                    f.unlink()
            except Exception:
                pass
        print(f"Isolated test database ({temp_db_file.name}) cleaned up.")

    print("=" * 60)
    print(f"HTTP INTEGRATION RESULTS: {passed_tests}/{total_tests} ENDPOINTS PASSED")
    print("=" * 60)
    return passed_tests == total_tests


if __name__ == "__main__":
    success = run_http_smoke_tests()
    sys.exit(0 if success else 1)
