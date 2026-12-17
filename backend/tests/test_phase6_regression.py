"""Phase 6: backend validation - cross-cutting regression scenarios (permissions everywhere, exports, KPIs, admin, schedules)."""
import io
import json

from openpyxl import load_workbook

import scenario
from synthetic import build_crm_workbook

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def setup_account(client, h, aid, crm=True):
    s = scenario.build(client, h, aid)
    if crm:
        up = client.post(f"/api/v1/accounts/{aid}/ingestion/uploads", files={"file": ("crm.xlsx", build_crm_workbook(), XLSX)},
                         data={"snapshot_date": "2026-11-27", "is_synthetic": "true"}, headers=h).json()
        assert client.post(f"/api/v1/accounts/{aid}/ingestion/jobs/{up['id']}/commit", headers=h).status_code == 200
    client.post(f"/api/v1/accounts/{aid}/whitespace/discover", json={}, headers=h)
    client.post(f"/api/v1/accounts/{aid}/scores/recompute", headers=h)
    client.post(f"/api/v1/accounts/{aid}/knowledge/graph/sync", headers=h)
    return s


def test_kpis_keep_pipeline_and_hypotheses_separate(client, admin, account, make_user, login, grant):
    aid = account["id"]
    setup_account(client, admin, aid)
    k = client.get(f"/api/v1/accounts/{aid}/reports/kpis", headers=admin).json()
    assert k["verified_crm_pipeline"]["has_data"] is True and k["hypotheses"]["total"] >= 1
    assert k["conversion"]["hypothesis_to_pursuit"]["numerator"] == 0 and k["conversion"]["pursuit_to_crm"]["value"] is None  # no denominator
    assert "not proof" in k["pipeline_linked_to_ai_supported_pursuits"]["attribution"]
    u = make_user("nofin@synthetic.example.com")
    grant(aid, u.id, "read", financial=False)
    k2 = client.get(f"/api/v1/accounts/{aid}/reports/kpis", headers=login("nofin@synthetic.example.com")).json()
    assert k2["verified_crm_pipeline"]["withheld"] is True


def test_exports_enforce_permissions_and_labels(client, admin, account, make_user, login, grant):
    aid = account["id"]
    setup_account(client, admin, aid)
    hid = client.get(f"/api/v1/accounts/{aid}/hypotheses", headers=admin).json()["items"][0]["id"]
    client.patch(f"/api/v1/accounts/{aid}/hypotheses/{hid}", json={"value_low": 1000000, "value_high": 2000000, "value_currency": "USD",
                                                                    "value_period": "annual", "value_method": "synthetic benchmark",
                                                                    "value_classification": "estimated"}, headers=admin)
    j = client.get(f"/api/v1/accounts/{aid}/reports/hypotheses.json", headers=admin)
    assert j.status_code == 200 and "not CRM pipeline" in j.json()["classification"]
    assert any(i["value"].get("low") == "1000000.00" for i in j.json()["items"])
    u = make_user("nofin2@synthetic.example.com", "viewer")
    grant(aid, u.id, "read", financial=False)
    vh = login("nofin2@synthetic.example.com")
    x = client.get(f"/api/v1/accounts/{aid}/reports/hypotheses.xlsx", headers=vh)
    assert x.status_code == 200
    ws = load_workbook(io.BytesIO(x.content)).active
    assert "NOT CRM pipeline" in ws["A1"].value
    hdr = [c.value for c in ws[2]]
    lows = [r[hdr.index("value_low")] for r in ws.iter_rows(min_row=3, values_only=True)]
    assert all(v is None for v in lows)  # financial values withheld from export
    outsider = make_user("out3@synthetic.example.com", "analyst")
    oh = login("out3@synthetic.example.com")
    assert client.get(f"/api/v1/accounts/{aid}/reports/hypotheses.json", headers=oh).status_code == 404
    assert client.get(f"/api/v1/accounts/{aid}/reports/briefs/{hid}.md", headers=oh).status_code == 404
    _ = outsider


