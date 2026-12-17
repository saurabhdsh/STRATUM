"""Test harness: isolated PostgreSQL test database (STRATUM_TEST_DATABASE_URL), migrated with Alembic once per session,
truncated between tests. All fixtures are explicitly synthetic."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

TEST_DB = os.environ.get("STRATUM_TEST_DATABASE_URL", "postgresql+psycopg://localhost:5432/stratum_test")
os.environ["STRATUM_DATABASE_URL"] = TEST_DB
os.environ["STRATUM_ENVIRONMENT"] = "test"
os.environ["STRATUM_RUN_WORKER"] = "false"
os.environ.setdefault("STRATUM_STORAGE_DIR", str(Path(__file__).parent / ".storage"))
os.environ["STRATUM_LLM_DEFAULT_PROVIDER"] = ""  # never call real providers unless a live test opts in

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session", autouse=True)
def _migrated_db():
    from app.core.config import get_settings
    get_settings.cache_clear()
    env = {**os.environ, "STRATUM_ALEMBIC_URL": TEST_DB}
    subprocess.run([sys.executable, "-m", "alembic", "downgrade", "base"], cwd=BACKEND, env=env, check=True, capture_output=True)
    r = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    from app.core.db import configure_engine
    configure_engine(TEST_DB)
    yield


@pytest.fixture(autouse=True)
def _clean_db(_migrated_db):
    from app.core.db import SessionLocal, get_engine
    from app.models import Base
    from app.services.bootstrap import seed_reference_data
    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    with get_engine().begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    with SessionLocal() as db:
        seed_reference_data(db)
    from app.api.deps import limiter
    limiter.hits.clear()
    yield


@pytest.fixture
def db():
    from app.core.db import SessionLocal
    s = SessionLocal()
    yield s
    s.close()


@pytest.fixture
def client():
    from app.main import create_app
    with TestClient(create_app(start_worker=False)) as c:
        yield c


def _make_user(db, email, role, password="Synthetic-Passw0rd!"):
    from app.core.security import hash_password
    from app.models import User
    u = User(email=email, full_name=email.split("@")[0], role=role, password_hash=hash_password(password))
    db.add(u)
    db.commit()
    return u


@pytest.fixture
def make_user(db):
    return lambda email, role="account_member": _make_user(db, email, role)


@pytest.fixture
def login(client):
    def _login(email, password="Synthetic-Passw0rd!"):
        r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['access_token']}"}
    return _login


@pytest.fixture
def admin(make_user, login):
    make_user("admin@synthetic.example.com", "admin")
    return login("admin@synthetic.example.com")


@pytest.fixture
def account(client, admin):
    r = client.post("/api/v1/accounts", json={"name": "Synthetic Health Co", "industry": "Life Sciences and Healthcare",
                                               "sub_industry": "Payer", "is_synthetic": True}, headers=admin)
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
def grant(client, admin):
    def _grant(account_id, user_id, level="read", financial=True, restricted=False):
        r = client.put(f"/api/v1/accounts/{account_id}/permissions", headers=admin,
                       json={"user_id": user_id, "access_level": level, "financial_access": financial,
                             "restricted_document_access": restricted})
        assert r.status_code == 200, r.text
    return _grant
