"""Deterministic, explainable opportunity scoring (SCORING_ENGINE.md).

Commercial Attractiveness (CA) = weighted mean of AVAILABLE factors (0-100). Unknown factors are excluded, never zero;
scoring_coverage = available weight / total weight. Missing a required factor -> status 'incomplete' and no EPP.
Evidence Confidence (EC) is computed separately from evidence metadata. EPP = CA x EC / 100.
Scores are NOT calibrated win probabilities.
"""
from __future__ import annotations

import hashlib
import json
import math
from datetime import date

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.errors import DomainError, NotFound
from app.models import (
    Account, BusinessProblem, BusinessSignal, BusinessUnit, Capability, CompetitorPresence, CrmOpportunity, Engagement, EvidenceRecord,
    Executive, Industry, LeadershipValidation, OpportunityHypothesis, OpportunityScore, ScoringPolicy, StrategicPriority,
)
from app.ingestion.normalize import similarity
from app.services import presence as pres

MATURITY = {"leading": 85, "established": 70, "emerging": 45}


def active_policy(db: Session) -> ScoringPolicy:
    p = db.scalar(select(ScoringPolicy).where(ScoringPolicy.is_active.is_(True), ScoringPolicy.status == "approved"))
    if not p:
        raise DomainError("No approved active scoring policy", code="no_policy", status_code=409)
    return p


def _clamp(x):
    return max(0.0, min(100.0, round(x, 1)))


def gather_inputs(db: Session, h: OpportunityHypothesis, today: date) -> dict:
    acct = db.get(Account, h.account_id)
    industry = db.get(Industry, acct.industry_id).name if acct.industry_id else None
    signals = [db.get(BusinessSignal, sid) for sid in (h.triggering_signal_ids or [])]
    signals = [s for s in signals if s]
    bu_signals = list(db.scalars(select(BusinessSignal).where(BusinessSignal.account_id == h.account_id, BusinessSignal.business_unit_id == h.business_unit_id)))
    bu_problems = list(db.scalars(select(BusinessProblem).where(BusinessProblem.account_id == h.account_id, BusinessProblem.business_unit_id == h.business_unit_id)))
    priority = db.get(StrategicPriority, h.priority_id) if h.priority_id else None
    caps = [db.get(Capability, c) for c in h.capability_ids or []]
    caps = [c for c in caps if c]
    ev = [db.get(EvidenceRecord, e) for e in h.supporting_evidence_ids or []]
    ev = [e for e in ev if e]
    crm = [db.get(CrmOpportunity, c) for c in h.related_crm_opportunity_ids or []]
    crm = [c for c in crm if c]
    cov = pres.coverage(db, h.account_id, today)
    cell = pres.cell_state(cov, h.business_unit_id, h.practice_id) if h.business_unit_id and h.practice_id else "unknown"
    bu_presence = any(c["state"] == "confirmed_presence" and c["business_unit_id"] == h.business_unit_id for c in cov["cells"])
    acct_presence = any(c["state"] == "confirmed_presence" for c in cov["cells"])
    execs = list(db.scalars(select(Executive).where(Executive.account_id == h.account_id, Executive.business_unit_id == h.business_unit_id,
                                                    Executive.classification.in_(["source_backed", "human_validated"]))))
    competitors = list(db.scalars(select(CompetitorPresence).where(CompetitorPresence.account_id == h.account_id,
                                                                   CompetitorPresence.business_unit_id == h.business_unit_id,
                                                                   CompetitorPresence.practice_id == h.practice_id)))
    engagements = db.scalar(select(Engagement.id).where(Engagement.account_id == h.account_id).limit(1)) is not None
    validation = db.scalar(select(LeadershipValidation).where(LeadershipValidation.hypothesis_id == h.id, LeadershipValidation.outcome == "approved").limit(1))
    bu = db.get(BusinessUnit, h.business_unit_id) if h.business_unit_id else None
    return {"industry": industry, "signals": signals, "bu_signals": bu_signals, "bu_problems": bu_problems, "priority": priority, "caps": caps,
            "evidence": ev, "crm": crm, "cell": cell, "bu_presence": bu_presence, "acct_presence": acct_presence, "execs": execs,
            "competitors": competitors, "engagements": engagements, "validation": validation, "bu": bu}


