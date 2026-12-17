"""Phase 1: foundation - health, auth, RBAC, account segregation, audit."""
from sqlalchemy import select


def test_health_and_ready(client):
    assert client.get("/api/v1/health").json()["status"] == "ok"
    r = client.get("/api/v1/health/ready").json()
    assert r["checks"]["database"] == "ok"
    assert r["checks"]["pgvector"] == "ok"
    assert r["checks"]["llm_provider"] == "unconfigured"


def test_openapi_available(client):
    spec = client.get("/api/v1/openapi.json").json()
    assert spec["info"]["title"] == "STRATUM AI API"
    assert "/api/v1/auth/login" in spec["paths"]


def test_login_success_and_failure(client, make_user):
    make_user("u@synthetic.example.com")
    assert client.post("/api/v1/auth/login", json={"email": "u@synthetic.example.com", "password": "wrong"}).status_code == 401
    r = client.post("/api/v1/auth/login", json={"email": "U@synthetic.example.com", "password": "Synthetic-Passw0rd!"})
    assert r.status_code == 200 and r.json()["token_type"] == "bearer"


def test_unauthenticated_and_bad_token(client):
    assert client.get("/api/v1/accounts").status_code == 401
    r = client.get("/api/v1/accounts", headers={"Authorization": "Bearer nope"})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "unauthorized"
    assert "x-correlation-id" in r.headers


def test_login_rate_limited(client, make_user):
    make_user("r@synthetic.example.com")
    codes = [client.post("/api/v1/auth/login", json={"email": "r@synthetic.example.com", "password": "x"}).status_code for _ in range(25)]
    assert 429 in codes


def test_account_segregation(client, admin, make_user, login, grant):
    a1 = client.post("/api/v1/accounts", json={"name": "Synthetic A", "is_synthetic": True}, headers=admin).json()
    a2 = client.post("/api/v1/accounts", json={"name": "Synthetic B", "is_synthetic": True}, headers=admin).json()
    u = make_user("member@synthetic.example.com")
    h = login("member@synthetic.example.com")
    grant(a1["id"], u.id, "read")
    ids = [a["id"] for a in client.get("/api/v1/accounts", headers=h).json()]
    assert ids == [a1["id"]]
    assert client.get(f"/api/v1/accounts/{a2['id']}", headers=h).status_code == 404  # no existence leak
    assert client.get(f"/api/v1/accounts/{a2['id']}/business-units", headers=h).status_code == 404
    # read-only cannot write
    r = client.post(f"/api/v1/accounts/{a1['id']}/business-units", json={"name": "X"}, headers=h)
    assert r.status_code == 403


def test_non_admin_cannot_create_accounts_or_users(client, make_user, login):
    make_user("m@synthetic.example.com")
    h = login("m@synthetic.example.com")
    assert client.post("/api/v1/accounts", json={"name": "Nope"}, headers=h).status_code == 403
    assert client.post("/api/v1/users", json={"email": "x@synthetic.example.com", "role": "viewer", "password": "abcdefghijk"}, headers=h).status_code == 403


def test_account_leader_can_create_customer_accounts_and_gets_auto_grant(client, make_user, login):
    """Admins and account leaders can create real customer accounts (Humana, Pfizer, …). Creator gets lead access."""
    make_user("leader@synthetic.example.com", role="account_leader")
    h = login("leader@synthetic.example.com")
    r = client.post("/api/v1/accounts", json={
        "name": "Humana", "industry": "Life Sciences and Healthcare", "sub_industry": "payer",
        "reporting_currency": "USD", "is_synthetic": False, "description": "Customer account"}, headers=h)
    assert r.status_code == 201, r.text
    aid = r.json()["id"]
    names = [a["name"] for a in client.get("/api/v1/accounts", headers=h).json()]
    assert "Humana" in names
    perms = client.get(f"/api/v1/accounts/{aid}/permissions", headers=h).json()
    assert any(p["access_level"] == "lead" and p["financial_access"] for p in perms)
    # duplicate name rejected
    assert client.post("/api/v1/accounts", json={"name": "humana"}, headers=h).status_code == 409


def test_business_units_crud_and_audit(client, admin, account, db):
    from app.models import AuditLog
    aid = account["id"]
    r = client.post(f"/api/v1/accounts/{aid}/business-units", json={"name": "Claims", "aliases": ["Claims Ops"]}, headers=admin)
    assert r.status_code == 201
    assert client.post(f"/api/v1/accounts/{aid}/business-units", json={"name": "claims"}, headers=admin).status_code == 409
    bus = client.get(f"/api/v1/accounts/{aid}/business-units", headers=admin).json()
    assert [b["name"] for b in bus] == ["Claims"]
    actions = set(db.scalars(select(AuditLog.action)))
    assert {"account.create", "business_unit.create", "auth.login"} <= actions


def test_validation_error_envelope(client, admin):
    r = client.post("/api/v1/accounts", json={"name": ""}, headers=admin)
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"


def test_reference_data_seeded(db):
    from app.models import Capability, OntologyRelationship, ScoringPolicy, ServicePractice, StageMapping
    assert db.scalar(select(ServicePractice).limit(1)) is not None
    caps = list(db.scalars(select(Capability)))
    assert caps and all(c.classification == "illustrative" for c in caps)
    pol = db.scalar(select(ScoringPolicy).where(ScoringPolicy.is_active.is_(True)))
    assert sum(pol.weights.values()) == 100
    assert db.scalar(select(StageMapping).where(StageMapping.raw_stage == "qualified")).qualification_state == "qualified"
    assert db.scalar(select(OntologyRelationship).where(OntologyRelationship.edge_type == "CONVERTED_TO"))
