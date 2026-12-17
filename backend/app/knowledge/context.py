"""Context Service: focused, permission-scoped context envelopes for agents and ASK STRATUM.

Never dumps whole documents; returns identity, ontology slice, priorities/problems/signals, top passages, financial facts
(only with financial access), graph neighborhood, CRM coverage, presence, capability candidates, validated recommendations,
user corrections, provenance and access scope."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.knowledge.retrieval import search_passages
from app.models import (
    Account, BusinessProblem, BusinessSignal, BusinessUnit, Capability, DataQualityIssue, EntityEvidenceLink, Industry, OntologyRelationship,
    OpportunityHypothesis, ServicePractice, StrategicPriority, UserFeedback,
)
from app.services import pipeline as pl
from app.services import presence as pres
from app.services.authz import AccountGrant

VALIDATED_STATES = {"pursuit_approved", "customer_validated", "crm_opportunity_created_or_linked", "qualification_confirmed", "won"}


def _ev_count(db: Session, entity_type: str, ids: list[str]) -> dict[str, int]:
    if not ids:
        return {}
    rows = db.execute(select(EntityEvidenceLink.entity_id, func.count()).where(EntityEvidenceLink.entity_type == entity_type,
                                                                              EntityEvidenceLink.entity_id.in_(ids),
                                                                              EntityEvidenceLink.relation == "supports")
                      .group_by(EntityEvidenceLink.entity_id)).all()
    return dict(rows)


def build_envelope(db: Session, grant: AccountGrant, *, business_unit_id: str | None = None, query: str | None = None,
                   max_passages: int = 6) -> dict:
    acct = db.get(Account, grant.account_id)
    industry = db.get(Industry, acct.industry_id).name if acct.industry_id else None
    bu = db.get(BusinessUnit, business_unit_id) if business_unit_id else None
    if bu and bu.account_id != acct.id:
        bu = None

    def scoped(model):
        q = select(model).where(model.account_id == acct.id)
        if bu:
            q = q.where((model.business_unit_id == bu.id) | (model.business_unit_id.is_(None)))
        return list(db.scalars(q))

    priorities = scoped(StrategicPriority)
    problems = scoped(BusinessProblem)
    signals = sorted(scoped(BusinessSignal), key=lambda s: s.signal_date or __import__("datetime").date.min, reverse=True)[:25]
    pc, prc, sc = (_ev_count(db, "strategic_priority", [p.id for p in priorities]), _ev_count(db, "business_problem", [p.id for p in problems]),
                   _ev_count(db, "business_signal", [s.id for s in signals]))
    q_text = query or " ".join(filter(None, [bu.name if bu else None, *[p.title for p in priorities[:5]]])) or acct.name
    passages = search_passages(db, grant, q_text, limit=max_passages)
    cov = pres.coverage(db, acct.id)
    if bu:
        cov_cells = [c for c in cov["cells"] if c["business_unit_id"] == bu.id]
    else:
        cov_cells = cov["cells"]
    financial = None
    if grant.financial_access:
        if bu:
            drill = pl.drilldown(db, acct.id, business_unit_id=bu.id, limit=50)
            financial = {"crm_opportunities": [{k: r[k] for k in ("crm_id", "name", "qualification_state", "amount", "amount_status", "currency",
                                                                  "normalized_stage", "close_date")} | {"practices": [p["practice"] for p in r["practices"]]}
                                               for r in drill["items"]], "scope": drill["scope"]}
        else:
            s = pl.summary(db, acct.id)
            financial = {k: s[k] for k in ("scope", "qualified", "unqualified", "opportunity_count", "low_confidence_bu_mappings")}
        financial["revenue"] = pres.revenue_summary(db, acct.id)
    caps = list(db.scalars(select(Capability).where(Capability.approved.is_(True))))
    practices = {p.id: p.name for p in db.scalars(select(ServicePractice))}
    validated = list(db.scalars(select(OpportunityHypothesis).where(OpportunityHypothesis.account_id == acct.id,
                                                                    OpportunityHypothesis.lifecycle_state.in_(VALIDATED_STATES))))
    corrections = list(db.scalars(select(DataQualityIssue).where(DataQualityIssue.account_id == acct.id, DataQualityIssue.status == "resolved")
                                  .order_by(DataQualityIssue.updated_at.desc()).limit(20)))
    feedback = list(db.scalars(select(UserFeedback).where(UserFeedback.account_id == acct.id).order_by(UserFeedback.created_at.desc()).limit(20)))
    rels = [f"{r.source_class} -{r.edge_type}-> {r.target_class}" for r in db.scalars(select(OntologyRelationship))]
    return {
        "account": {"id": acct.id, "name": acct.name, "industry": industry, "sub_industry": acct.sub_industry, "synthetic": acct.is_synthetic,
                    "reporting_currency": acct.reporting_currency},
        "business_unit": {"id": bu.id, "name": bu.name, "type": bu.unit_type, "aliases": bu.aliases} if bu else None,
        "business_units": [{"id": b.id, "name": b.name, "type": b.unit_type} for b in db.scalars(select(BusinessUnit).where(
            BusinessUnit.account_id == acct.id, BusinessUnit.review_status != "rejected"))] if not bu else None,
        "ontology": {"chain": "Customer -> Business Unit -> Strategic Priority -> Business Problem -> Opportunity -> TCS Capability -> Service Practice -> Account Owner",
                     "relationships": rels},
        "priorities": [{"id": p.id, "title": p.title, "classification": p.classification, "confidence": p.confidence,
                        "effective_date": p.effective_date.isoformat() if p.effective_date else None, "evidence_count": pc.get(p.id, 0),
                        "business_unit_id": p.business_unit_id} for p in priorities],
        "problems": [{"id": p.id, "title": p.title, "description": p.description[:400], "classification": p.classification,
                      "evidence_count": prc.get(p.id, 0), "business_unit_id": p.business_unit_id, "priority_id": p.priority_id} for p in problems],
        "signals": [{"id": s.id, "title": s.title, "type": s.signal_type, "date": s.signal_date.isoformat() if s.signal_date else None,
                     "impact": s.impact, "urgency": s.urgency, "classification": s.classification, "evidence_count": sc.get(s.id, 0),
                     "business_unit_id": s.business_unit_id} for s in signals],
        "passages": [{k: p[k] for k in ("passage_id", "document_id", "document_title", "location", "text", "publication_date",
                                        "source_credibility", "is_synthetic", "url")} for p in passages],
        "financial_facts": financial if financial is not None else {"withheld": "financial access not granted"},
        "presence": {"cells": cov_cells, "data_availability": cov["data_availability"], "default_state": "unknown"},
        "capabilities": [{"id": c.id, "name": c.name, "practice": practices.get(c.practice_id), "is_ai": c.is_ai,
                          "problems_addressed": c.problems_addressed, "classification": c.classification} for c in caps],
        "validated_recommendations": [{"id": h.id, "code": h.code, "title": h.title, "state": h.lifecycle_state} for h in validated],
        "user_corrections": [{"issue_type": c.issue_type, "resolution": c.resolution} for c in corrections],
        "feedback": [{"category": f.category, "entity_type": f.entity_type, "comment": f.comment} for f in feedback],
        "access_scope": {"account_id": grant.account_id, "financial_access": grant.financial_access,
                         "restricted_documents": grant.restricted_document_access},
        "provenance_note": "Every item carries classification and evidence counts; passages carry document coordinates.",
    }
