"""Opportunity lifecycle and commercial governance.

Discovered -> Hypothesis Generated -> Evidence Reviewed -> Account Leader Review -> Pursuit Approved -> Customer Validated
-> CRM Opportunity Created or Linked -> Qualification Confirmed -> Won / Lost / Deferred   (+ Rejected; reopen to Hypothesis Generated)

AI/agents may only perform Discovered -> Hypothesis Generated. No state can be skipped. Qualification is confirmed only from the
CRM record's own qualification state (preserved on import); the platform never writes CRM without a configured integration.
"""
from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.commercial.validation import apply_validation
from app.core.errors import DomainError, Forbidden, NotFound
from app.models import (
    CrmOpportunity, HypothesisCrmLink, LeadershipValidation, LifecycleTransition, OpportunityHypothesis, User, ValidationQuestionTemplate,
)
from app.services import audit
from app.services.authz import AccountGrant

S = {
    "discovered": ["hypothesis_generated"],
    "hypothesis_generated": ["evidence_reviewed"],
    "evidence_reviewed": ["account_leader_review"],
    "account_leader_review": ["pursuit_approved"],
    "pursuit_approved": ["customer_validated"],
    "customer_validated": ["crm_opportunity_created_or_linked"],
    "crm_opportunity_created_or_linked": ["qualification_confirmed"],
    "qualification_confirmed": ["won", "lost", "deferred"],
}
TERMINAL = {"won", "lost"}
LEAD_ONLY = {"pursuit_approved", "customer_validated", "qualification_confirmed", "won", "lost"}


class TransitionBlocked(DomainError):
    def __init__(self, msg: str, details: dict | None = None):
        super().__init__(msg, code="transition_blocked", status_code=409, details=details)


def allowed_next(state: str) -> list[str]:
    nxt = list(S.get(state, []))
    if state not in TERMINAL and state not in ("rejected", "deferred"):
        nxt += ["rejected", "deferred"]
    if state in ("rejected", "deferred"):
        nxt.append("hypothesis_generated")  # reopen without erasing history
    return nxt


def transition(db: Session, h: OpportunityHypothesis, to_state: str, *, actor: User | None, grant: AccountGrant | None,
               comment: str | None = None, actor_type: str = "user") -> OpportunityHypothesis:
    frm = h.lifecycle_state
    if to_state not in allowed_next(frm):
        raise TransitionBlocked(f"Transition {frm} -> {to_state} is not allowed", {"allowed": allowed_next(frm)})
    if actor_type != "user":
        if not (frm == "discovered" and to_state == "hypothesis_generated"):
            raise Forbidden("AI agents cannot perform human validation transitions")
    else:
        if grant is None or grant.level not in ("write", "lead"):
            raise Forbidden("Write access to the account is required")
        if (to_state in LEAD_ONLY or frm in ("rejected", "deferred")) and grant.level != "lead":
            raise Forbidden(f"Only account leaders can move to '{to_state}'")
        if to_state in ("rejected", "deferred") and not comment:
            raise TransitionBlocked("A comment is required to reject or defer")
    if to_state == "evidence_reviewed":
        v = apply_validation(db, h)
        if v["status"] == "blocked":
            raise TransitionBlocked("Validation has critical findings", {"findings": v["findings"]})
    if to_state == "pursuit_approved":
        ok = db.scalar(select(LeadershipValidation).where(LeadershipValidation.hypothesis_id == h.id, LeadershipValidation.outcome == "approved")
                       .order_by(LeadershipValidation.created_at.desc()).limit(1))
        if not ok:
            raise TransitionBlocked("An approved leadership validation is required before pursuit approval")
    if to_state == "customer_validated" and not comment:
        raise TransitionBlocked("Record how the customer validated the problem (comment required)")
    if to_state == "crm_opportunity_created_or_linked":
        if not db.scalar(select(HypothesisCrmLink).where(HypothesisCrmLink.hypothesis_id == h.id).limit(1)):
            raise TransitionBlocked("Link an existing CRM opportunity first (CRM writes require a configured integration)")
    if to_state == "qualification_confirmed":
        links = list(db.scalars(select(HypothesisCrmLink).where(HypothesisCrmLink.hypothesis_id == h.id)))
        quals = [db.get(CrmOpportunity, l.crm_opportunity_id) for l in links]
        if not any(o and o.qualification_state == "qualified" for o in quals):
            raise TransitionBlocked("No linked CRM opportunity is qualified in the latest CRM snapshot; qualification follows the CRM process")
    h.lifecycle_state = to_state
    db.add(LifecycleTransition(hypothesis_id=h.id, from_state=frm, to_state=to_state, actor_id=actor.id if actor else "system",
                               actor_type=actor_type, comment=comment))
    audit.record(db, "lifecycle.transition", "opportunity_hypothesis", h.id, actor_id=actor.id if actor else None, actor_type=actor_type,
                 account_id=h.account_id, payload={"from": frm, "to": to_state, "comment": comment})
    db.flush()
    return h


