from __future__ import annotations

from datetime import date
from decimal import Decimal

from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import DB, CurrentUser
from app.core.errors import DomainError, NotFound
from app.models import BusinessUnit, Competitor, CompetitorPresence, Engagement, ServicePractice, User
from app.models.enums import AccessLevel
from app.services import audit
from app.services import presence as svc
from app.services.authz import require_account, require_financial

router = APIRouter(prefix="/accounts/{account_id}/presence", tags=["account presence"])


@router.get("/coverage")
def coverage(account_id: str, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id)
    return svc.coverage(db, account_id)


@router.get("/revenue")
def revenue(account_id: str, user: User = CurrentUser, db: Session = DB):
    require_financial(require_account(db, user, account_id))
    return svc.revenue_summary(db, account_id)


@router.post("/validate")
def validate(account_id: str, body: dict, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id, AccessLevel.LEAD)
    ev = svc.validate_presence(db, account_id, user.id, body["business_unit_id"], body["practice_id"], body["value"], body.get("comment", ""))
    return {"evidence_id": ev.id, "state": "verified_absent" if body["value"] == "absent" else "confirmed_presence"}


@router.get("/engagements")
def engagements(account_id: str, user: User = CurrentUser, db: Session = DB):
    g = require_account(db, user, account_id)
    out = []
    for e in db.scalars(select(Engagement).where(Engagement.account_id == account_id)):
        out.append({"id": e.id, "name": e.name, "business_unit_id": e.business_unit_id, "practice_id": e.practice_id, "status": e.status,
                    "start_date": e.start_date.isoformat() if e.start_date else None, "end_date": e.end_date.isoformat() if e.end_date else None,
                    "tcv": (str(e.tcv) if e.tcv is not None else None) if g.financial_access else "withheld", "currency": e.currency,
                    "classification": e.classification, "description": e.description})
    return out


@router.post("/engagements", status_code=201)
def create_engagement(account_id: str, body: dict, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id, AccessLevel.WRITE)
    for key, model in (("business_unit_id", BusinessUnit), ("practice_id", ServicePractice)):
        if body.get(key):
            o = db.get(model, body[key])
            if not o or (key == "business_unit_id" and o.account_id != account_id):
                raise NotFound(key)
    cls = body.get("classification", "unverified")
    if cls not in ("actual", "source_backed", "human_validated", "unverified"):
        raise DomainError("Invalid classification for an engagement", code="invalid_classification", status_code=422)
    e = Engagement(account_id=account_id, name=body["name"][:300], description=body.get("description", ""), business_unit_id=body.get("business_unit_id"),
                   practice_id=body.get("practice_id"), status=body.get("status", "active"),
                   start_date=date.fromisoformat(body["start_date"]) if body.get("start_date") else None,
                   end_date=date.fromisoformat(body["end_date"]) if body.get("end_date") else None,
                   tcv=Decimal(str(body["tcv"])) if body.get("tcv") is not None else None, currency=body.get("currency"), classification=cls)
    db.add(e)
    db.flush()
    audit.record(db, "engagement.create", "engagement", e.id, actor_id=user.id, account_id=account_id, payload=body)
    db.commit()
    return {"id": e.id}


@router.get("/competitors")
def competitors(account_id: str, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id)
    names = {c.id: c.name for c in db.scalars(select(Competitor))}
    return [{"id": c.id, "competitor": names.get(c.competitor_id), "business_unit_id": c.business_unit_id, "practice_id": c.practice_id,
             "description": c.description, "contract_end": c.contract_end.isoformat() if c.contract_end else None,
             "classification": c.classification} for c in db.scalars(select(CompetitorPresence).where(CompetitorPresence.account_id == account_id))]


@router.post("/competitors", status_code=201)
def add_competitor(account_id: str, body: dict, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id, AccessLevel.WRITE)
    name = body["competitor"].strip()[:200]
    comp = db.scalar(select(Competitor).where(Competitor.name == name)) or Competitor(name=name)
    db.add(comp)
    db.flush()
    cp = CompetitorPresence(account_id=account_id, competitor_id=comp.id, business_unit_id=body.get("business_unit_id"),
                            practice_id=body.get("practice_id"), description=body.get("description", ""),
                            contract_end=date.fromisoformat(body["contract_end"]) if body.get("contract_end") else None,
                            classification=body.get("classification", "unverified"))
    db.add(cp)
    db.flush()
    audit.record(db, "competitor_presence.create", "competitor_presence", cp.id, actor_id=user.id, account_id=account_id, payload=body)
    db.commit()
    return {"id": cp.id}
