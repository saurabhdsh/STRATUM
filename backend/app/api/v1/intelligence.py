"""Customer Business Map entities (Stage 1): priorities, problems, signals, executives, financial metrics, business functions."""
from __future__ import annotations

import hashlib
from datetime import date
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import DB, CurrentUser
from app.core.errors import DomainError, NotFound
from app.knowledge.evidence import CLASSIFICATIONS, evidence_for, link_entity
from app.models import (
    BusinessFunction, BusinessProblem, BusinessSignal, BusinessUnit, EvidenceRecord, Executive, ExecutiveRole, FinancialMetric,
    StrategicPriority, User,
)
from app.models.enums import AccessLevel
from app.services import audit
from app.services.authz import require_account, require_financial

router = APIRouter(prefix="/accounts/{account_id}/intelligence", tags=["customer intelligence"])

KINDS = {
    "priorities": (StrategicPriority, "strategic_priority", ["title", "description", "theme", "business_unit_id", "classification", "confidence",
                                                             "effective_date"]),
    "problems": (BusinessProblem, "business_problem", ["title", "description", "keywords", "business_unit_id", "priority_id", "classification"]),
    "signals": (BusinessSignal, "business_signal", ["title", "summary", "signal_type", "signal_date", "impact", "urgency", "actionability",
                                                     "keywords", "business_unit_id", "classification"]),
    "executives": (Executive, "executive", ["full_name", "title", "business_unit_id", "role_id", "classification", "effective_from", "effective_to"]),
    "financial-metrics": (FinancialMetric, "financial_metric", ["metric_name", "value", "unit", "currency", "period", "as_of", "business_unit_id",
                                                                "classification", "range_low", "range_high", "method"]),
    "functions": (BusinessFunction, "business_function", ["name", "description", "business_unit_id"]),
}
DATE_FIELDS = {"effective_date", "signal_date", "effective_from", "effective_to", "as_of"}
DEC_FIELDS = {"value", "range_low", "range_high"}


def _ser(obj, fields):
    out = {"id": obj.id, "account_id": obj.account_id}
    for f in fields + ["origin"]:
        if hasattr(obj, f):
            v = getattr(obj, f)
            out[f] = v.isoformat() if isinstance(v, date) else (str(v) if isinstance(v, Decimal) else v)
    out["created_at"] = obj.created_at.isoformat()
    return out


def _kind(kind):
    if kind not in KINDS:
        raise NotFound("Intelligence kind")
    return KINDS[kind]


def _coerce(db, account_id, model, fields, body) -> dict:
    data = {}
    for f in fields:
        if f not in body:
            continue
        v = body[f]
        if f in DATE_FIELDS and v:
            v = date.fromisoformat(v)
        if f in DEC_FIELDS and v is not None:
            try:
                v = Decimal(str(v))
            except InvalidOperation:
                raise DomainError(f"{f} must be numeric", code="invalid_value", status_code=422)
        if f == "business_unit_id" and v:
            bu = db.get(BusinessUnit, v)
            if not bu or bu.account_id != account_id:
                raise NotFound("Business unit")
        if f == "priority_id" and v:
            p = db.get(StrategicPriority, v)
            if not p or p.account_id != account_id:
                raise NotFound("Priority")
        if f == "classification" and v not in CLASSIFICATIONS:
            raise DomainError(f"Invalid classification '{v}'", code="invalid_classification", status_code=422)
        data[f] = v
    return data


def _check_evidence(db, account_id, ids: list[str]) -> list[EvidenceRecord]:
    evs = []
    for eid in ids or []:
        ev = db.get(EvidenceRecord, eid)
        if not ev or ev.account_id != account_id:
            raise NotFound(f"Evidence {eid}")
        evs.append(ev)
    return evs