def compute(h: OpportunityHypothesis, inp: dict, policy: ScoringPolicy, today: date, weights: dict | None = None) -> dict:
    weights = weights or policy.weights
    ref_value = float((policy.rubrics or {}).get("reference_value_usd", 10_000_000))
    f: dict[str, dict] = {}

    # demand
    demand_items = [s for s in inp["bu_signals"]] + [p for p in inp["bu_problems"]]
    if demand_items:
        hi = sum(1 for s in inp["bu_signals"] if (s.impact or "") == "high")
        f["demand"] = {"score": _clamp(25 * len(demand_items) + 10 * hi),
                       "explanation": f"{len(inp['bu_signals'])} signal(s) and {len(inp['bu_problems'])} problem(s) for the BU; {hi} high-impact",
                       "evidence_ids": h.supporting_evidence_ids or []}
    else:
        f["demand"] = {"score": None, "explanation": "No demand signals or problems recorded for the BU"}
    # strategic alignment
    p = inp["priority"]
    if p:
        sc = 100 if p.classification in ("source_backed", "human_validated") else 60 if p.classification not in ("ai_inferred", "unverified") else 40
        f["strategic_alignment"] = {"score": float(sc), "explanation": f"Linked to priority '{p.title}' ({p.classification})"}
    elif inp["signals"] and any(s.signal_type in ("investment", "transformation") for s in inp["signals"]):
        f["strategic_alignment"] = {"score": 50.0, "explanation": "Linked to an investment/transformation signal but no stated priority"}
    else:
        f["strategic_alignment"] = {"score": None, "explanation": "No linked strategic priority"}
    # commercial value: only defensible values
    value, basis = None, None
    if h.value_low is not None and h.value_high is not None and h.value_classification in ("estimated", "source_backed", "human_validated") and h.value_method:
        value, basis = float((h.value_low + h.value_high) / 2), f"hypothesis {h.value_classification} range ({h.value_method})"
    elif inp["crm"]:
        amts = [float(c.amount) for c in inp["crm"] if c.amount is not None and c.amount_status == "actual" and c.currency == "USD"]
        if amts:
            value, basis = sum(amts), "related CRM opportunity amounts (USD)"
    if value and value > 0:
        f["commercial_value"] = {"score": _clamp(50 + 25 * math.log10(value / ref_value)),
                                 "explanation": f"Value {value:,.0f} USD from {basis}; log-scaled vs reference {ref_value:,.0f}"}
    else:
        f["commercial_value"] = {"score": None, "explanation": "No defensible value estimate (unknown, not zero)"}
    # right to win
    comps = {}
    if inp["cell"] == "confirmed_presence" or inp["bu_presence"]:
        comps["presence"] = (80.0, "Confirmed TCS presence in this BU")
    elif inp["acct_presence"]:
        comps["presence"] = (60.0, "Confirmed presence elsewhere in the account")
    elif inp["cell"] == "limited_presence":
        comps["presence"] = (40.0, "Limited/historical presence")
    elif inp["cell"] == "verified_absent":
        comps["presence"] = (25.0, "Verified absence in this BU x practice")
    if inp["caps"]:
        mat = [MATURITY.get(c.maturity or "", 50) for c in inp["caps"]]
        comps["capability_maturity"] = (sum(mat) / len(mat), f"Capability maturity {[c.maturity for c in inp['caps']]}")
        if inp["industry"]:
            ind = any(any(similarity(i, inp["industry"]) >= 0.6 for i in c.industries or []) for c in inp["caps"])
            comps["industry_experience"] = (75.0 if ind else 40.0, "Catalog industry relevance " + ("matches" if ind else "does not match"))
        refs = sum(len(c.reference_engagements or []) for c in inp["caps"])
        if refs:
            comps["prior_engagements"] = (min(90.0, 50 + 10 * refs), f"{refs} reference engagement(s) in catalog")
    if inp["execs"]:
        comps["relationships"] = (70.0, f"{len(inp['execs'])} verified executive(s) in BU")
    if inp["competitors"]:
        comps["incumbents"] = (30.0, f"Incumbent competitor(s): {len(inp['competitors'])}")
    if comps:
        f["right_to_win"] = {"score": _clamp(sum(v for v, _ in comps.values()) / len(comps)), "explanation": "Average of available components",
                             "components": {k: {"score": v, "explanation": e} for k, (v, e) in comps.items()}}
    else:
        f["right_to_win"] = {"score": None, "explanation": "No right-to-win inputs available", "components": {}}
    # urgency
    dated = [s.signal_date for s in (inp["signals"] or inp["bu_signals"]) if s.signal_date]
    if dated:
        age = (today - max(dated)).days
        sc = 90 if age <= 90 else 70 if age <= 180 else 50 if age <= 365 else 25
        if any((s.urgency or "") == "high" for s in inp["signals"]):
            sc = min(100, sc + 10)
        f["urgency"] = {"score": float(sc), "explanation": f"Most recent trigger {age} days old"}
    else:
        f["urgency"] = {"score": None, "explanation": "No dated triggering signals"}
    # feasibility
    if inp["caps"]:
        base = sum(MATURITY.get(c.maturity or "", 50) for c in inp["caps"]) / len(inp["caps"])
        prereq = sum(len(c.prerequisites or []) for c in inp["caps"])
        f["feasibility"] = {"score": _clamp(base - 5 * prereq), "explanation": f"Maturity-based; {prereq} prerequisite(s)"}
    elif inp["crm"]:
        f["feasibility"] = {"score": 60.0, "explanation": "Existing CRM pursuit; delivery feasibility not assessed in catalog"}
    else:
        f["feasibility"] = {"score": None, "explanation": "No capability information"}

    total_w = sum(weights.values())
    avail = {k: v for k, v in f.items() if v["score"] is not None and k in weights}
    avail_w = sum(weights[k] for k in avail)
    ca = round(sum(weights[k] * avail[k]["score"] for k in avail) / avail_w, 2) if avail_w else None
    coverage = round(avail_w / total_w, 3) if total_w else 0.0
    missing_required = [k for k in policy.required_factors or [] if f.get(k, {}).get("score") is None]

    # evidence confidence (separate)
    ev = inp["evidence"]
    cw = policy.confidence_weights or {}
    cc: dict[str, float | None] = {}
    if ev:
        creds = [e.source_credibility for e in ev if e.source_credibility is not None]
        cc["source_credibility"] = round(100 * sum(creds) / len(creds), 1) if creds else None
        dates = [e.publication_date or e.effective_date or (e.retrieved_at.date() if e.retrieved_at else None) for e in ev]
        dates = [d for d in dates if d]
        if dates:
            age = (today - max(dates)).days
            cc["recency"] = 100.0 if age <= 180 else 70.0 if age <= 365 else 40.0
        cc["corroboration"] = {1: 50.0, 2: 75.0}.get(len({e.document_id or e.id for e in ev}), 100.0)
    links = [inp["priority"] is not None, bool(inp["signals"]) or bool(h.triggering_signal_ids), bool(ev)]
    cc["coverage"] = round(100 * sum(links) / len(links), 1)
    if inp["bu"]:
        cc["mapping_confidence"] = 100.0 if inp["bu"].classification in ("human_validated", "source_backed") and inp["bu"].review_status == "approved" else 60.0
    cc["human_validation"] = 100.0 if (inp["validation"] or any(e.classification == "human_validated" for e in ev)) else 0.0
    if ev:
        avail_c = {k: v for k, v in cc.items() if v is not None and k in cw}
        wsum = sum(cw[k] for k in avail_c)
        ec = round(sum(cw[k] * v for k, v in avail_c.items()) / wsum, 2) if wsum else None
    else:
        ec = None  # no supporting evidence: confidence cannot be established
    status = "incomplete" if missing_required or ca is None else ("complete" if coverage >= 0.999 else "provisional")
    epp = round(ca * ec / 100, 2) if status != "incomplete" and ec is not None else None
    return {"factors": f, "commercial_attractiveness": ca, "scoring_coverage": coverage, "missing_required": missing_required,
            "evidence_confidence": ec, "confidence_components": cc, "effective_priority": epp, "status": status,
            "right_to_win": f["right_to_win"]["score"], "right_to_win_components": f["right_to_win"].get("components", {})}


