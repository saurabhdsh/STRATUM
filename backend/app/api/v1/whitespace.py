from __future__ import annotations

import hashlib
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import DB, CurrentUser
from app.commercial import scoring, whitespace
from app.commercial.matching import Matcher
from app.commercial.serialize import candidate_out, hypothesis_out
from app.commercial.validation import apply_validation
from app.core.errors import DomainError, NotFound
from app.models import (
    BusinessUnit, Capability, LifecycleTransition, OpportunityHypothesis, OpportunityScore, ScoringPolicy, ServicePractice, User,
    WhitespaceCandidate,
)
from app.models.enums import AccessLevel
from app.services import audit
from app.services.authz import require_account, require_permission

router = APIRouter(tags=["whitespace & opportunities"])
A = "/accounts/{account_id}"


def _hyp(db, account_id, hid) -> OpportunityHypothesis:
    h = db.get(OpportunityHypothesis, hid)
    if not h or h.account_id != account_id:
        raise NotFound("Hypothesis")
    return h


@router.post(A + "/whitespace/discover")
def discover(account_id: str, body: dict | None = None, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id, AccessLevel.WRITE)
    body = body or {}
    res = whitespace.discover(db, account_id, business_unit_id=body.get("business_unit_id"), practice_id=body.get("practice_id"))
    audit.record(db, "whitespace.discover", "account", account_id, actor_id=user.id, account_id=account_id,
                 payload={k: v for k, v in res.items() if not k.endswith("_ids")})
    db.commit()
    return res


@router.get(A + "/whitespace/candidates")
def candidates(account_id: str, whitespace_class: str | None = None, status: str | None = None, business_unit_id: str | None = None,
               practice_id: str | None = None, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id)
    q = select(WhitespaceCandidate).where(WhitespaceCandidate.account_id == account_id)
    for col, v in ((WhitespaceCandidate.whitespace_class, whitespace_class), (WhitespaceCandidate.status, status),
                   (WhitespaceCandidate.business_unit_id, business_unit_id), (WhitespaceCandidate.practice_id, practice_id)):
        if v:
            q = q.where(col == v)
    return [candidate_out(c) for c in db.scalars(q.order_by(WhitespaceCandidate.created_at))]


@router.post(A + "/whitespace/candidates/{cid}/status")
def candidate_status(account_id: str, cid: str, body: dict, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id, AccessLevel.WRITE)
    c = db.get(WhitespaceCandidate, cid)
    if not c or c.account_id != account_id:
        raise NotFound("Candidate")
    if body.get("status") not in ("dismissed", "candidate", "needs_validation"):
        raise DomainError("status must be dismissed|candidate|needs_validation", code="invalid_status", status_code=422)
    if not body.get("comment"):
        raise DomainError("comment is required", code="comment_required", status_code=422)
    c.status = body["status"]
    audit.record(db, "whitespace_candidate.status", "whitespace_candidate", c.id, actor_id=user.id, account_id=account_id, payload=body)
    db.commit()
    return candidate_out(c)


@router.get(A + "/hypotheses")
def list_hypotheses(account_id: str, whitespace_class: str | None = None, business_unit_id: str | None = None, practice_id: str | None = None,
                    lifecycle_state: str | None = None, offering_id: str | None = None, view: str | None = Query(None, description="incomplete | low_confidence | unresolved_coverage"),
                    include_duplicates: bool = False, sort: str = "priority", limit: int = 200, offset: int = 0,
                    user: User = CurrentUser, db: Session = DB):
    g = require_account(db, user, account_id)
    q = select(OpportunityHypothesis).where(OpportunityHypothesis.account_id == account_id)
    if not include_duplicates:
        q = q.where(OpportunityHypothesis.duplicate_of.is_(None))
    for col, v in ((OpportunityHypothesis.whitespace_class, whitespace_class), (OpportunityHypothesis.business_unit_id, business_unit_id),
                   (OpportunityHypothesis.practice_id, practice_id), (OpportunityHypothesis.lifecycle_state, lifecycle_state)):
        if v:
            q = q.where(col == v)
    hs = list(db.scalars(q))
    if offering_id:
        hs = [h for h in hs if any(m.get("offering_id") == offering_id for m in (h.offering_matches or []))]
    rows = [hypothesis_out(db, h, financial=g.financial_access) for h in hs]
    if view == "incomplete":
        rows = [r for r in rows if not r["score"] or r["score"]["status"] in ("incomplete", "provisional")]
    elif view == "low_confidence":
        rows = [r for r in rows if r["score"] and (r["score"]["evidence_confidence"] is None or r["score"]["evidence_confidence"] < 50)]
    elif view == "unresolved_coverage":
        rows = [r for r in rows if r["tcs_presence"] == "unknown"]
    key = {"priority": lambda r: -((r["score"] or {}).get("effective_priority") or -1),
           "right_to_win": lambda r: -((r["score"] or {}).get("right_to_win") or -1),
           "recent": lambda r: r["updated_at"] or ""}.get(sort)
    if key:
        rows.sort(key=key, reverse=(sort == "recent"))
    return {"total": len(rows), "items": rows[offset: offset + min(limit, 500)],
            "label": "AI hypotheses and whitespace are not CRM pipeline and are never summed with it."}