@router.get("/{kind}")
def list_kind(account_id: str, kind: str, business_unit_id: str | None = None, user: User = CurrentUser, db: Session = DB):
    g = require_account(db, user, account_id)
    model, etype, fields = _kind(kind)
    if kind == "financial-metrics":
        require_financial(g)
    q = select(model).where(model.account_id == account_id)
    if business_unit_id:
        q = q.where(model.business_unit_id == business_unit_id)
    items = list(db.scalars(q.order_by(model.created_at)))
    return [{**_ser(i, fields), "evidence": evidence_for(db, g, etype, i.id)} for i in items]


@router.post("/{kind}", status_code=201)
def create_kind(account_id: str, kind: str, body: dict, user: User = CurrentUser, db: Session = DB):
    g = require_account(db, user, account_id, AccessLevel.WRITE)
    model, etype, fields = _kind(kind)
    if kind == "financial-metrics":
        require_financial(g)
    data = _coerce(db, account_id, model, fields, body)
    evs = _check_evidence(db, account_id, body.get("evidence_ids", []))
    cls = data.get("classification", "unverified")
    # Named executives require verified evidence; otherwise the record stays unverified and is flagged.
    if kind == "executives" and not evs and cls in ("source_backed", "human_validated", "actual"):
        raise DomainError("Named executives require supporting evidence to be classified as verified", code="evidence_required", status_code=422)
    # Financial metrics: a value needs evidence, or an explicit estimate with method and range.
    if kind == "financial-metrics" and data.get("value") is not None and not evs and cls not in ("estimated", "illustrative"):
        raise DomainError("Financial values need evidence, or classification 'estimated' with a documented method",
                          code="evidence_required", status_code=422)
    if kind == "financial-metrics" and cls == "estimated" and not data.get("method"):
        raise DomainError("Estimated values must document their method", code="method_required", status_code=422)
    if kind == "executives" and body.get("role"):
        role = db.scalar(select(ExecutiveRole).where(ExecutiveRole.name == body["role"])) or ExecutiveRole(name=body["role"][:120])
        db.add(role)
        db.flush()
        data["role_id"] = role.id
    if kind == "signals":
        data["dedupe_key"] = hashlib.sha256(f"{data.get('title','').lower().strip()}|{data.get('signal_date')}".encode()).hexdigest()[:64]
        dup = db.scalar(select(BusinessSignal).where(BusinessSignal.account_id == account_id, BusinessSignal.dedupe_key == data["dedupe_key"]))
        if dup:
            return {**_ser(dup, fields), "duplicate": True}
    obj = model(account_id=account_id, **data)
    if hasattr(obj, "origin"):
        obj.origin = body.get("origin", "manual") if body.get("origin") in ("manual", "agent", "import") else "manual"
    db.add(obj)
    db.flush()
    for ev in evs:
        link_entity(db, ev, etype, obj.id, "supports")
    audit.record(db, f"intelligence.{kind}.create", etype, obj.id, actor_id=user.id, account_id=account_id, payload={**body})
    db.commit()
    return {**_ser(obj, fields), "evidence": evidence_for(db, g, etype, obj.id)}


@router.patch("/{kind}/{item_id}")
def update_kind(account_id: str, kind: str, item_id: str, body: dict, user: User = CurrentUser, db: Session = DB):
    g = require_account(db, user, account_id, AccessLevel.WRITE)
    model, etype, fields = _kind(kind)
    obj = db.get(model, item_id)
    if not obj or obj.account_id != account_id:
        raise NotFound(kind)
    data = _coerce(db, account_id, model, fields, body)
    if data.get("classification") == "human_validated" and g.level not in ("lead",):
        raise DomainError("Only account leaders can mark records human-validated", code="forbidden", status_code=403)
    for k, v in data.items():
        setattr(obj, k, v)
    for ev in _check_evidence(db, account_id, body.get("evidence_ids", [])):
        link_entity(db, ev, etype, obj.id, body.get("relation", "supports"))
    audit.record(db, f"intelligence.{kind}.update", etype, obj.id, actor_id=user.id, account_id=account_id, payload=body)
    db.commit()
    return {**_ser(obj, fields), "evidence": evidence_for(db, g, etype, obj.id)}