def score_hypothesis(db: Session, h: OpportunityHypothesis, today: date | None = None) -> OpportunityScore:
    today = today or date.today()
    policy = active_policy(db)
    res = compute(h, gather_inputs(db, h, today), policy, today)
    payload = json.dumps({"p": [policy.id, policy.version], "r": res}, sort_keys=True, default=str)
    ih = hashlib.sha256(payload.encode()).hexdigest()
    cur = db.scalar(select(OpportunityScore).where(OpportunityScore.hypothesis_id == h.id, OpportunityScore.is_current.is_(True)))
    if cur and cur.inputs_hash == ih:
        return cur  # reproducible: same inputs -> same score, no new version
    db.execute(update(OpportunityScore).where(OpportunityScore.hypothesis_id == h.id).values(is_current=False))
    factors = {**res["factors"], "_meta": {"missing_required": res["missing_required"], "policy_rubrics": policy.rubrics,
                                           "note": "Scores are explainable priority indicators, not calibrated win probabilities."}}
    s = OpportunityScore(hypothesis_id=h.id, policy_id=policy.id, policy_version=policy.version, factors=factors,
                         commercial_attractiveness=res["commercial_attractiveness"], evidence_confidence=res["evidence_confidence"],
                         confidence_components=res["confidence_components"], effective_priority=res["effective_priority"],
                         right_to_win=res["right_to_win"], right_to_win_components=res["right_to_win_components"],
                         scoring_coverage=res["scoring_coverage"], status=res["status"], is_current=True, inputs_hash=ih)
    db.add(s)
    db.flush()
    return s


