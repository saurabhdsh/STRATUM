"""30-45-60-day pursuit plans. Template generation uses the hypothesis context; people are named only when they are
verified executives. Owners and milestones remain 'proposed' until accepted."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import utcnow
from app.core.errors import DomainError, NotFound
from app.models import BusinessUnit, Capability, Executive, OpportunityHypothesis, PursuitAction, PursuitPlan, ServicePractice
from app.services import audit, competition

PHASES = [("first_engagement", 0, 30), ("opportunity_creation", 31, 45), ("qualification", 46, 60)]
DEFAULT_QUALIFICATION_CRITERIA = ["Executive sponsor confirmed", "Budget identified", "Timing and decision date agreed",
                                  "Decision process and stakeholders mapped", "Competitive position assessed"]
PLANNABLE = {"hypothesis_generated", "evidence_reviewed", "account_leader_review", "pursuit_approved", "customer_validated", "crm_opportunity_created_or_linked"}


def generate_plan(db: Session, h: OpportunityHypothesis, user_id: str | None, start: date | None = None,
                  qualification_criteria: list[str] | None = None) -> PursuitPlan:
    if h.lifecycle_state not in PLANNABLE:
        raise DomainError(f"Plans cannot be generated in state {h.lifecycle_state}", code="invalid_state", status_code=409)
    start = start or date.today()
    bu = db.get(BusinessUnit, h.business_unit_id) if h.business_unit_id else None
    caps = [db.get(Capability, c) for c in h.capability_ids or []]
    caps = [c for c in caps if c]
    practice = db.get(ServicePractice, h.practice_id).name if h.practice_id else "the relevant practice"
    bu_name = bu.name if bu else "the business unit"
    cap_name = caps[0].name if caps else "the proposed solution"
    execs = list(db.scalars(select(Executive).where(Executive.account_id == h.account_id, Executive.business_unit_id == h.business_unit_id,
                                                    Executive.classification.in_(["source_backed", "human_validated"]))))
    sponsor = f"person:{execs[0].full_name}" if execs else f"role:{bu_name} business leader (to be identified)"
    problem = h.business_problem.split(".")[0][:160] if h.business_problem else h.title
    offering = (h.offering_matches or [{}])[0].get("name")
    sessions = h.engagement_recommendations or []
    comp = competition.hypothesis_context(db, h.account_id, h.business_unit_id, h.practice_id, h.related_crm_opportunity_ids or [])
    incumbents = [f"{p['competitor']}" + (f" (contract ends {p['contract_end']})" if p["contract_end"] else "")
                  for p in comp["same_cell"] if p["relationship"] in ("incumbent", "competing_bid")]
    incumbents += [f"{c['competitor']} (named on {c['crm_id']})" for c in comp["crm_named"]]
    actions = [
        ("first_engagement", f"Confirm the problem '{problem}' with {bu_name} stakeholders", sponsor, 7, False),
        ("first_engagement", f"Map stakeholder roles and access path for {bu_name}", "role:Client partner", 10, False),
        ("first_engagement", f"Validate current TCS presence in {bu_name} x {practice}", "role:Account leader", 14, False),
        ("first_engagement", f"Hold discovery session aligning {cap_name}{f' and {offering}' if offering else ''} to the stated priority", sponsor, 25, False),
        ("opportunity_creation", f"Draft solution hypothesis and target outcomes for {cap_name}", f"role:{practice} solution lead", 35, False),
        ("opportunity_creation", "Run value workshop and build preliminary business case (assumptions documented)", "role:Account leader", 40, False),
    ]
    if sessions:
        for r in sessions:
            actions.append(("opportunity_creation", f"Run {r['title']} (format and agenda to be confirmed by the account team)",
                            f"role:{practice} solution lead", 38, False))
    else:
        actions.append(("opportunity_creation", f"Demonstrate {offering or 'relevant accelerator / reference engagement'}",
                        f"role:{practice} solution lead", 44, False))
    if incumbents:
        actions.append(("opportunity_creation", "Assess competitive position against recorded incumbents/competitors: " + "; ".join(incumbents[:4]),
                        "role:Account leader", 42, False))
    for i, crit in enumerate(qualification_criteria or DEFAULT_QUALIFICATION_CRITERIA):
        actions.append(("qualification", crit, "role:Account leader", 48 + i * 2, True))
    actions.append(("qualification", "Review against CRM qualification criteria and decide on CRM progression", "role:Account leader", 60, True))
    order = {p: i for i, (p, _, _) in enumerate(PHASES)}
    actions.sort(key=lambda a: (order[a[0]], a[3]))
    version = 1 + len(list(db.scalars(select(PursuitPlan).where(PursuitPlan.hypothesis_id == h.id))))
    plan = PursuitPlan(hypothesis_id=h.id, account_id=h.account_id, start_date=start, status="proposed", owner_user_id=h.owner_user_id,
                       generation_method="template", version=version)
    db.add(plan)
    db.flush()
    prev = None
    for i, (phase, title, role, day, qual) in enumerate(actions):
        a = PursuitAction(plan_id=plan.id, phase=phase, title=title[:400], stakeholder_role=role, due_date=start + timedelta(days=day),
                          owner_user_id=h.owner_user_id, owner_status="proposed", status="proposed", sort_order=i,
                          is_qualification_criterion=qual, depends_on=[prev] if prev and phase != "first_engagement" else [])
        db.add(a)
        db.flush()
        prev = a.id
    audit.record(db, "pursuit_plan.generate", "pursuit_plan", plan.id, actor_id=user_id, account_id=h.account_id,
                 payload={"hypothesis": h.code, "actions": len(actions)})
    db.flush()
    return plan


ACTION_STATUSES = {"proposed", "accepted", "in_progress", "blocked", "done", "cancelled"}


def update_action(db: Session, account_id: str, action_id: str, user_id: str, body: dict) -> PursuitAction:
    a = db.get(PursuitAction, action_id)
    plan = db.get(PursuitPlan, a.plan_id) if a else None
    if not a or plan.account_id != account_id:
        raise NotFound("Action")
    if "status" in body:
        if body["status"] not in ACTION_STATUSES:
            raise DomainError("Invalid status", code="invalid_status", status_code=422)
        if body["status"] == "in_progress":
            for dep in a.depends_on or []:
                d = db.get(PursuitAction, dep)
                if d and d.status not in ("done", "cancelled"):
                    raise DomainError(f"Dependency '{d.title}' is not done", code="dependency_open", status_code=409)
        if body["status"] == "blocked" and not body.get("blocker"):
            raise DomainError("Describe the blocker", code="blocker_required", status_code=422)
        a.status = body["status"]
        if a.status == "done":
            a.completed_at, a.progress = utcnow(), 100
    for k in ("blocker", "escalated", "progress", "description"):
        if k in body:
            setattr(a, k, body[k])
    if "owner_user_id" in body:
        a.owner_user_id, a.owner_status = body["owner_user_id"], "proposed"
    if body.get("accept_owner"):
        a.owner_status = "accepted"
    if "due_date" in body:
        a.due_date = date.fromisoformat(body["due_date"])
    if plan.status == "proposed" and a.status in ("accepted", "in_progress", "done"):
        plan.status = "active"
    audit.record(db, "pursuit_action.update", "pursuit_action", a.id, actor_id=user_id, account_id=account_id, payload=body)
    db.flush()
    return a


def plan_progress(db: Session, plan: PursuitPlan) -> dict:
    acts = list(db.scalars(select(PursuitAction).where(PursuitAction.plan_id == plan.id).order_by(PursuitAction.sort_order)))
    today = date.today()
    by_phase = {}
    for p, _, _ in PHASES:
        ps = [a for a in acts if a.phase == p]
        by_phase[p] = {"total": len(ps), "done": sum(a.status == "done" for a in ps), "blocked": sum(a.status == "blocked" for a in ps),
                       "overdue": sum(1 for a in ps if a.due_date and a.due_date < today and a.status not in ("done", "cancelled"))}
    done = sum(a.status == "done" for a in acts)
    return {"plan_id": plan.id, "status": plan.status, "progress_pct": round(100 * done / len(acts), 1) if acts else 0, "phases": by_phase,
            "actions": [{"id": a.id, "phase": a.phase, "title": a.title, "stakeholder_role": a.stakeholder_role, "owner_user_id": a.owner_user_id,
                         "owner_status": a.owner_status, "due_date": a.due_date.isoformat() if a.due_date else None, "status": a.status,
                         "blocker": a.blocker, "escalated": a.escalated, "progress": a.progress, "depends_on": a.depends_on,
                         "is_qualification_criterion": a.is_qualification_criterion} for a in acts]}
