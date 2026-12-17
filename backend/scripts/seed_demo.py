"""Seed a clearly labeled SYNTHETIC demo account through the real API (in-process).

Everything created here is fictional demonstration data:
  * account "Northwind Health Plan (SYNTHETIC DEMO)" flagged is_synthetic=True
  * documents uploaded with is_synthetic=true
  * CRM workbook built from the synthetic fixture rows used by the test suite

Guards:
  * refuses to run when STRATUM_ENVIRONMENT=production
  * requires --yes (intentional execution)
  * idempotent: if the demo account already exists it is left untouched unless --force-new is given

Usage (from backend/):
  STRATUM_BOOTSTRAP_ADMIN_EMAIL=admin@example.com STRATUM_BOOTSTRAP_ADMIN_PASSWORD='...' \
    uv run python scripts/seed_demo.py --yes
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import date, timedelta
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(BACKEND), str(BACKEND / "tests")]  # synthetic fixture builders live with the tests

DEMO_NAME = "Northwind Health Plan (SYNTHETIC DEMO)"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

DEMO_REPORT = [
    "SYNTHETIC DEMO DOCUMENT - fictional company, not real intelligence.",
    "Northwind Health Plan's strategic priority for the coming year is administrative cost reduction across claims operations.",
    "The company announced a multi-year investment in claims automation and auto-adjudication to reduce manual processing.",
    "Member experience leadership is prioritizing digital self-service and contact center modernization with AI assistance.",
    "Pharmacy services is evaluating a modern data platform and knowledge fabric to support specialty pharmacy analytics.",
    "Enterprise IT is standing up agentic AI workflows and needs AI governance, evaluation and architecture modernization for legacy cores.",
]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--yes", action="store_true", help="confirm intentional creation of synthetic demo data")
    ap.add_argument("--force-new", action="store_true", help="create another demo account even if one exists")
    ap.add_argument("--extra-user", action="append", default=[], metavar="EMAIL:ROLE:LEVEL:FINANCIAL",
                    help="also create a user and grant it on the demo account, e.g. viewer@example.com:viewer:read:no")
    args = ap.parse_args()

    from app.core.config import get_settings
    s = get_settings()
    if s.environment == "production":
        print("Refusing to seed synthetic data into a production environment.", file=sys.stderr)
        return 2
    if not args.yes:
        print("Pass --yes to confirm creating SYNTHETIC demo data.", file=sys.stderr)
        return 2
    email, password = s.bootstrap_admin_email, s.bootstrap_admin_password
    if not email or not password:
        print("Set STRATUM_BOOTSTRAP_ADMIN_EMAIL and STRATUM_BOOTSTRAP_ADMIN_PASSWORD.", file=sys.stderr)
        return 2

    from fastapi.testclient import TestClient
    from app.main import create_app
    from synthetic import build_crm_workbook, build_docx

    with TestClient(create_app(start_worker=False)) as c:
        r = c.post("/api/v1/auth/login", json={"email": email, "password": password})
        r.raise_for_status()
        h = {"Authorization": f"Bearer {r.json()['access_token']}"}

        def ok(resp, *codes):
            if resp.status_code not in (codes or (200, 201, 202)):
                raise SystemExit(f"{resp.request.method} {resp.request.url.path} -> {resp.status_code}: {resp.text[:400]}")
            return resp.json() if resp.content else None

        def ensure_competitors(aid: str, bus: dict, practices: dict) -> int:
            """Idempotent synthetic competitor presence for the demo account."""
            land = ok(c.get(f"/api/v1/accounts/{aid}/competitors/landscape", headers=h))
            if land["summary"]["presence_records"]:
                return 0
            n = 0
            for competitor, bu, practice, days, rel, desc in (
                ("Cognizant", "Claims & Payment Integrity", "BPS", 120, "incumbent",
                 "Synthetic incumbent on claims ops BPS"),
                ("Accenture", "Enterprise IT (Horizontal)", "AID", 200, "competing_bid",
                 "Synthetic competing GenAI transformation bid"),
                ("Infosys", "Pharmacy Services", "CLD", 300, "incumbent",
                 "Synthetic Infosys cloud/data engagement in pharmacy"),
                ("Deloitte", "Member Experience", "CON", 400, "competing_bid",
                 "Synthetic Deloitte advisory on member experience"),
            ):
                if bu not in bus or practice not in practices:
                    continue
                ok(c.post(f"/api/v1/accounts/{aid}/competitors/presence", json={
                    "competitor": competitor, "business_unit_id": bus[bu], "practice_id": practices[practice],
                    "description": desc, "classification": "unverified", "relationship": rel,
                    "contract_end": (date.today() + timedelta(days=days)).isoformat()}, headers=h))
                n += 1
            return n

        existing = [a for a in ok(c.get("/api/v1/accounts", headers=h)) if a["name"] == DEMO_NAME]
        if existing and not args.force_new:
            aid = existing[0]["id"]
            bus = {b["name"]: b["id"] for b in ok(c.get(f"/api/v1/accounts/{aid}/business-units", headers=h))}
            P = {p["code"]: p["id"] for p in ok(c.get("/api/v1/catalog/practices", headers=h))}
            added = ensure_competitors(aid, bus, P)
            if added:
                ok(c.post(f"/api/v1/accounts/{aid}/whitespace/discover", json={}, headers=h))
                print(f"Demo account already exists ({aid}); backfilled {added} synthetic competitor presence records and re-ran discovery.")
            else:
                print(f"Demo account already exists ({aid}); nothing to do.")
        else:
            aid = ok(c.post("/api/v1/accounts", json={"name": DEMO_NAME, "sub_industry": "payer", "reporting_currency": "USD", "is_synthetic": True,
                                                    "description": "Fictional demonstration account. All data is synthetic."}, headers=h))["id"]
            P = {p["code"]: p["id"] for p in ok(c.get("/api/v1/catalog/practices", headers=h))}
            bus = {n: ok(c.post(f"/api/v1/accounts/{aid}/business-units", json={"name": n, "unit_type": t}, headers=h))["id"]
                   for n, t in (("Claims & Payment Integrity", "business_unit"), ("Member Experience", "business_unit"),
                                ("Pharmacy Services", "business_unit"), ("Enterprise IT (Horizontal)", "horizontal_function"))}
            # synthetic CRM snapshot
            job = ok(c.post(f"/api/v1/accounts/{aid}/ingestion/uploads", files={"file": ("synthetic_crm.xlsx", build_crm_workbook(), XLSX)},
                            data={"source_system": "crm", "snapshot_date": (date.today() - timedelta(days=3)).isoformat()}, headers=h))
            ok(c.post(f"/api/v1/accounts/{aid}/ingestion/jobs/{job['id']}/preview", headers=h))
            ok(c.post(f"/api/v1/accounts/{aid}/ingestion/jobs/{job['id']}/commit", headers=h))
            # synthetic presence
            ok(c.post(f"/api/v1/accounts/{aid}/presence/engagements", json={
                "name": "Claims application maintenance (synthetic)", "business_unit_id": bus["Claims & Payment Integrity"], "practice_id": P["AMS"],
                "classification": "source_backed", "status": "active"}, headers=h))
            ensure_competitors(aid, bus, P)
            # synthetic evidence + demand
            doc = ok(c.post(f"/api/v1/accounts/{aid}/documents", files={"file": ("northwind_synthetic_report.docx", build_docx(DEMO_REPORT), DOCX)},
                            data={"is_synthetic": "true", "origin": "external", "publication_date": (date.today() - timedelta(days=30)).isoformat(),
                                  "credibility": "0.8", "title": "Northwind synthetic annual report"}, headers=h))
            ps = ok(c.get(f"/api/v1/accounts/{aid}/documents/{doc['id']}/passages", headers=h))

            def evidence(idx: int, assertion: str) -> str:
                return ok(c.post(f"/api/v1/accounts/{aid}/evidence", json={
                    "source_type": "annual_report", "source_name": "Northwind synthetic annual report", "passage_id": ps[min(idx, len(ps) - 1)]["id"],
                    "assertion": assertion, "classification": "source_backed", "extraction_confidence": 0.85}, headers=h))["id"]

            demand = [
                ("Claims & Payment Integrity", "Administrative cost reduction", "High manual claims processing cost",
                 "Reduce administrative cost through auto-adjudication and claims automation with governed AI agents",
                 ["claims", "adjudication", "automation", "ai agents", "ai governance"],
                 "Announced investment in claims automation", "investment"),
                ("Member Experience", "Digital member self-service", "Contact center volume and member friction",
                 "Modernize the member contact center with AI assistance and digital self-service",
                 ["contact", "center", "member", "ai", "ai assistance"],
                 "Member experience modernization program announced", "initiative"),
                ("Pharmacy Services", "Specialty pharmacy analytics", "Fragmented pharmacy data",
                 "Consolidate pharmacy data on a modern cloud data platform and knowledge fabric for analytics",
                 ["pharmacy", "data", "platform", "cloud", "knowledge fabric", "fragmented data"],
                 "Evaluating a pharmacy data platform", "initiative"),
                ("Enterprise IT (Horizontal)", "AI governance and architecture modernization",
                 "Ungoverned agentic AI and opaque legacy architecture",
                 "Stand up AI governance, evaluation and architecture intelligence for legacy core modernization",
                 ["ai governance", "agentic", "evaluation", "architecture", "legacy", "modernization", "technical debt"],
                 "Enterprise AI and architecture modernization program", "technology"),
            ]
            for i, (bu, pri_t, prob_t, desc, kws, sig_t, sig_type) in enumerate(demand):
                ev = [evidence(i + 1, pri_t)]
                pri = ok(c.post(f"/api/v1/accounts/{aid}/intelligence/priorities", json={
                    "title": pri_t, "business_unit_id": bus[bu], "classification": "source_backed", "evidence_ids": ev}, headers=h))
                ok(c.post(f"/api/v1/accounts/{aid}/intelligence/problems", json={
                    "title": prob_t, "description": desc, "keywords": kws, "business_unit_id": bus[bu], "priority_id": pri["id"], "evidence_ids": ev}, headers=h))
                ok(c.post(f"/api/v1/accounts/{aid}/intelligence/signals", json={
                    "title": sig_t, "signal_type": sig_type, "business_unit_id": bus[bu], "impact": "high", "keywords": kws,
                    "signal_date": (date.today() - timedelta(days=15 + i)).isoformat(), "evidence_ids": ev}, headers=h))
            ok(c.post(f"/api/v1/accounts/{aid}/knowledge/graph/sync", headers=h))
            res = ok(c.post(f"/api/v1/accounts/{aid}/whitespace/discover", json={}, headers=h))
            ok(c.post(f"/api/v1/accounts/{aid}/scores/recompute", json={}, headers=h))
            print(f"Seeded synthetic demo account {aid}: hypotheses created={res.get('hypotheses_created')}, candidates={res.get('candidates_created')}, classes={res.get('by_class')}")

        me = ok(c.get("/api/v1/auth/me", headers=h))
        ok(c.put(f"/api/v1/accounts/{aid}/permissions", json={"user_id": me["user"]["id"], "access_level": "lead", "financial_access": True,
                                                            "restricted_document_access": True}, headers=h))
        for spec in args.extra_user:
            u_email, role, level, fin = spec.split(":")
            users = {u["email"]: u for u in ok(c.get("/api/v1/users", headers=h))}
            u = users.get(u_email.lower()) or ok(c.post("/api/v1/users", json={"email": u_email, "full_name": u_email.split("@")[0], "role": role,
                                                                            "password": os.environ.get("STRATUM_DEMO_USER_PASSWORD", password)}, headers=h))
            ok(c.put(f"/api/v1/accounts/{aid}/permissions", json={"user_id": u["id"], "access_level": level, "financial_access": fin == "yes"}, headers=h))
            print(f"User {u_email} granted {level} (financial={fin})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
