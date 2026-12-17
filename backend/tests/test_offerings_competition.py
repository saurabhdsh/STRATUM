"""Offerings mapping (Weave/KEEL/ArchIQ/QEVAL + Immersion Day) and competitor upper-hand briefing."""
import scenario


def test_seed_offerings_include_platforms_and_immersion(client, admin):
    rows = client.get("/api/v1/catalog/offerings", headers=admin).json()
    by_name = {r["name"]: r for r in rows}
    for name in ("Weave 2.0", "KEEL", "QEVAL", "ArchIQ", "Immersion Day"):
        assert name in by_name, name
        assert by_name[name]["approved"] is True
        if name != "Immersion Day":
            assert by_name[name]["matchable"] is True
            assert (by_name[name]["description"] or "").strip()
    assert by_name["Immersion Day"]["offering_type"] == "engagement_format"


def test_whitespace_maps_offerings_and_suggests_immersion(client, admin, account):
    aid = account["id"]
    scenario.build(client, admin, aid)
    res = client.post(f"/api/v1/accounts/{aid}/whitespace/discover", json={}, headers=admin).json()
    assert res["hypotheses_created"] >= 1
    assert res["offerings_matched"], "expected at least one TCS offering match"
    assert set(res["offerings_matched"]) & {"Weave 2.0", "KEEL", "QEVAL", "ArchIQ"}
    assert res["immersion_days_suggested"] >= 1
    items = client.get(f"/api/v1/accounts/{aid}/hypotheses", headers=admin).json()["items"]
    with_offering = [h for h in items if h.get("offerings")]
    assert with_offering
    detail = client.get(f"/api/v1/accounts/{aid}/hypotheses/{with_offering[0]['id']}", headers=admin).json()
    assert detail["offering_matches"]
    assert detail["engagement_recommendations"]
    assert any("Immersion" in r["format"] for r in detail["engagement_recommendations"])


def test_competitor_landscape_includes_upper_hands(client, admin, account):
    aid = account["id"]
    land = client.get(f"/api/v1/accounts/{aid}/competitors/landscape", headers=admin).json()
    assert land["key_competitors"]
    accenture = next(c for c in land["key_competitors"] if c["name"] == "Accenture")
    cognizant = next(c for c in land["key_competitors"] if c["name"] == "Cognizant")
    assert accenture["upper_hands"] and cognizant["upper_hands"]
    assert any("illustrative" in n.lower() or "upper hands" in n.lower() for n in land["notes"])
    scenario.build(client, admin, aid)
    land2 = client.get(f"/api/v1/accounts/{aid}/competitors/landscape", headers=admin).json()
    recorded = [c for c in land2["competitors"] if c["name"] == "Cognizant" and c["status"] == "data_recorded"]
    assert recorded
    detail = client.get(f"/api/v1/accounts/{aid}/hypotheses", headers=admin)
    # competitive context on a hypothesis after discovery
    client.post(f"/api/v1/accounts/{aid}/whitespace/discover", json={}, headers=admin)
    hy = client.get(f"/api/v1/accounts/{aid}/hypotheses", headers=admin).json()["items"][0]
    full = client.get(f"/api/v1/accounts/{aid}/hypotheses/{hy['id']}", headers=admin).json()
    assert full["competitive_context"]["key_competitors"]
    assert any(c["name"] in ("Accenture", "Cognizant", "Infosys") for c in full["competitive_context"]["key_competitors"])


def test_offering_coverage_endpoint(client, admin, account):
    aid = account["id"]
    scenario.build(client, admin, aid)
    client.post(f"/api/v1/accounts/{aid}/whitespace/discover", json={}, headers=admin)
    cov = client.get(f"/api/v1/accounts/{aid}/offerings/coverage", headers=admin).json()
    names = {o["name"] for o in cov["offerings"]}
    assert {"Weave 2.0", "KEEL", "QEVAL", "ArchIQ", "Immersion Day"} <= names
    assert any(o["total_hypotheses"] > 0 for o in cov["offerings"] if o["offering_type"] != "engagement_format")
