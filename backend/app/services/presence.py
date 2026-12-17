"""Account presence & coverage (Stage 2). Lack of evidence is never treated as verified absence.

Coverage state per BU x practice:
- confirmed_presence: active engagement, or recognized revenue within the lookback window, for that BU x practice
- limited_presence:   only ended engagements or revenue older than the window
- verified_absent:    a human-validated presence assertion of absence (evidence key presence:<bu>:<practice> = absent)
- unknown:            anything else (including no data at all)
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import DomainError, NotFound
from app.knowledge.evidence import create_evidence
from app.models import AccountRevenue, BusinessUnit, Engagement, EvidenceRecord, ServicePractice

LOOKBACK_DAYS = 730


def presence_key(bu_id: str, practice_id: str) -> str:
    return f"presence:{bu_id}:{practice_id}"


def coverage(db: Session, account_id: str, today: date | None = None) -> dict:
    today = today or date.today()
    window_start = today - timedelta(days=LOOKBACK_DAYS)
    cells: dict[tuple[str, str], dict] = defaultdict(lambda: {"engagements": [], "revenue": defaultdict(lambda: Decimal("0")),
                                                              "historical": False, "validated": None})
    for e in db.scalars(select(Engagement).where(Engagement.account_id == account_id)):
        if not e.business_unit_id or not e.practice_id:
            continue
        c = cells[(e.business_unit_id, e.practice_id)]
        active = e.status == "active" and (e.end_date is None or e.end_date >= today)
        c["engagements"].append({"id": e.id, "name": e.name, "active": active, "classification": e.classification})
        if not active:
            c["historical"] = True
    for r in db.scalars(select(AccountRevenue).where(AccountRevenue.account_id == account_id)):
        if not r.business_unit_id or not r.practice_id:
            continue
        c = cells[(r.business_unit_id, r.practice_id)]
        if r.period_end >= window_start:
            c["revenue"][r.currency] += r.amount
        else:
            c["historical"] = True
    for ev in db.scalars(select(EvidenceRecord).where(EvidenceRecord.account_id == account_id, EvidenceRecord.assertion_key.like("presence:%"),
                                                      EvidenceRecord.classification == "human_validated")):
        _, bu, pr = ev.assertion_key.split(":", 2)
        cells[(bu, pr)]["validated"] = {"value": ev.assertion_value, "evidence_id": ev.id, "date": ev.created_at.isoformat()}
    out = []
    for (bu, pr), c in cells.items():
        out.append({"business_unit_id": bu, "practice_id": pr, "state": _state(c),
                    "engagements": c["engagements"], "recent_revenue": {k: str(v) for k, v in c["revenue"].items()},
                    "validated": c["validated"]})
    has_revenue = db.scalar(select(AccountRevenue.id).where(AccountRevenue.account_id == account_id).limit(1)) is not None
    has_eng = db.scalar(select(Engagement.id).where(Engagement.account_id == account_id).limit(1)) is not None
    return {"cells": out, "default_state": "unknown", "data_availability": {"revenue": has_revenue, "engagements": has_eng},
            "rules": __doc__.strip().splitlines()[2:7]}


def _state(c) -> str:
    v = c["validated"]
    if v and v["value"] == "absent":
        return "verified_absent"
    if any(e["active"] for e in c["engagements"]) or any(a > 0 for a in c["revenue"].values()):
        return "confirmed_presence"
    if v and v["value"] == "present":
        return "confirmed_presence"
    if c["historical"] or c["engagements"]:
        return "limited_presence"
    return "unknown"


def cell_state(cov: dict, bu_id: str, practice_id: str) -> str:
    for c in cov["cells"]:
        if c["business_unit_id"] == bu_id and c["practice_id"] == practice_id:
            return c["state"]
    return "unknown"


def validate_presence(db: Session, account_id: str, user_id: str, bu_id: str, practice_id: str, value: str, comment: str) -> EvidenceRecord:
    if value not in ("absent", "present"):
        raise DomainError("value must be 'absent' or 'present'", code="invalid_value", status_code=422)
    bu = db.get(BusinessUnit, bu_id)
    pr = db.get(ServicePractice, practice_id)
    if not bu or bu.account_id != account_id or not pr:
        raise NotFound("Business unit or practice")
    ev = create_evidence(db, account_id=account_id, actor_id=user_id, source_type="human_validation", source_name="Account leader presence validation",
                         assertion=f"TCS presence in {bu.name} x {pr.name} is {value}", assertion_key=presence_key(bu_id, practice_id),
                         assertion_value=value, excerpt=comment, classification="human_validated", extraction_method="manual",
                         links=[{"entity_type": "business_unit", "entity_id": bu_id}])
    db.commit()
    return ev


def revenue_summary(db: Session, account_id: str) -> dict:
    rows = list(db.scalars(select(AccountRevenue).where(AccountRevenue.account_id == account_id)))
    if not rows:
        return {"status": "unknown", "amount_by_currency": {}, "note": "No verified TCS revenue has been supplied. Revenue is UNKNOWN, not zero."}
    by_cur: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    periods = set()
    for r in rows:
        by_cur[r.currency] += r.amount
        periods.add((r.period_start.isoformat(), r.period_end.isoformat()))
    return {"status": "actual", "amount_by_currency": {k: str(v) for k, v in by_cur.items()}, "periods": sorted(periods),
            "rows": len(rows), "classification": "actual", "note": "Sum of supplied recognized revenue rows across listed periods."}
