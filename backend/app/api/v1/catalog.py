"""Capability intelligence catalog: practices, capabilities, solutions. Versioned approved imports."""
from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import DB, CurrentUser
from app.core.errors import DomainError, NotFound
from app.models import Capability, ServicePractice, Solution, User
from app.models.commercial import OFFERING_TYPES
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
    counts = {"practices": 0, "capabilities": 0, "offerings": 0}
    for o in body.get("offerings", []):
        _apply_offering(db, _get_or_new_offering(db, o["name"]), {**o, "approved": True, "classification": "source_backed",
                                                                   "catalog_version": version})
        counts["offerings"] += 1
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


OFFERING_FIELDS = ["name", "offering_type", "description", "aliases", "industries", "problems_addressed", "keywords", "outcomes",
                   "prerequisites", "applies_to", "is_ai", "owner", "source_documents", "capability_id", "practice_id", "catalog_version"]
LIST_FIELDS = {"aliases", "industries", "problems_addressed", "keywords", "outcomes", "prerequisites", "applies_to", "source_documents"}


def offering_out(o: Solution, practices: dict | None = None) -> dict:
    matchable = o.approved and bool((o.description or "").strip())
    return {"id": o.id, **{f: getattr(o, f) for f in OFFERING_FIELDS}, "practice": (practices or {}).get(o.practice_id),
            "approved": o.approved, "classification": o.classification,
            "matchable": matchable if o.offering_type != "engagement_format" else o.approved,
            "status_note": None if (o.approved and (o.description or "").strip()) else
            ("Description required before approval" if not (o.description or "").strip() else "Awaiting approval")}


def _get_or_new_offering(db: Session, name: str) -> Solution:
    o = db.scalar(select(Solution).where(Solution.name.ilike(name.strip())))
    if not o:
        o = Solution(name=name.strip()[:200])
        db.add(o)
    return o


def _apply_offering(db: Session, o: Solution, body: dict) -> None:
    if "offering_type" in body and body["offering_type"] not in OFFERING_TYPES:
        raise DomainError(f"offering_type must be one of {list(OFFERING_TYPES)}", code="invalid_offering_type", status_code=422)
    if body.get("practice_id") and not db.get(ServicePractice, body["practice_id"]):
        raise NotFound("Practice")
    if body.get("capability_id") and not db.get(Capability, body["capability_id"]):
        raise NotFound("Capability")
    for f in OFFERING_FIELDS:
        if f in body:
            v = body[f]
            if f in LIST_FIELDS:
                v = [str(x).strip() for x in (v if isinstance(v, list) else str(v).split(";")) if str(x).strip()]
            setattr(o, f, v)
    if "classification" in body:
        o.classification = body["classification"]
    if "approved" in body:
        if body["approved"] and o.offering_type != "engagement_format" and not (o.description or "").strip():
            raise DomainError("An offering needs a description before it can be approved for matching", code="description_required",
                              status_code=422)
        o.approved = bool(body["approved"])


@router.get("/offerings")
def offerings(offering_type: str | None = None, user: User = CurrentUser, db: Session = DB):
    """TCS offerings: platforms/IP, accelerators, solutions and engagement formats (e.g. Immersion Day)."""
    pr = {p.id: p.name for p in db.scalars(select(ServicePractice))}
    q = select(Solution).order_by(Solution.offering_type, Solution.name)
    if offering_type:
        q = q.where(Solution.offering_type == offering_type)
    return [offering_out(o, pr) for o in db.scalars(q)]


@router.post("/offerings", status_code=201)
def create_offering(body: dict, user: User = CurrentUser, db: Session = DB):
    require_permission(user, "catalog:write")
    if not str(body.get("name") or "").strip():
        raise DomainError("name is required", code="missing_field", status_code=422)
    if db.scalar(select(Solution).where(Solution.name.ilike(body["name"].strip()))):
        raise DomainError("An offering with this name exists", code="duplicate", status_code=409)
    o = Solution(name=body["name"].strip()[:200], catalog_version="manual", classification=body.get("classification", "source_backed"), approved=False)
    db.add(o)
    _apply_offering(db, o, {k: v for k, v in body.items() if k != "name"})
    db.flush()
    audit.record(db, "catalog.offering_create", "solution", o.id, actor_id=user.id, payload={"name": o.name, "approved": o.approved})
    db.commit()
    return offering_out(o)


@router.patch("/offerings/{offering_id}")
def update_offering(offering_id: str, body: dict, user: User = CurrentUser, db: Session = DB):
    require_permission(user, "catalog:write")
    o = db.get(Solution, offering_id)
    if not o:
        raise NotFound("Offering")
    _apply_offering(db, o, body)
    audit.record(db, "catalog.offering_update", "solution", o.id, actor_id=user.id, payload=body)
    db.commit()
    return offering_out(o)


@router.get("/solutions", include_in_schema=False)
def solutions(user: User = CurrentUser, db: Session = DB):
    """Deprecated alias of /catalog/offerings."""
    return offerings(None, user, db)
