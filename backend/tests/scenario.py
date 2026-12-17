"""SYNTHETIC account scenario for Phase 4-5 tests (clearly labeled fixture data; not real intelligence)."""
from __future__ import annotations

from datetime import date, timedelta

from synthetic import SYNTHETIC_REPORT, build_docx

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def practices(client, h) -> dict[str, str]:
    return {p["code"]: p["id"] for p in client.get("/api/v1/catalog/practices", headers=h).json()}


def build(client, h, aid, *, presence: bool = True, evidence: bool = True, demand: bool = True) -> dict:
    P = practices(client, h)
    bus = {n: client.post(f"/api/v1/accounts/{aid}/business-units", json={"name": n}, headers=h).json()["id"]
           for n in ("Claims", "Member Experience", "Pharmacy Services")}
    out = {"bus": bus, "practices": P, "evidence": []}
    if presence:
        client.post(f"/api/v1/accounts/{aid}/presence/engagements", json={"name": "Claims app maintenance (synthetic)", "business_unit_id": bus["Claims"],
                                                                           "practice_id": P["AMS"], "classification": "source_backed"}, headers=h)
    if not demand:
        return out
    ev_ids = []
    if evidence:
        doc = client.post(f"/api/v1/accounts/{aid}/documents", files={"file": ("report.docx", build_docx(SYNTHETIC_REPORT), DOCX)},
                          data={"is_synthetic": "true", "publication_date": (date.today() - timedelta(days=30)).isoformat(), "credibility": "0.9"},
                          headers=h).json()
        ps = client.get(f"/api/v1/accounts/{aid}/documents/{doc['id']}/passages", headers=h).json()
        ev = client.post(f"/api/v1/accounts/{aid}/evidence", json={
            "source_type": "annual_report", "source_name": "Synthetic annual report", "passage_id": ps[0]["id"],
            "assertion": "Claims modernization is a priority", "classification": "source_backed", "extraction_confidence": 0.9}, headers=h).json()
        ev_ids = [ev["id"]]
        out["evidence"] = ev_ids
        out["document_id"] = doc["id"]
    pri = client.post(f"/api/v1/accounts/{aid}/intelligence/priorities", json={
        "title": "Administrative cost reduction", "business_unit_id": bus["Claims"], "classification": "source_backed" if evidence else "unverified",
        "evidence_ids": ev_ids}, headers=h).json()
    prob = client.post(f"/api/v1/accounts/{aid}/intelligence/problems", json={
        "title": "High claims processing cost",
        "description": "Reduce administrative cost through auto-adjudication of claims with governed AI agents, evaluation and a knowledge fabric",
        "keywords": ["claims", "adjudication", "automation", "ai agents", "ai governance", "knowledge fabric", "evaluation", "architecture"],
        "business_unit_id": bus["Claims"], "priority_id": pri["id"], "evidence_ids": ev_ids}, headers=h).json()
    sig = client.post(f"/api/v1/accounts/{aid}/intelligence/signals", json={
        "title": "Announced investment in claims automation", "signal_type": "investment", "business_unit_id": bus["Claims"],
        "signal_date": (date.today() - timedelta(days=20)).isoformat(), "impact": "high",
        "keywords": ["claims", "automation", "ai governance", "knowledge fabric"],
        "evidence_ids": ev_ids}, headers=h).json()
    # Optional synthetic competitor presence for competitive whitespace tests
    practices_by_code = P
    client.post(f"/api/v1/accounts/{aid}/competitors/presence", json={
        "competitor": "Cognizant", "business_unit_id": bus["Claims"], "practice_id": practices_by_code.get("BPS"),
        "description": "Synthetic incumbent (test fixture)", "classification": "unverified", "relationship": "incumbent",
        "contract_end": (date.today() + timedelta(days=90)).isoformat()}, headers=h)
    out.update(priority=pri["id"], problem=prob["id"], signal=sig["id"])
    return out
