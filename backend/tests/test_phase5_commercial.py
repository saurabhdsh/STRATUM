"""Phase 5: whitespace discovery, matching, scoring, lifecycle governance, leadership validation, 30-45-60 plans."""
from synthetic import build_crm_workbook

import scenario

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def discover(client, h, aid, **body):
    r = client.post(f"/api/v1/accounts/{aid}/whitespace/discover", json=body, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def hyps(client, h, aid, **params):
    return client.get(f"/api/v1/accounts/{aid}/hypotheses", params=params, headers=h).json()["items"]


def test_blank_cells_are_not_whitespace(client, admin, account):
    aid = account["id"]
    scenario.build(client, admin, aid, demand=False)  # BUs + presence, but no demand evidence
    res = discover(client, admin, aid)
    assert res["candidates_created"] == 0 and res["hypotheses_created"] == 0


def test_unknown_coverage_routes_to_validation(client, admin, account):
    aid = account["id"]
    scenario.build(client, admin, aid, presence=False)
    res = discover(client, admin, aid)
    cands = client.get(f"/api/v1/accounts/{aid}/whitespace/candidates", headers=admin).json()
    classes = {c["whitespace_class"] for c in cands}
    assert "unknown_coverage" in classes
    assert not classes & {"presence", "capability", "expansion"}  # never confirmed whitespace without presence data
    unk = [c for c in cands if c["whitespace_class"] == "unknown_coverage"]
    assert all(c["status"] == "needs_validation" and c["requires_validation"] for c in unk)
    assert res["coverage_checks"] == {"presence_data": False, "crm_data": False}
    for hy in hyps(client, admin, aid):
        assert hy["tcs_presence"] == "unknown"


def test_discovery_is_evidence_grounded_and_idempotent(client, admin, account):
    aid = account["id"]
    s = scenario.build(client, admin, aid)
    r1 = discover(client, admin, aid)
    assert r1["hypotheses_created"] >= 1 and "capability" in r1["by_class"]
    items = hyps(client, admin, aid)
    claims = [x for x in items if x["business_unit"]["name"] == "Claims"]
    assert claims and all(x["record_type"] == "opportunity_hypothesis" and x["label"].startswith("AI hypothesis") for x in claims)
    detail = client.get(f"/api/v1/accounts/{aid}/hypotheses/{claims[0]['id']}", headers=admin).json()
    assert detail["supporting_evidence_ids"] == s["evidence"] and detail["capabilities"]
    assert detail["value"]["classification"] == "unknown"  # never invents valuations
    assert detail["transitions"][0]["actor_type"] == "agent" and detail["lifecycle_state"] == "hypothesis_generated"
    # repeated research -> no duplicates
    r2 = discover(client, admin, aid)
    assert r2["candidates_created"] == 0 and r2["hypotheses_created"] == 0
    assert len(hyps(client, admin, aid)) == len(items)


def test_hypotheses_never_mix_with_crm_pipeline(client, admin, account):
    aid = account["id"]
    scenario.build(client, admin, aid)
    up = client.post(f"/api/v1/accounts/{aid}/ingestion/uploads", files={"file": ("crm.xlsx", build_crm_workbook(), XLSX)},
                     data={"snapshot_date": "2026-11-27", "is_synthetic": "true"}, headers=admin).json()
    assert client.post(f"/api/v1/accounts/{aid}/ingestion/jobs/{up['id']}/commit", headers=admin).status_code == 200
    before = client.get(f"/api/v1/accounts/{aid}/pipeline/summary", headers=admin).json()
    res = discover(client, admin, aid)
    after = client.get(f"/api/v1/accounts/{aid}/pipeline/summary", headers=admin).json()
    assert before["qualified"] == after["qualified"] and before["unqualified"] == after["unqualified"]
    assert res["coverage_checks"]["crm_data"] is True
    assert "conversion" in res["by_class"] or "pipeline" in res["by_class"]


def test_scoring_unknown_is_not_zero_and_reproducible(client, admin, account):
    aid = account["id"]
    scenario.build(client, admin, aid)
    discover(client, admin, aid)
    h = hyps(client, admin, aid)[0]
    s1 = client.post(f"/api/v1/accounts/{aid}/hypotheses/{h['id']}/score", headers=admin).json()
    assert s1["factors"]["commercial_value"]["score"] is None  # unknown value excluded, not zero
    assert s1["scoring_coverage"] < 1 and s1["status"] == "provisional"
    assert s1["evidence_confidence"] is not None and s1["effective_priority"] == round(s1["commercial_attractiveness"] * s1["evidence_confidence"] / 100, 2)
    assert "not a calibrated win probability" in s1["note"]
    s2 = client.post(f"/api/v1/accounts/{aid}/hypotheses/{h['id']}/score", headers=admin).json()
    assert s2["id"] == s1["id"]  # same inputs -> same score version
    # a defensible estimate changes the value factor and creates a new score version
    r = client.patch(f"/api/v1/accounts/{aid}/hypotheses/{h['id']}", json={"value_low": 2000000, "value_high": 4000000, "value_currency": "USD",
                                                                            "value_period": "3 years TCV", "value_method": "Benchmark x addressable volume (synthetic)",
                                                                            "value_classification": "estimated"}, headers=admin)
    assert r.status_code == 200
    s3 = client.post(f"/api/v1/accounts/{aid}/hypotheses/{h['id']}/score", headers=admin).json()
    assert s3["id"] != s1["id"] and s3["factors"]["commercial_value"]["score"] is not None
    hist = client.get(f"/api/v1/accounts/{aid}/hypotheses/{h['id']}/scores", headers=admin).json()
    assert [x["is_current"] for x in hist] == [False, True]


def test_incomplete_score_without_required_inputs(client, admin, account):
    aid = account["id"]
    s = scenario.build(client, admin, aid, evidence=False, presence=False)
    r = client.post(f"/api/v1/accounts/{aid}/hypotheses", json={"title": "Manual idea", "business_problem": "Unclear need",
                                                                 "business_unit_id": s["bus"]["Pharmacy Services"]}, headers=admin).json()
    sc = client.post(f"/api/v1/accounts/{aid}/hypotheses/{r['id']}/score", headers=admin).json()
    assert sc["status"] == "incomplete" and sc["effective_priority"] is None
    assert set(sc["factors"]["_meta"]["missing_required"]) >= {"demand", "strategic_alignment", "right_to_win"}
    inc = client.get(f"/api/v1/accounts/{aid}/hypotheses", params={"view": "incomplete"}, headers=admin).json()["items"]
    assert any(x["id"] == r["id"] for x in inc)


def test_unsupported_valuations_rejected(client, admin, account):
    aid = account["id"]
    scenario.build(client, admin, aid)
    discover(client, admin, aid)
    h = hyps(client, admin, aid)[0]
    r = client.patch(f"/api/v1/accounts/{aid}/hypotheses/{h['id']}", json={"value_low": 1, "value_high": 2, "value_classification": "actual",
                                                                            "value_method": "x", "value_currency": "USD", "value_period": "1y"}, headers=admin)
    assert r.status_code == 422
    r = client.patch(f"/api/v1/accounts/{aid}/hypotheses/{h['id']}", json={"value_low": 1, "value_high": 2}, headers=admin)
    assert r.json()["error"]["code"] == "estimate_incomplete"


def _advance(client, h, aid, hid, to, comment=None):
    return client.post(f"/api/v1/accounts/{aid}/hypotheses/{hid}/transition", json={"to_state": to, "comment": comment}, headers=h)


ANSWERS = [{"key": k, "answer": "yes"} for k in ("problem_confirmed", "strategically_relevant", "bu_mapping_correct", "presence_understood",
                                                  "capability_appropriate", "sponsor_credible", "value_defensible", "competition_understood",
                                                  "strategy_viable", "crm_ready")]


def test_lifecycle_gates_and_qualification(client, admin, account, make_user, login, grant):
    aid = account["id"]
    scenario.build(client, admin, aid)
    up = client.post(f"/api/v1/accounts/{aid}/ingestion/uploads", files={"file": ("crm.xlsx", build_crm_workbook(), XLSX)},
                     data={"snapshot_date": "2026-11-27", "is_synthetic": "true"}, headers=admin).json()
    client.post(f"/api/v1/accounts/{aid}/ingestion/jobs/{up['id']}/commit", headers=admin)
    discover(client, admin, aid)
    h = [x for x in hyps(client, admin, aid) if x["business_unit"]["name"] == "Claims" and x["whitespace_class"] != "conversion"][0]
    hid = h["id"]
    member = make_user("member@synthetic.example.com")
    grant(aid, member.id, "write")
    mh = login("member@synthetic.example.com")
    # cannot skip states
    assert _advance(client, mh, aid, hid, "pursuit_approved").json()["error"]["code"] == "transition_blocked"
    assert _advance(client, mh, aid, hid, "evidence_reviewed").status_code == 200
    assert _advance(client, mh, aid, hid, "account_leader_review").status_code == 200
    # members cannot approve pursuits; leaders need an approved leadership validation first
    assert _advance(client, mh, aid, hid, "pursuit_approved").status_code == 403
    assert _advance(client, admin, aid, hid, "pursuit_approved").json()["error"]["code"] == "transition_blocked"
    tpl = client.get(f"/api/v1/accounts/{aid}/hypotheses/{hid}/validation-template", headers=admin).json()
    assert len(tpl["questions"]) == 10
    bad = client.post(f"/api/v1/accounts/{aid}/hypotheses/{hid}/leadership-validations",
                      json={"answers": ANSWERS[:-1] + [{"key": "crm_ready", "answer": "unknown"}], "outcome": "approved"}, headers=admin)
    assert bad.status_code == 409
    assert client.post(f"/api/v1/accounts/{aid}/hypotheses/{hid}/leadership-validations", json={"answers": ANSWERS, "outcome": "approved",
                                                                                               "comments": "synthetic review"}, headers=mh).status_code == 403
    ok = client.post(f"/api/v1/accounts/{aid}/hypotheses/{hid}/leadership-validations", json={"answers": ANSWERS, "outcome": "approved"}, headers=admin)
    assert ok.status_code == 201
    assert _advance(client, admin, aid, hid, "pursuit_approved").status_code == 200
    assert _advance(client, admin, aid, hid, "customer_validated").status_code == 409  # comment required
    assert _advance(client, admin, aid, hid, "customer_validated", "Discovery call confirmed the problem").status_code == 200
    assert _advance(client, admin, aid, hid, "crm_opportunity_created_or_linked").status_code == 409  # needs CRM link
    opps = client.get(f"/api/v1/accounts/{aid}/pipeline/opportunities", headers=admin).json()
    opps = opps["items"] if isinstance(opps, dict) else opps
    unq = next(o for o in opps if o["qualification_state"] == "unqualified")
    qual = next(o for o in opps if o["qualification_state"] == "qualified")
    assert client.post(f"/api/v1/accounts/{aid}/hypotheses/{hid}/crm-links", json={"crm_opportunity_id": unq["opportunity_id"]}, headers=admin).status_code == 201
    assert _advance(client, admin, aid, hid, "crm_opportunity_created_or_linked").status_code == 200
    # qualification follows the CRM record, never the hypothesis
    assert _advance(client, admin, aid, hid, "qualification_confirmed").json()["error"]["code"] == "transition_blocked"
    client.post(f"/api/v1/accounts/{aid}/hypotheses/{hid}/crm-links", json={"crm_opportunity_id": qual["opportunity_id"]}, headers=admin)
    assert _advance(client, admin, aid, hid, "qualification_confirmed").status_code == 200
    detail = client.get(f"/api/v1/accounts/{aid}/hypotheses/{hid}", headers=admin).json()
    assert [t["to"] for t in detail["transitions"]][-1] == "qualification_confirmed" and len(detail["transitions"]) == 7


def test_reject_requires_comment_and_reopen_keeps_history(client, admin, account):
    aid = account["id"]
    scenario.build(client, admin, aid)
    discover(client, admin, aid)
    hid = hyps(client, admin, aid)[0]["id"]
    assert _advance(client, admin, aid, hid, "rejected").status_code == 409
    assert _advance(client, admin, aid, hid, "rejected", "Not relevant per client partner").status_code == 200
    assert _advance(client, admin, aid, hid, "hypothesis_generated", "New evidence").status_code == 200
    d = client.get(f"/api/v1/accounts/{aid}/hypotheses/{hid}", headers=admin).json()
    assert [t["to"] for t in d["transitions"]] == ["hypothesis_generated", "rejected", "hypothesis_generated"]


def test_evidence_review_blocked_without_evidence(client, admin, account):
    aid = account["id"]
    s = scenario.build(client, admin, aid, evidence=False)
    r = client.post(f"/api/v1/accounts/{aid}/hypotheses", json={"title": "Manual claims idea", "business_problem": "claims backlog",
                                                                 "business_unit_id": s["bus"]["Claims"]}, headers=admin).json()
    res = _advance(client, admin, aid, r["id"], "evidence_reviewed")
    assert res.status_code == 409
    codes = {f["code"] for f in res.json()["error"]["details"]["findings"]}
    assert "missing_evidence" in codes


def test_pursuit_plan_30_45_60(client, admin, account, make_user):
    aid = account["id"]
    scenario.build(client, admin, aid)
    discover(client, admin, aid)
    hid = hyps(client, admin, aid)[0]["id"]
    p = client.post(f"/api/v1/accounts/{aid}/hypotheses/{hid}/plans", json={"start_date": "2027-01-04"}, headers=admin).json()
    assert set(p["phases"]) == {"first_engagement", "opportunity_creation", "qualification"}
    acts = p["actions"]
    assert all(a["status"] == "proposed" and a["owner_status"] == "proposed" for a in acts)
    assert all(not (a["stakeholder_role"] or "").startswith("person:") for a in acts)  # no verified executives -> roles only
    assert max(a["due_date"] for a in acts) == "2027-03-05"  # day 60
    dependent = next(a for a in acts if a["depends_on"])
    r = client.patch(f"/api/v1/accounts/{aid}/plans/{p['plan_id']}/actions/{dependent['id']}", json={"status": "in_progress"}, headers=admin)
    assert r.json()["error"]["code"] == "dependency_open"
    first = acts[0]
    r = client.patch(f"/api/v1/accounts/{aid}/plans/{p['plan_id']}/actions/{first['id']}", json={"status": "blocked"}, headers=admin)
    assert r.status_code == 422
    owner = make_user("owner@synthetic.example.com")
    r = client.patch(f"/api/v1/accounts/{aid}/plans/{p['plan_id']}/actions/{first['id']}",
                     json={"owner_user_id": owner.id, "accept_owner": True, "status": "done"}, headers=admin).json()
    a0 = next(a for a in r["actions"] if a["id"] == first["id"])
    assert a0["owner_status"] == "accepted" and a0["status"] == "done" and r["status"] == "active" and r["progress_pct"] > 0


def test_validation_flags_contradictions_and_duplicates(client, admin, account):
    aid = account["id"]
    s = scenario.build(client, admin, aid)
    discover(client, admin, aid)
    items = hyps(client, admin, aid)
    h = items[0]
    client.patch(f"/api/v1/accounts/{aid}/hypotheses/{h['id']}", json={"contradicting_evidence_ids": s["evidence"]}, headers=admin)
    v = client.post(f"/api/v1/accounts/{aid}/hypotheses/{h['id']}/validate", headers=admin).json()
    assert "contradictory_evidence" in {f["code"] for f in v["findings"]}
    d = client.get(f"/api/v1/accounts/{aid}/hypotheses/{h['id']}", headers=admin).json()
    assert d["has_contradicting_evidence"] is True  # remains visible
    if len(items) > 1:
        client.post(f"/api/v1/accounts/{aid}/hypotheses/{items[1]['id']}/merge", json={"into": h["id"]}, headers=admin)
        assert all(x["id"] != items[1]["id"] for x in hyps(client, admin, aid))
        client.post(f"/api/v1/accounts/{aid}/hypotheses/{items[1]['id']}/split", headers=admin)
        assert any(x["id"] == items[1]["id"] for x in hyps(client, admin, aid))


def test_scoring_policy_governance_and_scenarios(client, admin, account, make_user, login):
    aid = account["id"]
    scenario.build(client, admin, aid)
    discover(client, admin, aid)
    client.post(f"/api/v1/accounts/{aid}/scores/recompute", headers=admin)
    sc = client.post(f"/api/v1/accounts/{aid}/scores/scenario", json={"weights": {"urgency": 40}}, headers=admin).json()
    assert sc["baseline"] and "rank_change" in sc["scenario"][0] and sc["rank_sensitivity"]["changes"]
    make_user("analyst@synthetic.example.com", "analyst")
    ah = login("analyst@synthetic.example.com")
    w = {"demand": 30, "strategic_alignment": 20, "commercial_value": 15, "right_to_win": 20, "urgency": 10, "feasibility": 5}
    assert client.post("/api/v1/scoring/policies", json={"weights": w}, headers=ah).status_code == 403
    bad = client.post("/api/v1/scoring/policies", json={"weights": {**w, "demand": 50}}, headers=admin)
    assert bad.status_code == 422
    p = client.post("/api/v1/scoring/policies", json={"weights": w, "notes": "synthetic test"}, headers=admin).json()
    assert p["status"] == "draft" and p["version"] == 2 and not p["is_active"]
    assert client.post(f"/api/v1/scoring/policies/{p['id']}/approve", headers=ah).status_code == 403
    ap = client.post(f"/api/v1/scoring/policies/{p['id']}/approve", headers=admin).json()
    assert ap["is_active"] and ap["status"] == "approved"
    h = hyps(client, admin, aid)[0]
    s = client.post(f"/api/v1/accounts/{aid}/hypotheses/{h['id']}/score", headers=admin).json()
    assert s["policy_version"] == 2


def test_cross_account_hypothesis_access(client, admin, account, make_user, login, grant):
    aid = account["id"]
    scenario.build(client, admin, aid)
    discover(client, admin, aid)
    hid = hyps(client, admin, aid)[0]["id"]
    other = client.post("/api/v1/accounts", json={"name": "Synthetic Other Co", "is_synthetic": True}, headers=admin).json()
    u = make_user("outsider@synthetic.example.com")
    grant(other["id"], u.id, "lead")
    oh = login("outsider@synthetic.example.com")
    assert client.get(f"/api/v1/accounts/{aid}/hypotheses/{hid}", headers=oh).status_code == 404
    assert client.get(f"/api/v1/accounts/{other['id']}/hypotheses/{hid}", headers=oh).status_code == 404
    assert client.post(f"/api/v1/accounts/{other['id']}/hypotheses/{hid}/transition", json={"to_state": "evidence_reviewed"}, headers=oh).status_code == 404
