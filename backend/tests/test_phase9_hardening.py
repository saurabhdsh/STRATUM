"""Phase 9: production hardening (startup guards, headers, rate limits, guarded scripts, error hygiene)."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.core.config import DEV_JWT_SECRET, Settings

BACKEND = Path(__file__).resolve().parents[1]


def _prod(**kw) -> Settings:
    base = dict(environment="production", jwt_secret="x" * 48, cors_origins=["https://stratum.example.com"],
                database_url="postgresql+psycopg://db.internal:5432/stratum?sslmode=require")
    return Settings(**{**base, **kw})


def test_production_config_problems_detected():
    assert _prod().production_problems() == []
    assert any("JWT" in p for p in _prod(jwt_secret=DEV_JWT_SECRET).production_problems())
    assert any("JWT" in p for p in _prod(jwt_secret="sixteen-plus-chars").production_problems())
    with pytest.raises(Exception):
        Settings(jwt_secret="")
    assert any("CORS" in p for p in _prod(cors_origins=["http://localhost:3000"]).production_problems())
    assert any("sslmode" in p for p in _prod(database_url="postgresql+psycopg://localhost:5432/stratum").production_problems())
    assert any("PASSWORD" in p for p in _prod(bootstrap_admin_password="short-pass").production_problems())


def test_production_startup_refused_with_dev_secret(monkeypatch):
    import app.main as main
    monkeypatch.setattr(main, "get_settings", lambda: _prod(jwt_secret=DEV_JWT_SECRET))
    with pytest.raises(RuntimeError, match="Refusing to start in production"):
        main.create_app(start_worker=False)


def test_production_hides_api_docs_by_default(monkeypatch):
    import app.main as main
    monkeypatch.setattr(main, "get_settings", lambda: _prod())
    app = main.create_app(start_worker=False)
    assert app.openapi_url is None and app.docs_url is None


def test_security_headers(client):
    r = client.get("/api/v1/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["referrer-policy"] == "no-referrer"
    assert "default-src 'none'" in r.headers["content-security-policy"]
    assert r.headers.get("x-correlation-id")


def test_unhandled_errors_do_not_leak_internals():
    from fastapi.testclient import TestClient
    from app.main import create_app
    app = create_app(start_worker=False)

    @app.get("/api/v1/_boom_for_test")
    def boom():
        raise ValueError("secret internal detail /etc/passwd")

    with TestClient(app, raise_server_exceptions=False) as c:
        r = c.get("/api/v1/_boom_for_test")
    assert r.status_code == 500
    assert "secret internal detail" not in r.text
    assert r.json()["error"]["code"] == "internal_error" and r.json()["error"]["correlation_id"]


def test_agent_run_rate_limited(client, admin, account):
    from app.api.deps import limiter
    limiter.hits.clear()
    aid = account["id"]
    codes = [client.post(f"/api/v1/accounts/{aid}/agents/runs", json={"workflow": "reconcile_crm"}, headers=admin).status_code
             for _ in range(22)]
    assert codes[:20] == [202] * 20 and 429 in codes[20:]
    limiter.hits.clear()


def _run(script: str, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, f"scripts/{script}", *args], cwd=BACKEND, capture_output=True, text=True,
                          env={**os.environ, **(env or {})}, timeout=120)


def test_reset_script_refuses_unsafe_targets():
    r = _run("reset_db.py", "--database-url", "postgresql+psycopg://localhost:5432/stratum", "--yes")
    assert r.returncode == 2 and "Refusing" in r.stderr
    r = _run("reset_db.py", "--database-url", "postgresql+psycopg://localhost:5432/stratum_e2e", "--yes", env={"STRATUM_ENVIRONMENT": "production"})
    assert r.returncode == 2 and "production" in r.stderr
    r = _run("reset_db.py", "--database-url", "postgresql+psycopg://localhost:5432/stratum_e2e")
    assert r.returncode == 2 and "--yes" in r.stderr


def test_seed_script_requires_intent_and_refuses_production():
    r = _run("seed_demo.py", env={"STRATUM_ENVIRONMENT": "development"})
    assert r.returncode == 2 and "--yes" in r.stderr
    r = _run("seed_demo.py", "--yes", env={"STRATUM_ENVIRONMENT": "production"})
    assert r.returncode == 2 and "production" in r.stderr


def test_no_secrets_in_repository():
    """Tracked files must not contain provider API keys or private keys."""
    import re
    out = subprocess.run(["git", "ls-files"], cwd=BACKEND.parent, capture_output=True, text=True).stdout.split()
    pat = re.compile(r"(sk-[A-Za-z0-9_\-]{32,}|sk-ant-[A-Za-z0-9_\-]{20,}|AKIA[0-9A-Z]{16}|-----BEGIN (RSA |EC )?PRIVATE KEY-----)")
    hits = []
    for f in out:
        p = BACKEND.parent / f
        if p.suffix in {".png", ".jpg", ".xlsx", ".docx", ".pptx", ".pdf", ".zip"} or "package-lock" in f or not p.is_file():
            continue
        if pat.search(p.read_text(errors="ignore")):
            hits.append(f)
    assert hits == []
