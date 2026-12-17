"""Competitive intelligence and TCS-offering coverage per account."""
from __future__ import annotations

from collections import defaultdict
from datetime import date

from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import DB, CurrentUser
from app.core.errors import DomainError, NotFound
from app.models import (
    BusinessUnit, Competitor, CompetitorPresence, EvidenceRecord, OpportunityHypothesis, OpportunityScore, ServicePractice, Solution, User,
)
from app.models.enums import AccessLevel
from app.services import audit, competition
from app.services.authz import require_account, require_permission

router = APIRouter(tags=["competitive intelligence"])
A = "/accounts/{account_id}"


@router.get("/competitors")
def registry(user: User = CurrentUser, db: Session = DB):
    """Competitor registry: names and aliases only (no facts asserted). origin: reference_list | crm_import | user."""
    return [{"id": c.id, "name": c.name, "aliases": c.aliases or [], "origin": c.origin}
            for c in db.scalars(select(Competitor).order_by(Competitor.name))]


@router.post("/competitors", status_code=201)
def add_to_registry(body: dict, user: User = CurrentUser, db: Session = DB):
    require_permission(user, "ingest")
    name = str(body.get("name") or "").strip()[:200]
    if not name:
        raise DomainError("name is required", code="missing_field", status_code=422)
    if competition.resolve(db, name):
        raise DomainError("Competitor already registered (name or alias)", code="duplicate", status_code=409)
    c = Competitor(name=name, aliases=[a.strip() for a in body.get("aliases", []) if str(a).strip()], origin="user")
    db.add(c)
    db.flush()
    audit.record(db, "competitor.create", "competitor", c.id, actor_id=user.id, payload={"name": name})
    db.commit()
    return {"id": c.id, "name": c.name}


@router.get(A + "/competitors/landscape")
def landscape(account_id: str, user: User = CurrentUser, db: Session = DB):
    g = require_account(db, user, account_id)
    return competition.landscape(db, account_id, g)


def _validate_presence(db: Session, account_id: str, body: dict) -> None:
    if body.get("classification", "unverified") not in competition.PRESENCE_CLASSIFICATIONS:
        raise DomainError(f"classification must be one of {list(competition.PRESENCE_CLASSIFICATIONS)}", code="invalid_classification",
                          status_code=422)
    if body.get("relationship", "incumbent") not in competition.RELATIONSHIPS:
        raise DomainError(f"relationship must be one of {list(competition.RELATIONSHIPS)}", code="invalid_relationship", status_code=422)
    if body.get("business_unit_id"):
        bu = db.get(BusinessUnit, body["business_unit_id"])
        if not bu or bu.account_id != account_id:
            raise NotFound("Business unit")
    if body.get("practice_id") and not db.get(ServicePractice, body["practice_id"]):
        raise NotFound("Practice")
    for eid in body.get("evidence_ids", []) or []:
        ev = db.get(EvidenceRecord, eid)
        if not ev or ev.account_id != account_id:
            raise NotFound("Evidence")
    if body.get("classification") in ("source_backed",) and not body.get("evidence_ids"):
        raise DomainError("source_backed competitor presence requires evidence_ids", code="evidence_required", status_code=422)


@router.post(A + "/competitors/presence", status_code=201)
def add_presence(account_id: str, body: dict, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id, AccessLevel.WRITE)
    raw = str(body.get("competitor") or "").strip()
    comp = db.get(Competitor, body["competitor_id"]) if body.get("competitor_id") else (competition.resolve(db, raw) if raw else None)
    if not comp:
        if not raw:
            raise DomainError("competitor or competitor_id is required", code="missing_field", status_code=422)
        comp = Competitor(name=raw[:200], origin="user")
        db.add(comp)
        db.flush()
    _validate_presence(db, account_id, body)
    cp = CompetitorPresence(account_id=account_id, competitor_id=comp.id, business_unit_id=body.get("business_unit_id"),
                            practice_id=body.get("practice_id"), description=str(body.get("description", ""))[:4000],
                            contract_end=date.fromisoformat(body["contract_end"]) if body.get("contract_end") else None,
                            classification=body.get("classification", "unverified"), relationship=body.get("relationship", "incumbent"),
                            evidence_ids=body.get("evidence_ids", []) or [], created_by=user.id)
    db.add(cp)
    db.flush()
    audit.record(db, "competitor_presence.create", "competitor_presence", cp.id, actor_id=user.id, account_id=account_id,
                 payload={**body, "competitor": comp.name})
    db.commit()
    return {"id": cp.id, "competitor": comp.name}