@router.get(A + "/hypotheses/compare")
def compare(account_id: str, ids: str, user: User = CurrentUser, db: Session = DB):
    g = require_account(db, user, account_id)
    return [hypothesis_out(db, _hyp(db, account_id, i), financial=g.financial_access, detail=True) for i in ids.split(",")[:6]]


@router.get(A + "/hypotheses/{hid}")
def get_hypothesis(account_id: str, hid: str, user: User = CurrentUser, db: Session = DB):
    g = require_account(db, user, account_id)
    h = _hyp(db, account_id, hid)
    d = hypothesis_out(db, h, financial=g.financial_access, detail=True)
    d["capability_matches"] = [m.as_dict() for m in Matcher(db, account_id).match(h.business_problem, top_k=5)]
    return d


@router.post(A + "/hypotheses", status_code=201)
def create_hypothesis(account_id: str, body: dict, user: User = CurrentUser, db: Session = DB):
    """Human-authored hypothesis (origin=human). Still subject to evidence review and lifecycle gates."""
    require_account(db, user, account_id, AccessLevel.WRITE)
    for k in ("title", "business_problem", "business_unit_id"):
        if not body.get(k):
            raise DomainError(f"'{k}' is required", code="missing_field", status_code=422)
    bu = db.get(BusinessUnit, body["business_unit_id"])
    if not bu or bu.account_id != account_id:
        raise NotFound("Business unit")
    if body.get("practice_id") and not db.get(ServicePractice, body["practice_id"]):
        raise NotFound("Practice")
    for c in body.get("capability_ids", []):
        cap = db.get(Capability, c)
        if not cap or not cap.approved:
            raise DomainError("Capabilities must come from the approved catalog", code="unsupported_capability", status_code=422)
    n = (db.scalar(select(func.count()).select_from(OpportunityHypothesis)) or 0) + 1
    h = OpportunityHypothesis(account_id=account_id, code=f"HYP-{n:05d}", business_unit_id=bu.id, practice_id=body.get("practice_id"),
                              whitespace_class=body.get("whitespace_class", "capability"), title=body["title"][:400], business_problem=body["business_problem"],
                              priority_id=body.get("priority_id"), capability_ids=body.get("capability_ids", []),
                              supporting_evidence_ids=body.get("supporting_evidence_ids", []), assumptions=body.get("assumptions", []),
                              classification="unverified", origin="human", owner_user_id=user.id, lifecycle_state="hypothesis_generated",
                              dedupe_key=hashlib.sha256(f"human|{account_id}|{body['title'].lower()}".encode()).hexdigest()[:40])
    db.add(h)
    db.flush()
    db.add(LifecycleTransition(hypothesis_id=h.id, from_state="discovered", to_state="hypothesis_generated", actor_id=user.id, actor_type="user",
                               comment="Created manually"))
    audit.record(db, "hypothesis.create", "opportunity_hypothesis", h.id, actor_id=user.id, account_id=account_id)
    db.commit()
    return hypothesis_out(db, h, financial=True, detail=True)


@router.patch(A + "/hypotheses/{hid}")
def update_hypothesis(account_id: str, hid: str, body: dict, user: User = CurrentUser, db: Session = DB):
    g = require_account(db, user, account_id, AccessLevel.WRITE)
    h = _hyp(db, account_id, hid)
    if any(k in body for k in ("value_low", "value_high")):
        if not g.financial_access:
            raise DomainError("Financial access required", code="forbidden", status_code=403)
        cls = body.get("value_classification", "estimated")
        if cls not in ("estimated", "illustrative", "source_backed", "human_validated"):
            raise DomainError("Hypothesis values cannot be 'actual'; use estimated/illustrative/source_backed/human_validated",
                              code="invalid_value_classification", status_code=422)
        if not body.get("value_method") or not body.get("value_currency") or not body.get("value_period"):
            raise DomainError("Estimates require method, currency and time period", code="estimate_incomplete", status_code=422)
        try:
            lo = Decimal(str(body["value_low"])) if body.get("value_low") is not None else None
            hi = Decimal(str(body["value_high"])) if body.get("value_high") is not None else None
        except InvalidOperation:
            raise DomainError("Invalid amount", code="invalid_amount", status_code=422)
        if lo is not None and hi is not None and lo > hi:
            raise DomainError("value_low exceeds value_high", code="invalid_range", status_code=422)
        h.value_low, h.value_high, h.value_currency = lo, hi, body["value_currency"].upper()[:3]
        h.value_period, h.value_method, h.value_classification = body["value_period"], body["value_method"], cls
        h.value_assumptions = body.get("value_assumptions", [])
    for k in ("owner_user_id", "next_action", "assumptions", "risks", "supporting_evidence_ids", "contradicting_evidence_ids"):
        if k in body:
            setattr(h, k, body[k])
    h.version += 1
    audit.record(db, "hypothesis.update", "opportunity_hypothesis", h.id, actor_id=user.id, account_id=account_id,
                 payload={k: str(v) for k, v in body.items()})
    db.commit()
    return hypothesis_out(db, h, financial=g.financial_access, detail=True)


