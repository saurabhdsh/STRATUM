"""Capability intelligence catalog: practices, capabilities, solutions. Versioned approved imports."""
from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import DB, CurrentUser
from app.core.errors import DomainError, NotFound
from app.models import Capability, ServicePractice, Solution, User
from app.services import audit
from app.services.authz import require_permission

router = APIRouter(prefix="/catalog", tags=["capability catalog"])

CAP_FIELDS = ["name", "description", "industries", "problems_addressed", "processes", "accelerators", "reference_engagements", "outcomes",
              "prerequisites", "keywords", "maturity", "is_ai", "owner", "source_documents"]


def _cap(c: Capability, practices: dict) -> dict:
    return {"id": c.id, "practice_id": c.practice_id, "practice": practices.get(c.practice_id), **{f: getattr(c, f) for f in CAP_FIELDS},
            "catalog_version": c.catalog_version, "approved": c.approved, "classification": c.classification}


@router.get("/practices")
def practices(user: User = CurrentUser, db: Session = DB):
    return [{"id": p.id, "name": p.name, "code": p.code, "category": p.category, "aliases": p.aliases, "approved": p.approved,
             "taxonomy_version": p.taxonomy_version, "origin": p.origin, "description": p.description}
            for p in db.scalars(select(ServicePractice).order_by(ServicePractice.sort_order, ServicePractice.name))]


@router.patch("/practices/{practice_id}")
def update_practice(practice_id: str, body: dict, user: User = CurrentUser, db: Session = DB):
    require_permission(user, "catalog:write")
    p = db.get(ServicePractice, practice_id)
    if not p:
        raise NotFound("Practice")
    for k in ("name", "category", "aliases", "approved", "description", "code"):
        if k in body:
            setattr(p, k, body[k])
    audit.record(db, "catalog.practice_update", "service_practice", p.id, actor_id=user.id, payload=body)
    db.commit()
    return {"id": p.id, "approved": p.approved}


@router.get("/capabilities")
def capabilities(practice_id: str | None = None, user: User = CurrentUser, db: Session = DB):
    pr = {p.id: p.name for p in db.scalars(select(ServicePractice))}
    q = select(Capability)
    if practice_id:
        q = q.where(Capability.practice_id == practice_id)
    return [_cap(c, pr) for c in db.scalars(q.order_by(Capability.name))]


@router.post("/capabilities", status_code=201)
def create_capability(body: dict, user: User = CurrentUser, db: Session = DB):
    require_permission(user, "catalog:write")
    if not db.get(ServicePractice, body.get("practice_id")):
        raise NotFound("Practice")
    c = Capability(practice_id=body["practice_id"], **{f: body[f] for f in CAP_FIELDS if f in body},
                   catalog_version=body.get("catalog_version", "manual"), classification=body.get("classification", "source_backed"),
                   approved=bool(body.get("approved", False)))
    db.add(c)
    db.flush()
    audit.record(db, "catalog.capability_create", "capability", c.id, actor_id=user.id, payload={"name": c.name})
    db.commit()
    return {"id": c.id}


@router.post("/import")
def import_catalog(body: dict, user: User = CurrentUser, db: Session = DB):
    """Import an approved catalog: {"version": "...", "replace_illustrative": bool, "practices": [{name, code, category, aliases,
    capabilities: [{name, description, keywords, problems_addressed, ...}]}]}. Only administrators may import."""
    require_permission(user, "admin")
    version = str(body.get("version") or "")
    if not version or not isinstance(body.get("practices"), list):
        raise DomainError("version and practices[] are required", code="invalid_catalog", status_code=422)
    counts = {"practices": 0, "capabilities": 0}
    for p in body["practices"]:
        prac = db.scalar(select(ServicePractice).where(ServicePractice.name == p["name"]))
        if not prac:
            prac = ServicePractice(name=p["name"])
            db.add(prac)
        prac.code, prac.category, prac.aliases = p.get("code", prac.code), p.get("category"), p.get("aliases", [])
        prac.taxonomy_version, prac.approved, prac.origin = version, True, "approved_import"
        db.flush()
        counts["practices"] += 1
        for c in p.get("capabilities", []):
            cap = db.scalar(select(Capability).where(Capability.practice_id == prac.id, Capability.name == c["name"]))
            if not cap:
                cap = Capability(practice_id=prac.id, name=c["name"])
                db.add(cap)
            for f in CAP_FIELDS:
                if f in c:
                    setattr(cap, f, c[f])
            cap.catalog_version, cap.approved, cap.classification = version, True, "source_backed"
            counts["capabilities"] += 1
    if body.get("replace_illustrative"):
        for cap in db.scalars(select(Capability).where(Capability.classification == "illustrative")):
            cap.approved = False
    audit.record(db, "catalog.import", "catalog", None, actor_id=user.id, payload={"version": version, **counts})
    db.commit()
    return {"version": version, **counts}


@router.get("/solutions")
def solutions(user: User = CurrentUser, db: Session = DB):
    return [{"id": s.id, "name": s.name, "capability_id": s.capability_id, "description": s.description, "classification": s.classification}
            for s in db.scalars(select(Solution))]