def score_account(db: Session, account_id: str, today: date | None = None) -> dict:
    hs = list(db.scalars(select(OpportunityHypothesis).where(OpportunityHypothesis.account_id == account_id,
                                                             OpportunityHypothesis.duplicate_of.is_(None),
                                                             OpportunityHypothesis.lifecycle_state.notin_(["rejected", "lost"]))))
    counts = {"complete": 0, "provisional": 0, "incomplete": 0}
    for h in hs:
        counts[score_hypothesis(db, h, today).status] += 1
    db.commit()
    return {"scored": len(hs), **counts}


def scenario(db: Session, account_id: str, weights: dict, today: date | None = None) -> dict:
    """Compare rankings under alternative weights without persisting; includes rank sensitivity (+/-10% per factor)."""
    today = today or date.today()
    policy = active_policy(db)
    if set(weights) - set(policy.weights):
        raise DomainError("Unknown factors in weights", code="invalid_weights", status_code=422)
    hs = list(db.scalars(select(OpportunityHypothesis).where(OpportunityHypothesis.account_id == account_id, OpportunityHypothesis.duplicate_of.is_(None))))
    inputs = {h.id: gather_inputs(db, h, today) for h in hs}

    def rank(w):
        rows = []
        for h in hs:
            r = compute(h, inputs[h.id], policy, today, w)
            rows.append((h.id, h.code, h.title, r["effective_priority"], r["commercial_attractiveness"], r["status"]))
        rows.sort(key=lambda x: (-(x[3] if x[3] is not None else -1), -(x[4] or 0)))
        return rows
    base, alt = rank(policy.weights), rank({**policy.weights, **weights})
    bpos = {r[0]: i + 1 for i, r in enumerate(base)}
    sensitivity = {}
    for k in policy.weights:
        for delta in (0.9, 1.1):
            w = dict(policy.weights)
            w[k] = w[k] * delta
            pos = {r[0]: i + 1 for i, r in enumerate(rank(w))}
            sensitivity[f"{k}x{delta}"] = sum(1 for i in pos if pos[i] != bpos[i])
    return {"policy_version": policy.version, "baseline": [_row(r, bpos[r[0]]) for r in base],
            "scenario": [_row(r, i + 1, bpos[r[0]]) for i, r in enumerate(alt)],
            "rank_sensitivity": {"description": "Number of hypotheses whose rank changes when one weight is scaled", "changes": sensitivity}}


def _row(r, rank, base_rank=None):
    d = {"hypothesis_id": r[0], "code": r[1], "title": r[2], "effective_priority": r[3], "commercial_attractiveness": r[4], "status": r[5], "rank": rank}
    if base_rank is not None:
        d["rank_change"] = base_rank - rank
    return d


def propose_policy(db: Session, user_id: str, weights: dict, notes: str = "") -> ScoringPolicy:
    cur = active_policy(db)
    if set(weights) != set(cur.weights) or abs(sum(weights.values()) - 100) > 1e-6 or any(v < 0 for v in weights.values()):
        raise DomainError("Weights must cover the same factors, be non-negative and sum to 100", code="invalid_weights", status_code=422)
    latest = db.scalar(select(ScoringPolicy).where(ScoringPolicy.name == cur.name).order_by(ScoringPolicy.version.desc()).limit(1))
    p = ScoringPolicy(name=cur.name, version=latest.version + 1, weights=weights, rubrics=cur.rubrics, confidence_weights=cur.confidence_weights,
                      required_factors=cur.required_factors, status="draft", is_active=False, notes=notes)
    db.add(p)
    db.flush()
    return p


def approve_policy(db: Session, user_id: str, policy_id: str) -> ScoringPolicy:
    from app.core.db import utcnow
    p = db.get(ScoringPolicy, policy_id)
    if not p:
        raise NotFound("Policy")
    if p.status != "draft":
        raise DomainError("Only draft policies can be approved", code="invalid_state", status_code=409)
    db.execute(update(ScoringPolicy).where(ScoringPolicy.name == p.name).values(is_active=False))
    p.status, p.is_active, p.approved_by, p.approved_at = "approved", True, user_id, utcnow()
    db.flush()
    return p
