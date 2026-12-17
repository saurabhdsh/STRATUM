from __future__ import annotations

from datetime import date

from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import DB, CurrentUser
from app.commercial import lifecycle, planning
from app.commercial.serialize import hypothesis_out
from app.core.errors import DomainError, NotFound
from app.models import (
    BusinessUnit, LearningProposal, OpportunityHypothesis, PursuitAction, PursuitPlan, User, UserFeedback,
)
from app.models.enums import AccessLevel, FeedbackCategory, values
from app.services import audit
from app.services.authz import require_account

router = APIRouter(prefix="/accounts/{account_id}", tags=["pursuits & governance"])


def _hyp(db, account_id, hid) -> OpportunityHypothesis:
    h = db.get(OpportunityHypothesis, hid)
    if not h or h.account_id != account_id:
        raise NotFound("Hypothesis")
    return h


@router.get("/hypotheses/{hid}/transitions/allowed")
def allowed(account_id: str, hid: str, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id)
    h = _hyp(db, account_id, hid)
    return {"state": h.lifecycle_state, "allowed": lifecycle.allowed_next(h.lifecycle_state)}


@router.post("/hypotheses/{hid}/transition")
def transition(account_id: str, hid: str, body: dict, user: User = CurrentUser, db: Session = DB):
    g = require_account(db, user, account_id, AccessLevel.WRITE)
    h = _hyp(db, account_id, hid)
    lifecycle.transition(db, h, body.get("to_state", ""), actor=user, grant=g, comment=body.get("comment"))
    db.commit()
    return hypothesis_out(db, h, financial=g.financial_access, detail=True)


@router.get("/hypotheses/{hid}/validation-template")
def template(account_id: str, hid: str, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id)
    t = lifecycle.template_for(db, _hyp(db, account_id, hid))
    return {"id": t.id, "name": t.name, "version": t.version, "scope": t.scope, "questions": t.questions}


@router.post("/hypotheses/{hid}/leadership-validations", status_code=201)
def leadership_validation(account_id: str, hid: str, body: dict, user: User = CurrentUser, db: Session = DB):
    g = require_account(db, user, account_id, AccessLevel.WRITE)
    lv = lifecycle.record_validation(db, _hyp(db, account_id, hid), user, g, body)
    db.commit()
    return {"id": lv.id, "outcome": lv.outcome, "template_version": lv.template_version, "review_date": lv.review_date.isoformat()}


@router.post("/hypotheses/{hid}/crm-links", status_code=201)
def link_crm(account_id: str, hid: str, body: dict, user: User = CurrentUser, db: Session = DB):
    g = require_account(db, user, account_id, AccessLevel.WRITE)
    link = lifecycle.link_crm(db, _hyp(db, account_id, hid), body.get("crm_opportunity_id", ""), user, g)
    db.commit()
    return {"id": link.id, "crm_opportunity_id": link.crm_opportunity_id, "qualification_at_link": link.qualification_at_link,
            "note": "Linked to an existing CRM record. STRATUM does not write to CRM without a configured, authorized integration."}


@router.post("/hypotheses/{hid}/plans", status_code=201)
def create_plan(account_id: str, hid: str, body: dict | None = None, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id, AccessLevel.WRITE)
    body = body or {}
    p = planning.generate_plan(db, _hyp(db, account_id, hid), user.id,
                               start=date.fromisoformat(body["start_date"]) if body.get("start_date") else None,
                               qualification_criteria=body.get("qualification_criteria"))
    db.commit()
    return planning.plan_progress(db, p)


@router.get("/plans")
def list_plans(account_id: str, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id)
    out = []
    for p in db.scalars(select(PursuitPlan).where(PursuitPlan.account_id == account_id).order_by(PursuitPlan.created_at.desc())):
        h = db.get(OpportunityHypothesis, p.hypothesis_id)
        pr = planning.plan_progress(db, p)
        out.append({"plan_id": p.id, "hypothesis": {"id": h.id, "code": h.code, "title": h.title, "lifecycle_state": h.lifecycle_state},
                    "status": p.status, "version": p.version, "start_date": p.start_date.isoformat(), "progress_pct": pr["progress_pct"],
                    "phases": pr["phases"]})
    return out


def _plan(db, account_id, pid) -> PursuitPlan:
    p = db.get(PursuitPlan, pid)
    if not p or p.account_id != account_id:
        raise NotFound("Plan")
    return p


@router.get("/plans/{pid}")
def get_plan(account_id: str, pid: str, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id)
    return planning.plan_progress(db, _plan(db, account_id, pid))


@router.patch("/plans/{pid}")
def update_plan(account_id: str, pid: str, body: dict, user: User = CurrentUser, db: Session = DB):
    g = require_account(db, user, account_id, AccessLevel.WRITE)
    p = _plan(db, account_id, pid)
    if "leadership_review_notes" in body:
        if g.level != "lead":
            raise DomainError("Only account leaders record leadership review", code="forbidden", status_code=403)
        p.leadership_review_notes = body["leadership_review_notes"]
    if body.get("status") in ("active", "completed", "cancelled"):
        p.status = body["status"]
    if "owner_user_id" in body:
        p.owner_user_id = body["owner_user_id"]
    audit.record(db, "pursuit_plan.update", "pursuit_plan", p.id, actor_id=user.id, account_id=account_id, payload=body)
    db.commit()
    return planning.plan_progress(db, p)