def test_brief_retains_evidence_assumptions_and_status(client, admin, account):
    aid = account["id"]
    setup_account(client, admin, aid, crm=False)
    items = client.get(f"/api/v1/accounts/{aid}/hypotheses", headers=admin).json()["items"]
    hid = next(i["id"] for i in items if i["evidence_count"])
    md = client.get(f"/api/v1/accounts/{aid}/reports/briefs/{hid}.md", headers=admin).text
    assert "Not CRM pipeline" in md and "Validation status" in md and "## Evidence" in md and "evidence " in md
    assert "Unknown - no defensible estimate" in md and "Not a win probability" in md
    for fmt in ("docx", "pptx", "json"):
        r = client.get(f"/api/v1/accounts/{aid}/reports/briefs/{hid}.{fmt}", headers=admin)
        assert r.status_code == 200 and len(r.content) > 500
    assert client.get(f"/api/v1/accounts/{aid}/reports/briefs/{hid}.exe", headers=admin).status_code == 422


def test_cross_account_isolation_everywhere(client, admin, account, make_user, login, grant):
    aid = account["id"]
    setup_account(client, admin, aid)
    run = client.post(f"/api/v1/accounts/{aid}/agents/runs", json={"workflow": "reconcile_crm"}, headers=admin).json()
    other = client.post("/api/v1/accounts", json={"name": "Synthetic Isolated Co", "is_synthetic": True}, headers=admin).json()
    u = make_user("iso@synthetic.example.com", "account_leader")
    grant(other["id"], u.id, "lead")
    h = login("iso@synthetic.example.com")
    for path in ["pipeline/summary", "pipeline/matrix", "presence/coverage", "knowledge/graph", "knowledge/context", "search?q=claims",
                 "hypotheses", "whitespace/candidates", "plans", "reports/kpis", f"agents/runs/{run['id']}", "agents/runs", "evidence",
                 "documents", "intelligence/priorities"]:
        r = client.get(f"/api/v1/accounts/{aid}/{path}", headers=h)
        assert r.status_code == 404, (path, r.status_code)
    # own account sees nothing from the other one
    assert client.get(f"/api/v1/accounts/{other['id']}/hypotheses", headers=h).json()["total"] == 0
    assert client.get(f"/api/v1/accounts/{other['id']}/search", params={"q": "claims"}, headers=h).json()["results"] == []
    assert client.get(f"/api/v1/accounts/{other['id']}/agents/runs/{run['id']}", headers=h).status_code == 404
    assert client.post(f"/api/v1/accounts/{aid}/agents/runs", json={"workflow": "reconcile_crm"}, headers=h).status_code == 404
    accts = client.get("/api/v1/accounts", headers=h).json()
    assert [a["id"] for a in (accts["items"] if isinstance(accts, dict) else accts)] == [other["id"]]


def test_restricted_evidence_not_leaked_in_brief(client, admin, account, make_user, login, grant):
    aid = account["id"]
    s = setup_account(client, admin, aid, crm=False)
    doc = client.post(f"/api/v1/accounts/{aid}/documents", files={"file": ("secret.docx", __import__("synthetic").build_docx(
        ["Restricted synthetic note: renewal of claims outsourcing contract under negotiation."]), scenario.DOCX)},
                      data={"is_synthetic": "true", "access_scope": "restricted"}, headers=admin).json()
    p = client.get(f"/api/v1/accounts/{aid}/documents/{doc['id']}/passages", headers=admin).json()[0]
    ev = client.post(f"/api/v1/accounts/{aid}/evidence", json={"source_type": "internal", "source_name": "Restricted note", "passage_id": p["id"],
                                                               "assertion": "renewal", "classification": "source_backed"}, headers=admin).json()
    hid = client.get(f"/api/v1/accounts/{aid}/hypotheses", headers=admin).json()["items"][0]["id"]
    client.patch(f"/api/v1/accounts/{aid}/hypotheses/{hid}", json={"supporting_evidence_ids": [*s["evidence"], ev["id"]]}, headers=admin)
    assert "Restricted synthetic note" in client.get(f"/api/v1/accounts/{aid}/reports/briefs/{hid}.md", headers=admin).text
    u = make_user("norestrict@synthetic.example.com")
    grant(aid, u.id, "read", restricted=False)
    md = client.get(f"/api/v1/accounts/{aid}/reports/briefs/{hid}.md", headers=login("norestrict@synthetic.example.com")).text
    assert "Restricted synthetic note" not in md and "renewal" not in md.lower()


