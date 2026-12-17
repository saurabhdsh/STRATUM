"""Phase 3: knowledge & context - documents, hybrid retrieval, evidence, conflicts, graph, context envelope, SSRF, presence."""
import socket

import httpx
import pytest

from synthetic import SYNTHETIC_REPORT, build_docx, build_pdf, build_pptx

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def upload_doc(client, h, aid, name, data, ctype=DOCX, **form):
    r = client.post(f"/api/v1/accounts/{aid}/documents", files={"file": (name, data, ctype)}, data={"is_synthetic": "true", **form}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def test_document_formats_and_locations(client, admin, account):
    aid = account["id"]
    d1 = upload_doc(client, admin, aid, "report.docx", build_docx(SYNTHETIC_REPORT), origin="external", publication_date="2026-03-01")
    assert d1["meta"]["passages"] >= 1 and d1["origin"] == "external"
    d2 = upload_doc(client, admin, aid, "deck.pptx", build_pptx(["Claims modernization roadmap. Auto-adjudication target.", "AI contact center pilot."]),
                    ctype="application/vnd.openxmlformats-officedocument.presentationml.presentation")
    ps = client.get(f"/api/v1/accounts/{aid}/documents/{d2['id']}/passages", headers=admin).json()
    assert ps[0]["location"]["slide"] == 1 and ps[1]["location"]["slide"] == 2
    d3 = upload_doc(client, admin, aid, "earnings.pdf", build_pdf(["Q3 earnings: medical cost trend elevated.", "Specialty pharmacy revenue grew."]),
                    ctype="application/pdf")
    ps = client.get(f"/api/v1/accounts/{aid}/documents/{d3['id']}/passages", headers=admin).json()
    assert [p["location"]["page"] for p in ps] == [1, 2] and "pharmacy" in ps[1]["text"].lower()
    # source dedup: identical bytes return the existing document
    pdf = build_pdf(["Q3 earnings: medical cost trend elevated.", "Specialty pharmacy revenue grew."])
    again = upload_doc(client, admin, aid, "earnings-copy.pdf", pdf, ctype="application/pdf")
    assert again["id"] == d3["id"]


def test_hybrid_search_returns_provenance(client, admin, account):
    aid = account["id"]
    upload_doc(client, admin, aid, "report.docx", build_docx(SYNTHETIC_REPORT))
    r = client.get(f"/api/v1/accounts/{aid}/search", params={"q": "claims adjudication modernization"}, headers=admin).json()
    top = r["results"][0]
    assert "adjudication" in top["text"].lower()
    assert top["scores"]["fts"] is not None and top["retrieval"]["semantic"] is False  # hashing embedder is labeled lexical
    assert top["document_title"] and top["is_synthetic"] is True


def test_search_respects_account_and_restricted_scope(client, admin, account, make_user, login, grant):
    aid = account["id"]
    upload_doc(client, admin, aid, "restricted.docx", build_docx(["Confidential renewal strategy for claims outsourcing contract."]),
               access_scope="restricted")
    upload_doc(client, admin, aid, "open.docx", build_docx(["Public claims modernization announcement."]))
    u = make_user("reader@synthetic.example.com")
    grant(aid, u.id, "read", restricted=False)
    h = login("reader@synthetic.example.com")
    res = client.get(f"/api/v1/accounts/{aid}/search", params={"q": "claims"}, headers=h).json()["results"]
    assert res and all(x["access_scope"] != "restricted" for x in res)
    assert all(d["access_scope"] != "restricted" for d in client.get(f"/api/v1/accounts/{aid}/documents", headers=h).json())
    # different account cannot see any of it
    other = client.post("/api/v1/accounts", json={"name": "Synthetic Other", "is_synthetic": True}, headers=admin).json()
    grant(other["id"], u.id, "read")
    assert client.get(f"/api/v1/accounts/{other['id']}/search", params={"q": "claims"}, headers=h).json()["results"] == []


def test_evidence_links_and_conflicts_preserved(client, admin, account):
    aid = account["id"]
    doc = upload_doc(client, admin, aid, "report.docx", build_docx(SYNTHETIC_REPORT))
    passage = client.get(f"/api/v1/accounts/{aid}/documents/{doc['id']}/passages", headers=admin).json()[0]
    ev1 = client.post(f"/api/v1/accounts/{aid}/evidence", json={
        "source_type": "annual_report", "source_name": "Synthetic annual report", "passage_id": passage["id"],
        "assertion": "Claims modernization is a priority", "assertion_key": "priority:claims_modernization:status", "assertion_value": "active",
        "classification": "source_backed", "extraction_confidence": 0.9}, headers=admin).json()
    assert ev1["location"] == passage["location"] and ev1["excerpt"]
    pri = client.post(f"/api/v1/accounts/{aid}/intelligence/priorities", json={
        "title": "Administrative cost reduction", "classification": "source_backed", "evidence_ids": [ev1["id"]]}, headers=admin).json()
    assert pri["evidence"][0]["id"] == ev1["id"]
    ev2 = client.post(f"/api/v1/accounts/{aid}/evidence", json={
        "source_type": "news", "source_name": "Synthetic news", "assertion_key": "priority:claims_modernization:status",
        "assertion_value": "paused", "classification": "source_backed"}, headers=admin).json()
    conflicts = client.get(f"/api/v1/accounts/{aid}/evidence-conflicts", headers=admin).json()
    assert len(conflicts) == 1 and {e["id"] for e in conflicts[0]["evidence"]} == {ev1["id"], ev2["id"]}
    assert all(e["classification"] == "conflicting" for e in conflicts[0]["evidence"])
    r = client.post(f"/api/v1/accounts/{aid}/evidence-conflicts/{conflicts[0]['id']}/resolve",
                    json={"preferred_evidence_id": ev1["id"], "resolution": "confirmed with client partner"}, headers=admin)
    assert r.status_code == 200
    e2 = client.get(f"/api/v1/accounts/{aid}/evidence/{ev2['id']}", headers=admin).json()
    assert e2["verification_state"] == "disputed"  # preserved, still visible


def test_executive_and_financial_metric_evidence_rules(client, admin, account):
    aid = account["id"]
    r = client.post(f"/api/v1/accounts/{aid}/intelligence/executives", json={"full_name": "Jane Synthetic", "classification": "source_backed"}, headers=admin)
    assert r.status_code == 422 and r.json()["error"]["code"] == "evidence_required"
    r = client.post(f"/api/v1/accounts/{aid}/intelligence/executives", json={"full_name": "Jane Synthetic", "role": "CIO"}, headers=admin)
    assert r.status_code == 201 and r.json()["classification"] == "unverified"
    r = client.post(f"/api/v1/accounts/{aid}/intelligence/financial-metrics", json={"metric_name": "IT spend", "value": 100, "currency": "USD"}, headers=admin)
    assert r.status_code == 422
    r = client.post(f"/api/v1/accounts/{aid}/intelligence/financial-metrics", json={"metric_name": "IT spend", "value": 100, "currency": "USD",
                                                                                     "classification": "estimated"}, headers=admin)
    assert r.json()["error"]["code"] == "method_required"


def test_signal_dedup(client, admin, account):
    aid = account["id"]
    body = {"title": "Acquires synthetic home-health provider", "signal_type": "acquisition", "signal_date": "2026-10-01"}
    a = client.post(f"/api/v1/accounts/{aid}/intelligence/signals", json=body, headers=admin).json()
    b = client.post(f"/api/v1/accounts/{aid}/intelligence/signals", json={**body, "title": "  ACQUIRES synthetic home-health provider"}, headers=admin).json()
    assert b.get("duplicate") is True and b["id"] == a["id"]


def test_graph_sync_ontology_and_paths(client, admin, account):
    aid = account["id"]
    bu = client.post(f"/api/v1/accounts/{aid}/business-units", json={"name": "Claims"}, headers=admin).json()
    pri = client.post(f"/api/v1/accounts/{aid}/intelligence/priorities", json={"title": "Admin cost reduction", "business_unit_id": bu["id"]}, headers=admin).json()
    prob = client.post(f"/api/v1/accounts/{aid}/intelligence/problems", json={"title": "Claims operations modernization", "priority_id": pri["id"],
                                                                              "business_unit_id": bu["id"]}, headers=admin).json()
    res = client.post(f"/api/v1/accounts/{aid}/knowledge/graph/sync", headers=admin).json()
    assert res["nodes"] > 5 and res["edges"] > 3
    g = client.get(f"/api/v1/accounts/{aid}/knowledge/graph", params={"classes": ["BusinessProblem", "Capability"]}, headers=admin).json()
    prob_node = next(n for n in g["nodes"] if n["ref_id"] == prob["id"])
    cap_node = next(n for n in g["nodes"] if n["label"] == "Claims Operations Modernization")
    r = client.post(f"/api/v1/accounts/{aid}/knowledge/graph/edges", json={"source_id": cap_node["id"], "target_id": prob_node["id"], "edge_type": "OWNED_BY"}, headers=admin)
    assert r.status_code == 422 and r.json()["error"]["code"] == "ontology_violation"
    r = client.post(f"/api/v1/accounts/{aid}/knowledge/graph/edges", json={"source_id": cap_node["id"], "target_id": prob_node["id"], "edge_type": "ADDRESSES"}, headers=admin)
    assert r.status_code == 201
    paths = client.get(f"/api/v1/accounts/{aid}/knowledge/graph/paths", params={"from_node": prob_node["id"], "to_class": "ServicePractice"}, headers=admin).json()["paths"]
    labels = [step["node"]["label"] for step in paths[0]]
    assert labels[0] == "Claims operations modernization" and labels[-1] == "Business Process Services"
    # re-sync is idempotent
    res2 = client.post(f"/api/v1/accounts/{aid}/knowledge/graph/sync", headers=admin).json()
    g2 = client.get(f"/api/v1/accounts/{aid}/knowledge/graph", headers=admin).json()
    assert len({n["id"] for n in g2["nodes"]}) == len(g2["nodes"])


def test_graph_cross_account_edge_rejected(client, admin, account):
    a2 = client.post("/api/v1/accounts", json={"name": "Synthetic Two", "is_synthetic": True}, headers=admin).json()
    for a in (account, a2):
        client.post(f"/api/v1/accounts/{a['id']}/business-units", json={"name": "Claims"}, headers=admin)
        client.post(f"/api/v1/accounts/{a['id']}/knowledge/graph/sync", headers=admin)
    n1 = next(n for n in client.get(f"/api/v1/accounts/{account['id']}/knowledge/graph", params={"classes": ["BusinessUnit"]}, headers=admin).json()["nodes"])
    n2 = next(n for n in client.get(f"/api/v1/accounts/{a2['id']}/knowledge/graph", params={"classes": ["Customer"]}, headers=admin).json()["nodes"])
    r = client.post(f"/api/v1/accounts/{account['id']}/knowledge/graph/edges", json={"source_id": n1["id"], "target_id": n2["id"], "edge_type": "BELONGS_TO"}, headers=admin)
    assert r.status_code == 404  # other account's node is invisible


def test_context_envelope_scoped(client, admin, account, make_user, login, grant):
    aid = account["id"]
    upload_doc(client, admin, aid, "report.docx", build_docx(SYNTHETIC_REPORT))
    client.post(f"/api/v1/accounts/{aid}/intelligence/priorities", json={"title": "Reduce administrative cost"}, headers=admin)
    env = client.get(f"/api/v1/accounts/{aid}/knowledge/context", params={"query": "claims modernization"}, headers=admin).json()
    assert env["priorities"][0]["title"] == "Reduce administrative cost"
    assert env["passages"] and env["financial_facts"]["revenue"]["status"] == "unknown"
    assert env["presence"]["default_state"] == "unknown"
    u = make_user("nofin2@synthetic.example.com")
    grant(aid, u.id, "read", financial=False)
    env2 = client.get(f"/api/v1/accounts/{aid}/knowledge/context", headers=login("nofin2@synthetic.example.com")).json()
    assert env2["financial_facts"] == {"withheld": "financial access not granted"}


def test_presence_states(client, admin, account):
    aid = account["id"]
    bu = client.post(f"/api/v1/accounts/{aid}/business-units", json={"name": "Claims"}, headers=admin).json()
    practices = {p["code"]: p["id"] for p in client.get("/api/v1/catalog/practices", headers=admin).json()}
    cov = client.get(f"/api/v1/accounts/{aid}/presence/coverage", headers=admin).json()
    assert cov["cells"] == [] and cov["default_state"] == "unknown"
    assert client.get(f"/api/v1/accounts/{aid}/presence/revenue", headers=admin).json()["status"] == "unknown"
    client.post(f"/api/v1/accounts/{aid}/presence/engagements", json={"name": "Claims BPS ops", "business_unit_id": bu["id"],
                                                                       "practice_id": practices["BPS"], "classification": "source_backed"}, headers=admin)
    client.post(f"/api/v1/accounts/{aid}/presence/validate", json={"business_unit_id": bu["id"], "practice_id": practices["CYB"],
                                                                    "value": "absent", "comment": "confirmed by client partner"}, headers=admin)
    cells = {c["practice_id"]: c["state"] for c in client.get(f"/api/v1/accounts/{aid}/presence/coverage", headers=admin).json()["cells"]}
    assert cells[practices["BPS"]] == "confirmed_presence" and cells[practices["CYB"]] == "verified_absent"
    assert practices["AID"] not in cells  # no data -> unknown (default), not absent


def test_catalog_import_admin_only(client, admin, make_user, login):
    make_user("ph@synthetic.example.com", "practice_head")
    body = {"version": "approved-2027.1", "replace_illustrative": True, "practices": [
        {"name": "Approved Data Practice", "code": "APD", "capabilities": [{"name": "Approved Analytics", "keywords": ["analytics"]}]}]}
    assert client.post("/api/v1/catalog/import", json=body, headers=login("ph@synthetic.example.com")).status_code == 403
    r = client.post("/api/v1/catalog/import", json=body, headers=admin)
    assert r.status_code == 200 and r.json()["capabilities"] == 1
    caps = client.get("/api/v1/catalog/capabilities", headers=admin).json()
    assert all(not c["approved"] for c in caps if c["classification"] == "illustrative")
    assert any(c["name"] == "Approved Analytics" and c["approved"] for c in caps)


# ---- SSRF ------------------------------------------------------------------------------------------------------
def fake_resolver(mapping):
    def r(host, port, proto=0, **kw):
        ip = mapping[host]
        fam = socket.AF_INET6 if ":" in ip else socket.AF_INET
        return [(fam, socket.SOCK_STREAM, 6, "", (ip, port))]
    return r


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://localhost/x", "http://169.254.169.254/latest/meta-data", "file:///etc/passwd",
                                 "http://10.0.0.5/", "http://[::1]/", "http://user:pw@example.com/", "http://example.com:8080/",
                                 "http://metadata.google.internal/", "gopher://example.com/"])
