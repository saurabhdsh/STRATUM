"""Validation rules (used by the Validation Agent and lifecycle gates). Critical findings block validated publishing."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ingestion.normalize import norm_text, similarity
from app.models import (
    BusinessUnit, Capability, CrmOpportunity, EvidenceRecord, Executive, OpportunityHypothesis, PursuitAction, PursuitPlan,
)

DEFENSIBLE_VALUE = {"estimated", "source_backed", "human_validated"}


def validate_hypothesis(db: Session, h: OpportunityHypothesis) -> list[dict]:
    f: list[dict] = []

    def add(sev, code, msg):
        f.append({"severity": sev, "code": code, "message": msg})

    ev = [db.get(EvidenceRecord, e) for e in h.supporting_evidence_ids or []]
    ev = [e for e in ev if e and e.account_id == h.account_id]
    if not ev:
        add("critical", "missing_evidence", "No supporting evidence is linked; the hypothesis cannot be evidence-reviewed")
    elif all(e.verification_state in ("rejected", "disputed") for e in ev):
        add("critical", "unsupported_claim", "All supporting evidence is disputed or rejected")
    if h.contradicting_evidence_ids or any(e.classification == "conflicting" for e in ev):
        add("warning", "contradictory_evidence", "Contradicting or conflicting evidence exists and must remain visible")
    if h.value_low is not None or h.value_high is not None:
        if h.value_classification == "actual":
            add("critical", "fabricated_financials", "Hypothesis values cannot be classified as actual revenue/pipeline")
        elif h.value_classification not in DEFENSIBLE_VALUE or not h.value_method or not h.value_currency:
            add("critical", "unsupported_valuation", "Value range lacks method, currency or defensible classification")
        elif h.value_low is not None and h.value_high is not None and h.value_low > h.value_high:
            add("critical", "inconsistent_value", "value_low exceeds value_high")
    if h.business_unit_id:
        bu = db.get(BusinessUnit, h.business_unit_id)
        if not bu or bu.account_id != h.account_id or bu.review_status == "rejected":
            add("critical", "invalid_bu_mapping", "Business unit is missing, rejected or belongs to another account")
        elif bu.review_status == "proposed":
            add("warning", "unconfirmed_bu", "Business unit mapping is still proposed")
    for cid in h.capability_ids or []:
        c = db.get(Capability, cid)
        if not c or not c.approved:
            add("critical", "unsupported_capability", f"Capability {cid} is not in the approved catalog")
        elif c.classification == "illustrative":
            add("warning", "illustrative_capability", f"Capability '{c.name}' is illustrative, not from an approved catalog")
    if h.duplicate_of:
        add("warning", "duplicate_recommendation", "Marked as a semantic duplicate of another hypothesis")
    else:
        others = db.scalars(select(OpportunityHypothesis).where(OpportunityHypothesis.account_id == h.account_id, OpportunityHypothesis.id != h.id,
                                                                OpportunityHypothesis.business_unit_id == h.business_unit_id,
                                                                OpportunityHypothesis.duplicate_of.is_(None)))
        for o in others:
            if similarity(o.title, h.title) >= 0.9:
                add("warning", "duplicate_recommendation", f"Very similar to {o.code}")
                break
    for cid in h.related_crm_opportunity_ids or []:
        o = db.get(CrmOpportunity, cid)
        if o and h.lifecycle_state == "qualification_confirmed" and o.qualification_state != "qualified":
            add("critical", "stage_inconsistency", f"Hypothesis marked qualification_confirmed but CRM {o.crm_id} is {o.qualification_state}")
    verified = {norm_text(e.full_name) for e in db.scalars(select(Executive).where(
        Executive.account_id == h.account_id, Executive.classification.in_(["source_backed", "human_validated"])))}
    for plan in db.scalars(select(PursuitPlan).where(PursuitPlan.hypothesis_id == h.id)):
        for a in db.scalars(select(PursuitAction).where(PursuitAction.plan_id == plan.id)):
            for name in filter(None, [a.stakeholder_role]):
                if name.startswith("person:") and norm_text(name[7:]) not in verified:
                    add("critical", "unverified_stakeholder", f"Action '{a.title}' names an unverified person")
    return f


def apply_validation(db: Session, h: OpportunityHypothesis) -> dict:
    findings = validate_hypothesis(db, h)
    h.validation_findings = findings
    h.validation_status = "blocked" if any(x["severity"] == "critical" for x in findings) else ("warnings" if findings else "passed")
    db.flush()
    return {"hypothesis_id": h.id, "code": h.code, "status": h.validation_status, "findings": findings}