def template_for(db: Session, h: OpportunityHypothesis) -> ValidationQuestionTemplate:
    ts = list(db.scalars(select(ValidationQuestionTemplate).where(ValidationQuestionTemplate.is_active.is_(True))))
    def specificity(t):
        sc = t.scope or {}
        if sc.get("account_id") and sc["account_id"] != h.account_id:
            return -1
        if sc.get("business_unit_id") and sc["business_unit_id"] != h.business_unit_id:
            return -1
        if sc.get("stage") and sc["stage"] != h.lifecycle_state:
            return -1
        return len(sc)
    ts = [t for t in ts if specificity(t) >= 0]
    if not ts:
        raise DomainError("No active validation template", code="no_template", status_code=409)
    return max(ts, key=lambda t: (specificity(t), t.version))


def record_validation(db: Session, h: OpportunityHypothesis, reviewer: User, grant: AccountGrant, body: dict) -> LeadershipValidation:
    if grant.level != "lead":
        raise Forbidden("Only account leaders can record leadership validation")
    t = template_for(db, h)
    answers = {a["key"]: a for a in body.get("answers", [])}
    missing = [q["key"] for q in t.questions if q.get("required") and q["key"] not in answers]
    if missing:
        raise DomainError(f"Missing answers: {missing}", code="incomplete_validation", status_code=422)
    for a in answers.values():
        if a.get("answer") not in ("yes", "no", "partial", "unknown"):
            raise DomainError("answer must be yes|no|partial|unknown", code="invalid_answer", status_code=422)
    outcome = body.get("outcome")
    if outcome not in ("approved", "rejected", "needs_info"):
        raise DomainError("outcome must be approved|rejected|needs_info", code="invalid_outcome", status_code=422)
    if outcome == "approved" and any(a["answer"] in ("no", "unknown") for a in answers.values()):
        raise DomainError("Cannot approve while any answer is 'no' or 'unknown'", code="approval_blocked", status_code=409)
    if outcome == "approved" and h.lifecycle_state != "account_leader_review":
        raise DomainError("Approval is recorded during Account Leader Review", code="invalid_state", status_code=409)
    lv = LeadershipValidation(hypothesis_id=h.id, template_id=t.id, template_version=t.version, reviewer_id=reviewer.id,
                              answers=[answers[q["key"]] | {"question": q["text"]} for q in t.questions if q["key"] in answers],
                              outcome=outcome, comments=body.get("comments"), follow_ups=body.get("follow_ups", []),
                              review_date=date.fromisoformat(body["review_date"]) if body.get("review_date") else date.today())
    db.add(lv)
    audit.record(db, "leadership_validation.record", "opportunity_hypothesis", h.id, actor_id=reviewer.id, account_id=h.account_id,
                 payload={"outcome": outcome, "template_version": t.version})
    db.flush()
    return lv


def link_crm(db: Session, h: OpportunityHypothesis, crm_opportunity_id: str, user: User, grant: AccountGrant) -> HypothesisCrmLink:
    if grant.level not in ("write", "lead"):
        raise Forbidden("Write access required")
    o = db.get(CrmOpportunity, crm_opportunity_id)
    if not o or o.account_id != h.account_id:
        raise NotFound("CRM opportunity")
    if h.lifecycle_state not in ("customer_validated", "crm_opportunity_created_or_linked", "qualification_confirmed"):
        raise TransitionBlocked("CRM linkage happens after customer validation")
    link = db.scalar(select(HypothesisCrmLink).where(HypothesisCrmLink.hypothesis_id == h.id, HypothesisCrmLink.crm_opportunity_id == o.id))
    if not link:
        link = HypothesisCrmLink(hypothesis_id=h.id, crm_opportunity_id=o.id, linked_by=user.id, pipeline_at_link=o.amount,
                                 qualification_at_link=o.qualification_state)
        db.add(link)
    if o.id not in (h.related_crm_opportunity_ids or []):
        h.related_crm_opportunity_ids = [*(h.related_crm_opportunity_ids or []), o.id]
    audit.record(db, "hypothesis.link_crm", "opportunity_hypothesis", h.id, actor_id=user.id, account_id=h.account_id,
                 payload={"crm_opportunity_id": o.id, "crm_id": o.crm_id, "qualification_at_link": o.qualification_state})
    db.flush()
    return link
