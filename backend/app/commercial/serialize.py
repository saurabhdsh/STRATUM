from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.services import competition
from app.models import (
    BusinessUnit, Capability, LeadershipValidation, LifecycleTransition, OpportunityHypothesis, OpportunityScore, PursuitPlan, ServicePractice,
    WhitespaceCandidate,
)

LABEL = "AI hypothesis - not CRM pipeline"


def _s(x):
    return str(x) if x is not None else None


def score_out(s: OpportunityScore | None) -> dict | None:
    if not s:
        return None
    return {"id": s.id, "policy_version": s.policy_version, "status": s.status, "commercial_attractiveness": s.commercial_attractiveness,
            "evidence_confidence": s.evidence_confidence, "effective_priority": s.effective_priority, "right_to_win": s.right_to_win,
            "scoring_coverage": s.scoring_coverage, "factors": s.factors, "confidence_components": s.confidence_components,
            "right_to_win_components": s.right_to_win_components, "computed_at": s.created_at.isoformat() if s.created_at else None,
            "note": "Explainable priority indicator; not a calibrated win probability."}


def hypothesis_out(db: Session, h: OpportunityHypothesis, *, financial: bool, detail: bool = False) -> dict:
    bu = db.get(BusinessUnit, h.business_unit_id) if h.business_unit_id else None
    pr = db.get(ServicePractice, h.practice_id) if h.practice_id else None
    sc = db.scalar(select(OpportunityScore).where(OpportunityScore.hypothesis_id == h.id, OpportunityScore.is_current.is_(True)))
    d = {"id": h.id, "code": h.code, "record_type": "opportunity_hypothesis", "label": LABEL, "title": h.title,
         "business_unit": {"id": bu.id, "name": bu.name} if bu else None, "practice": {"id": pr.id, "name": pr.name} if pr else None,
         "whitespace_class": h.whitespace_class, "lifecycle_state": h.lifecycle_state, "tcs_presence": h.tcs_presence,
         "classification": h.classification, "validation_status": h.validation_status, "duplicate_of": h.duplicate_of, "version": h.version,
         "origin": h.origin, "owner_user_id": h.owner_user_id, "evidence_count": len(h.supporting_evidence_ids or []),
         "has_contradicting_evidence": bool(h.contradicting_evidence_ids),
         "value": ({"low": _s(h.value_low), "high": _s(h.value_high), "currency": h.value_currency, "period": h.value_period,
                    "method": h.value_method, "assumptions": h.value_assumptions, "classification": h.value_classification}
                   if financial else {"classification": h.value_classification, "withheld": True}),
         "score": score_out(sc) if detail else ({"effective_priority": sc.effective_priority, "commercial_attractiveness": sc.commercial_attractiveness,
                                                  "evidence_confidence": sc.evidence_confidence, "right_to_win": sc.right_to_win, "status": sc.status,
                                                  "scoring_coverage": sc.scoring_coverage} if sc else None),
         "offerings": [{"id": m["offering_id"], "name": m["name"], "offering_type": m["offering_type"], "score": m["score"]}
                       for m in h.offering_matches or []],
         "engagement_formats": [r["title"] for r in h.engagement_recommendations or []],
         "immersion_days": [r for r in h.engagement_recommendations or [] if "immersion" in (r.get("format") or "").lower()],
         "next_action": h.next_action, "updated_at": h.updated_at.isoformat() if h.updated_at else None}
    if detail:
        caps = [db.get(Capability, c) for c in h.capability_ids or []]
        d.update({
            "business_problem": h.business_problem, "priority_id": h.priority_id, "triggering_signal_ids": h.triggering_signal_ids,
            "related_crm_opportunity_ids": h.related_crm_opportunity_ids, "solution_summary": h.solution_summary,
            "capabilities": [{"id": c.id, "name": c.name, "classification": c.classification, "maturity": c.maturity, "is_ai": c.is_ai} for c in caps if c],
            "offering_matches": h.offering_matches or [], "engagement_recommendations": h.engagement_recommendations or [],
            "competitive_context": competition.hypothesis_context(db, h.account_id, h.business_unit_id, h.practice_id,
                                                                  h.related_crm_opportunity_ids or []),
            "expected_outcomes": h.expected_outcomes, "supporting_evidence_ids": h.supporting_evidence_ids,
            "contradicting_evidence_ids": h.contradicting_evidence_ids, "assumptions": h.assumptions, "risks": h.risks,
            "required_validation": h.required_validation, "validation_findings": h.validation_findings,
            "whitespace_candidate_id": h.whitespace_candidate_id,
            "transitions": [{"from": t.from_state, "to": t.to_state, "actor_id": t.actor_id, "actor_type": t.actor_type, "comment": t.comment,
                             "at": t.occurred_at.isoformat()} for t in db.scalars(select(LifecycleTransition).where(
                LifecycleTransition.hypothesis_id == h.id).order_by(LifecycleTransition.occurred_at))],
            "leadership_validations": [{"id": v.id, "outcome": v.outcome, "reviewer_id": v.reviewer_id, "review_date": v.review_date.isoformat(),
                                        "template_version": v.template_version, "answers": v.answers, "comments": v.comments, "follow_ups": v.follow_ups}
                                       for v in db.scalars(select(LeadershipValidation).where(LeadershipValidation.hypothesis_id == h.id)
                                                           .order_by(LeadershipValidation.created_at))],
            "plans": [{"id": p.id, "status": p.status, "version": p.version, "start_date": p.start_date.isoformat()}
                      for p in db.scalars(select(PursuitPlan).where(PursuitPlan.hypothesis_id == h.id))],
        })
    return d


def candidate_out(c: WhitespaceCandidate) -> dict:
    return {"id": c.id, "record_type": "whitespace_candidate", "whitespace_class": c.whitespace_class, "coverage_state": c.coverage_state,
            "title": c.title, "rationale": c.rationale, "business_unit_id": c.business_unit_id, "practice_id": c.practice_id, "status": c.status,
            "evidence_ids": c.evidence_ids, "crm_opportunity_ids": c.crm_opportunity_ids, "capability_ids": c.capability_ids,
            "strategy": c.strategy, "strategy_version": c.strategy_version, "version": c.version,
            "requires_validation": c.whitespace_class == "unknown_coverage"}