def test_admin_governance_endpoints(client, admin, account, make_user, login, monkeypatch):
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "openai_api_key", "sk-synthetic-secret-value-123456")
    r = client.get("/api/v1/admin/integrations", headers=admin).json()
    openai = next(i for i in r["integrations"] if i["name"] == "openai")
    assert openai["state"] == "credentials_present" and "secret-value" not in json.dumps(r)
    assert next(i for i in r["integrations"] if i["name"] == "malware_scan")["state"] == "not_configured"
    assert next(i for i in r["integrations"] if i["name"] == "weave")["state"] == "not_configured"
    t = client.post("/api/v1/admin/integrations/weave/test", headers=admin).json()
    assert t["status"] == "not_testable"
    make_user("nonadmin@synthetic.example.com", "account_leader")
    nh = login("nonadmin@synthetic.example.com")
    for path in ("integrations", "audit", "stage-mappings", "validation-templates", "schedules"):
        assert client.get(f"/api/v1/admin/{path}", headers=nh).status_code == 403
    assert client.post("/api/v1/admin/stage-mappings", json={"raw_stage": "x", "normalized_stage": "bogus", "qualification_state": "qualified"},
                       headers=admin).status_code == 422
    sm = client.post("/api/v1/admin/stage-mappings", json={"raw_stage": "Solutioning", "normalized_stage": "proposal",
                                                           "qualification_state": "unqualified"}, headers=admin)
    assert sm.status_code == 201
    t1 = client.post("/api/v1/admin/validation-templates", json={"name": "payer-short", "scope": {"account_id": account["id"]},
                                                                 "questions": [{"key": "problem_confirmed", "text": "Problem confirmed?"}]}, headers=admin)
    assert t1.status_code == 201 and t1.json()["version"] == 1
    log = client.get("/api/v1/admin/audit", params={"action": "validation_template"}, headers=admin).json()
    assert log and log[0]["actor_id"]


def test_account_specific_validation_template_applies(client, admin, account):
    aid = account["id"]
    setup_account(client, admin, aid, crm=False)
    client.post("/api/v1/admin/validation-templates", json={"name": "acct", "scope": {"account_id": aid},
                                                            "questions": [{"key": "problem_confirmed", "text": "Problem confirmed?"}]}, headers=admin)
    hid = client.get(f"/api/v1/accounts/{aid}/hypotheses", headers=admin).json()["items"][0]["id"]
    tpl = client.get(f"/api/v1/accounts/{aid}/hypotheses/{hid}/validation-template", headers=admin).json()
    assert tpl["name"] == "acct" and len(tpl["questions"]) == 1


def test_schedule_runs_with_current_grant(client, admin, account, db):
    aid = account["id"]
    setup_account(client, admin, aid, crm=False)
    s = client.post("/api/v1/admin/schedules", json={"account_id": aid, "workflow": "reconcile_crm", "interval_minutes": 60}, headers=admin)
    assert s.status_code == 201
    assert client.post("/api/v1/admin/schedules", json={"account_id": aid, "workflow": "reconcile_crm", "interval_minutes": 1},
                       headers=admin).status_code == 422
    from app.services.worker import enqueue_due_schedules, run_one
    assert enqueue_due_schedules(db) == 1
    assert enqueue_due_schedules(db) == 0  # not due again
    while run_one(db):
        pass
    runs = client.get(f"/api/v1/accounts/{aid}/agents/runs", headers=admin).json()
    assert runs and runs[0]["workflow"] == "reconcile_crm" and runs[0]["status"] == "awaiting_review"


def test_audit_trail_for_lifecycle_and_exports(client, admin, account):
    aid = account["id"]
    setup_account(client, admin, aid, crm=False)
    hid = client.get(f"/api/v1/accounts/{aid}/hypotheses", headers=admin).json()["items"][0]["id"]
    client.post(f"/api/v1/accounts/{aid}/hypotheses/{hid}/transition", json={"to_state": "rejected", "comment": "synthetic"}, headers=admin)
    client.get(f"/api/v1/accounts/{aid}/reports/hypotheses.json", headers=admin)
    acts = {a["action"] for a in client.get("/api/v1/admin/audit", params={"account_id": aid}, headers=admin).json()}
    assert {"lifecycle.transition", "export.hypotheses_json", "whitespace.discover"} <= acts