@router.post(A + "/hypotheses/{hid}/merge")
def merge(account_id: str, hid: str, body: dict, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id, AccessLevel.WRITE)
    h, into = _hyp(db, account_id, hid), _hyp(db, account_id, body.get("into", ""))
    if h.id == into.id:
        raise DomainError("Cannot merge into itself", code="invalid_merge", status_code=422)
    h.duplicate_of = into.id
    into.supporting_evidence_ids = sorted(set(into.supporting_evidence_ids or []) | set(h.supporting_evidence_ids or []))
    into.contradicting_evidence_ids = sorted(set(into.contradicting_evidence_ids or []) | set(h.contradicting_evidence_ids or []))
    audit.record(db, "hypothesis.merge", "opportunity_hypothesis", h.id, actor_id=user.id, account_id=account_id, payload={"into": into.id})
    db.commit()
    return {"merged": h.code, "into": into.code}


@router.post(A + "/hypotheses/{hid}/split")
def split(account_id: str, hid: str, user: User = CurrentUser, db: Session = DB):
    """Undo a duplicate marking (human split control)."""
    require_account(db, user, account_id, AccessLevel.WRITE)
    h = _hyp(db, account_id, hid)
    prev, h.duplicate_of = h.duplicate_of, None
    audit.record(db, "hypothesis.split", "opportunity_hypothesis", h.id, actor_id=user.id, account_id=account_id, payload={"was_duplicate_of": prev})
    db.commit()
    return {"code": h.code, "duplicate_of": None}


@router.post(A + "/hypotheses/{hid}/score")
def score_one(account_id: str, hid: str, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id, AccessLevel.WRITE)
    s = scoring.score_hypothesis(db, _hyp(db, account_id, hid))
    db.commit()
    from app.commercial.serialize import score_out
    return score_out(s)


@router.get(A + "/hypotheses/{hid}/scores")
def score_history(account_id: str, hid: str, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id)
    _hyp(db, account_id, hid)
    from app.commercial.serialize import score_out
    return [score_out(s) | {"is_current": s.is_current} for s in db.scalars(select(OpportunityScore).where(
        OpportunityScore.hypothesis_id == hid).order_by(OpportunityScore.created_at))]


@router.post(A + "/hypotheses/{hid}/validate")
def validate_one(account_id: str, hid: str, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id, AccessLevel.WRITE)
    r = apply_validation(db, _hyp(db, account_id, hid))
    db.commit()
    return r


@router.post(A + "/scores/recompute")
def recompute(account_id: str, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id, AccessLevel.WRITE)
    return scoring.score_account(db, account_id)


@router.post(A + "/scores/scenario")
def scenario(account_id: str, body: dict, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id)
    return scoring.scenario(db, account_id, body.get("weights", {}))


def _policy_out(p: ScoringPolicy) -> dict:
    return {"id": p.id, "name": p.name, "version": p.version, "weights": p.weights, "rubrics": p.rubrics, "confidence_weights": p.confidence_weights,
            "required_factors": p.required_factors, "status": p.status, "is_active": p.is_active, "approved_by": p.approved_by,
            "approved_at": p.approved_at.isoformat() if p.approved_at else None, "notes": p.notes}


@router.get("/scoring/policies")
def policies(user: User = CurrentUser, db: Session = DB):
    return [_policy_out(p) for p in db.scalars(select(ScoringPolicy).order_by(ScoringPolicy.version))]


@router.post("/scoring/policies", status_code=201)
def propose(body: dict, user: User = CurrentUser, db: Session = DB):
    if user.role != "admin":
        require_permission(user, "policy:propose")
    p = scoring.propose_policy(db, user.id, body.get("weights", {}), body.get("notes", ""))
    audit.record(db, "scoring_policy.propose", "scoring_policy", p.id, actor_id=user.id, payload={"weights": p.weights})
    db.commit()
    return _policy_out(p)


@router.post("/scoring/policies/{pid}/approve")
def approve(pid: str, user: User = CurrentUser, db: Session = DB):
    require_permission(user, "policy:approve")
    p = scoring.approve_policy(db, user.id, pid)
    audit.record(db, "scoring_policy.approve", "scoring_policy", p.id, actor_id=user.id, payload={"version": p.version})
    db.commit()
    return _policy_out(p)