def test_ssrf_blocked_urls(url):
    from app.knowledge.fetch import BlockedURL, validate_url
    with pytest.raises(BlockedURL):
        validate_url(url, resolver=fake_resolver({"example.com": "93.184.216.34", "127.0.0.1": "127.0.0.1", "10.0.0.5": "10.0.0.5",
                                                  "::1": "::1", "169.254.169.254": "169.254.169.254"}))


def test_ssrf_dns_rebinding_and_redirects():
    from app.knowledge.fetch import BlockedURL, fetch_url
    with pytest.raises(BlockedURL):  # public-looking name resolving to private IP
        fetch_url("https://rebind.example.com/", resolver=fake_resolver({"rebind.example.com": "192.168.1.10"}))

    def handler(request):
        if request.url.path == "/start":
            return httpx.Response(302, headers={"location": "http://internal.example.com/secret"})
        return httpx.Response(200, headers={"content-type": "text/html"}, text="<p>ok</p>")
    res = fake_resolver({"public.example.com": "93.184.216.34", "internal.example.com": "10.1.2.3"})
    with pytest.raises(BlockedURL):
        fetch_url("https://public.example.com/start", resolver=res, transport=httpx.MockTransport(handler))
    ok = fetch_url("https://public.example.com/page", resolver=res, transport=httpx.MockTransport(handler))
    assert ok.data == b"<p>ok</p>"
    exe = httpx.MockTransport(lambda r: httpx.Response(200, headers={"content-type": "application/octet-stream"}, content=b"MZ"))
    with pytest.raises(BlockedURL):
        fetch_url("https://public.example.com/x.exe", resolver=res, transport=exe)


def test_html_extraction_strips_scripts():
    from app.knowledge.documents import html_to_text
    title, text = html_to_text("<html><head><title>T</title><script>alert('x')</script></head><body><p>Claims news</p><style>p{}</style></body></html>")
    assert title == "T" and "alert" not in text and "Claims news" in text