@router.post("/plans/{pid}/actions", status_code=201)
def add_action(account_id: str, pid: str, body: dict, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id, AccessLevel.WRITE)
    p = _plan(db, account_id, pid)
    if body.get("phase") not in ("first_engagement", "opportunity_creation", "qualification") or not body.get("title"):
        raise DomainError("phase and title are required", code="invalid_action", status_code=422)
    a = PursuitAction(plan_id=p.id, phase=body["phase"], title=body["title"][:400], description=body.get("description", ""),
                      stakeholder_role=body.get("stakeholder_role"), owner_user_id=body.get("owner_user_id"), owner_status="proposed",
                      due_date=date.fromisoformat(body["due_date"]) if body.get("due_date") else None, status="proposed",
                      depends_on=body.get("depends_on", []), sort_order=999)
    db.add(a)
    db.flush()
    audit.record(db, "pursuit_action.create", "pursuit_action", a.id, actor_id=user.id, account_id=account_id, payload=body)
    db.commit()
    return planning.plan_progress(db, p)


@router.patch("/plans/{pid}/actions/{aid}")
def update_action(account_id: str, pid: str, aid: str, body: dict, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id, AccessLevel.WRITE)
    _plan(db, account_id, pid)
    planning.update_action(db, account_id, aid, user.id, body)
    db.commit()
    return planning.plan_progress(db, _plan(db, account_id, pid))


@router.post("/feedback", status_code=201)
def feedback(account_id: str, body: dict, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id)
    if body.get("category") not in values(FeedbackCategory):
        raise DomainError(f"category must be one of {values(FeedbackCategory)}", code="invalid_category", status_code=422)
    f = UserFeedback(account_id=account_id, user_id=user.id, entity_type=body.get("entity_type", ""), entity_id=body.get("entity_id", ""),
                     category=body["category"], comment=body.get("comment"), correction=body.get("correction", {}), status="open")
    db.add(f)
    db.flush()
    audit.record(db, "feedback.create", body.get("entity_type", "unknown"), body.get("entity_id"), actor_id=user.id, account_id=account_id,
                 payload={"category": f.category})
    db.commit()
    return {"id": f.id, "category": f.category, "status": f.status}


@router.get("/feedback")
def list_feedback(account_id: str, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id)
    return [{"id": f.id, "entity_type": f.entity_type, "entity_id": f.entity_id, "category": f.category, "comment": f.comment,
             "correction": f.correction, "status": f.status, "user_id": f.user_id, "created_at": f.created_at.isoformat()}
            for f in db.scalars(select(UserFeedback).where(UserFeedback.account_id == account_id).order_by(UserFeedback.created_at.desc()))]


@router.get("/learning-proposals")
def proposals(account_id: str, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id)
    return [{"id": p.id, "type": p.proposal_type, "payload": {k: v for k, v in p.payload.items() if not k.startswith("_")}, "rationale": p.rationale,
             "feedback_ids": p.feedback_ids, "status": p.status, "reviewed_by": p.reviewed_by}
            for p in db.scalars(select(LearningProposal).where(LearningProposal.account_id == account_id).order_by(LearningProposal.created_at.desc()))]


@router.post("/learning-proposals/{pid}/review")
def review_proposal(account_id: str, pid: str, body: dict, user: User = CurrentUser, db: Session = DB):
    """Authorized human review. Only approved bu_alias proposals change data; other proposal types are advisory."""
    require_account(db, user, account_id, AccessLevel.LEAD)
    p = db.get(LearningProposal, pid)
    if not p or p.account_id != account_id:
        raise NotFound("Proposal")
    if p.status != "proposed":
        raise DomainError("Proposal already reviewed", code="invalid_state", status_code=409)
    decision = body.get("decision")
    if decision not in ("approved", "rejected"):
        raise DomainError("decision must be approved|rejected", code="invalid_decision", status_code=422)
    applied = False
    if decision == "approved" and p.proposal_type == "bu_alias":
        bu = db.get(BusinessUnit, p.payload["business_unit_id"])
        if bu and bu.account_id == account_id and p.payload["alias"] not in (bu.aliases or []):
            bu.aliases = [*(bu.aliases or []), p.payload["alias"]]
            applied = True
    p.status, p.reviewed_by = decision, user.id
    for fid in p.feedback_ids or []:
        f = db.get(UserFeedback, fid)
        if f and f.status == "open":
            f.status = "actioned" if decision == "approved" else "reviewed"
    audit.record(db, "learning_proposal.review", "learning_proposal", p.id, actor_id=user.id, account_id=account_id,
                 payload={"decision": decision, "applied": applied})
    db.commit()
    return {"id": p.id, "status": p.status, "applied": applied}