@router.patch(A + "/competitors/presence/{pid}")
def update_presence(account_id: str, pid: str, body: dict, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id, AccessLevel.WRITE)
    cp = db.get(CompetitorPresence, pid)
    if not cp or cp.account_id != account_id:
        raise NotFound("Competitor presence")
    merged = {"classification": cp.classification, "relationship": cp.relationship, "evidence_ids": cp.evidence_ids, **body}
    _validate_presence(db, account_id, merged)
    for k in ("business_unit_id", "practice_id", "description", "classification", "relationship", "evidence_ids"):
        if k in body:
            setattr(cp, k, body[k])
    if "contract_end" in body:
        cp.contract_end = date.fromisoformat(body["contract_end"]) if body["contract_end"] else None
    audit.record(db, "competitor_presence.update", "competitor_presence", cp.id, actor_id=user.id, account_id=account_id, payload=body)
    db.commit()
    return {"id": cp.id}


@router.delete(A + "/competitors/presence/{pid}", status_code=204)
def delete_presence(account_id: str, pid: str, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id, AccessLevel.WRITE)
    cp = db.get(CompetitorPresence, pid)
    if not cp or cp.account_id != account_id:
        raise NotFound("Competitor presence")
    audit.record(db, "competitor_presence.delete", "competitor_presence", cp.id, actor_id=user.id, account_id=account_id,
                 payload={"competitor_id": cp.competitor_id, "business_unit_id": cp.business_unit_id, "practice_id": cp.practice_id})
    db.delete(cp)
    db.commit()


@router.get(A + "/offerings/coverage")
def offering_coverage(account_id: str, user: User = CurrentUser, db: Session = DB):
    """Where each TCS offering is positioned in this account: AI opportunity hypotheses (not CRM pipeline) matched to the offering,
    by business unit, with recommended engagement formats. Offerings not yet approved/described are listed as catalog gaps."""
    require_account(db, user, account_id)
    bus = {b.id: b.name for b in db.scalars(select(BusinessUnit).where(BusinessUnit.account_id == account_id,
                                                                     BusinessUnit.review_status != "rejected"))}
    offerings = list(db.scalars(select(Solution).order_by(Solution.offering_type, Solution.name)))
    scores = {s.hypothesis_id: s for s in db.scalars(select(OpportunityScore).where(OpportunityScore.is_current.is_(True)))}
    cells: dict[tuple, list] = defaultdict(list)
    formats: dict[str, int] = defaultdict(int)
    for h in db.scalars(select(OpportunityHypothesis).where(OpportunityHypothesis.account_id == account_id,
                                                            OpportunityHypothesis.duplicate_of.is_(None),
                                                            OpportunityHypothesis.lifecycle_state.notin_(["rejected", "lost"]))):
        sc = scores.get(h.id)
        for m in h.offering_matches or []:
            cells[(m["offering_id"], h.business_unit_id)].append({
                "hypothesis_id": h.id, "code": h.code, "title": h.title, "match_score": m["score"], "lifecycle_state": h.lifecycle_state,
                "effective_priority": sc.effective_priority if sc else None, "tcs_presence": h.tcs_presence})
        for r in h.engagement_recommendations or []:
            formats[r["offering_id"]] += 1
    rows = []
    for o in offerings:
        matchable = o.approved and (o.offering_type == "engagement_format" or bool((o.description or "").strip()))
        by_bu = []
        for bu_id, bu_name in bus.items():
            hs = sorted(cells.get((o.id, bu_id), []), key=lambda x: -(x["effective_priority"] or -1))
            by_bu.append({"business_unit_id": bu_id, "business_unit": bu_name, "hypotheses": hs, "count": len(hs),
                          "top_priority": hs[0]["effective_priority"] if hs else None})
        rows.append({"id": o.id, "name": o.name, "offering_type": o.offering_type, "classification": o.classification,
                     "approved": o.approved, "matchable": matchable,
                     "status": ("matchable" if matchable else "description_required" if not (o.description or "").strip() else "awaiting_approval"),
                     "total_hypotheses": sum(c["count"] for c in by_bu), "recommended_sessions": formats.get(o.id, 0),
                     "business_units": by_bu})
    return {"label": "AI hypothesis - not CRM pipeline", "business_units": [{"id": k, "name": v} for k, v in bus.items()], "offerings": rows,
            "note": "Re-run whitespace discovery after changing the offerings catalog to refresh matches."}
