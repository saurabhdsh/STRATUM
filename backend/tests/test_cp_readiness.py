"""CP/PMO readiness checklist on the executive dashboard contract."""


def test_cp_readiness_shape_and_categories(client, admin, account):
    aid = account["id"]
    r = client.get(f"/api/v1/accounts/{aid}/reports/cp-readiness", headers=admin)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["title"].startswith("What is pre-filled")
    assert "CP effort is limited" in body["subtitle"]
    assert len(body["items"]) == 10
    cats = {i["category"] for i in body["items"]}
    assert cats == {"pre_filled", "automated", "required"}
    keys = [i["key"] for i in body["items"]]
    assert keys == ["bu_rows", "research", "crm", "opp_bu", "rev_sp", "rev_bu_sp", "spend_comp", "scores", "pursuit", "calculated"]
    assert all(i["state"] in ("ready", "needs_action", "waiting", "withheld") for i in body["items"])
    assert "required_open" in body["summary"]
