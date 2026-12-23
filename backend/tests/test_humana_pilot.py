"""Humana reference pilot: taxonomy seed, labelled inputs, live workspace, no fabricated CRM."""


def test_humana_bootstrap_is_idempotent_and_does_not_fabricate_crm(client, admin):
    r = client.post("/api/v1/pilot/humana", headers=admin)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["name"] == "Humana"
    aid = body["account_id"]
    again = client.post("/api/v1/pilot/humana", headers=admin).json()
    assert again["account_id"] == aid
    assert again["created"] is False

    bus = client.get(f"/api/v1/accounts/{aid}/business-units", headers=admin).json()
    assert len(bus) == 21
    assert {b["name"] for b in bus} >= {"MA Individual", "Enterprise IT", "GBS / GCC"}

    summary = client.get(f"/api/v1/accounts/{aid}/pipeline/summary", headers=admin).json()
    assert summary["has_data"] is False
    assert summary["opportunity_count"] == 0
    assert summary["opportunity_practice_records"] == 0

    revenue = client.get(f"/api/v1/accounts/{aid}/presence/revenue", headers=admin).json()
    assert revenue["status"] == "unknown"

    metrics = client.get(f"/api/v1/accounts/{aid}/intelligence/financial-metrics", headers=admin).json()
    assert metrics
    assert all(m["classification"] == "illustrative" for m in metrics)


def test_workspace_separates_baseline_from_live_pipeline(client, admin):
    aid = client.post("/api/v1/pilot/humana", headers=admin).json()["account_id"]
    r = client.get(f"/api/v1/accounts/{aid}/reports/whitespace-pipeline", headers=admin)
    assert r.status_code == 200, r.text
    ws = r.json()
    assert [s["step"] for s in ws["inputs"]["framework"]] == [1, 2, 3, 4, 5]
    assert ws["stage3_pipeline"]["has_crm"] is False
    assert ws["inputs"]["crm_baseline"]["metrics"]["opportunity_practice_records"] == 321
    assert ws["inputs"]["crm_baseline"]["classification"] == "reference_baseline_not_production_data"
    assert ws["stage2_presence_spend"]["tcs_revenue"]["status"] == "unknown"
    assert all(m["classification"] == "illustrative" for m in ws["stage2_presence_spend"]["spend_metrics"])
    assert all(q["basis"] == "awaiting_crm" for q in ws["leadership_questions"])
    assert "unknown" in ws["leadership_questions"][0]["question"]
    assert ws["stage5_plan"]["illustrative_plans"]
    assert all(p["classification"] == "illustrative" for p in ws["stage5_plan"]["illustrative_plans"])
    assert ws["stage1_business_map"]["rows"][0]["name"] == "MA Individual"
    assert len(ws["inputs"]["cp_readiness"]["items"]) == 10


def test_humana_bootstrap_requires_create_permission(client, make_user, login, admin):
    make_user("viewer@synthetic.example.com", "viewer")
    h = login("viewer@synthetic.example.com")
    assert client.post("/api/v1/pilot/humana", headers=h).status_code == 403
    aid = client.post("/api/v1/pilot/humana", headers=admin).json()["account_id"]
    assert client.get(f"/api/v1/accounts/{aid}/reports/whitespace-pipeline", headers=h).status_code == 404
