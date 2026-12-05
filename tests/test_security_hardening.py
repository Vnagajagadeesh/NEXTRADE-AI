"""Security headers and production OpenAPI gating tests for NEXTRADE-AI."""
import importlib
from fastapi.testclient import TestClient


def test_security_headers_and_no_store_on_api():
    from app.main import app

    with TestClient(app) as client:
        r_root = client.get("/")
        assert r_root.status_code == 200
        assert r_root.headers.get("X-Content-Type-Options") == "nosniff"
        assert r_root.headers.get("X-Frame-Options") == "DENY"

        r_health = client.get("/api/v1/health")
        assert r_health.status_code == 200
        assert r_health.headers.get("Cache-Control") == "no-store"


def test_openapi_disabled_in_production(monkeypatch):
    import app.config as cfg_mod
    import app.main as main_mod

    monkeypatch.setenv("ENVIRONMENT", "production")
    cfg_mod.settings = cfg_mod.Settings(_env_file=None)
    reloaded = importlib.reload(main_mod)
    try:
        assert reloaded.app.docs_url is None
        assert reloaded.app.redoc_url is None
        assert reloaded.app.openapi_url is None
    finally:
        monkeypatch.delenv("ENVIRONMENT", raising=False)
        cfg_mod.settings = cfg_mod.Settings(_env_file=None)
        importlib.reload(main_mod)
