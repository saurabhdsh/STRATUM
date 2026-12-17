"""Whitespace Inference Engine (core IP). Reasons across demand, verified presence, CRM coverage, capability fit and
competition. Invariants:
- Every candidate except `conversion` requires at least one demand item (problem, priority or signal) for the BU.
  A blank BU x practice cell alone never produces whitespace.
- Missing presence data -> `unknown_coverage` (routed to validation), never confirmed whitespace.
- Pipeline whitespace only after a successful CRM coverage check (account has committed CRM data).
- Candidates and hypotheses are deduplicated deterministically (dedupe_key) and semantically (title similarity),
  versioned on change, and never mixed with CRM pipeline.
"""
from __future__ import annotations

import hashlib
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.commercial.matching import Matcher, OfferingMatcher
from app.ingestion.normalize import norm_text, similarity
from app.models import (
    BusinessProblem, BusinessSignal, BusinessUnit, Capability, Competitor, CompetitorPresence, CrmOpportunity, EntityEvidenceLink,
    OpportunityHypothesis, OpportunityPracticeMapping, StrategicPriority, WhitespaceCandidate,
)
from app.services import presence as pres
from app.services.reference_data import competitor_market_note

STRATEGY_VERSION = "1.0"
STRATEGIC_SIGNAL_TYPES = {"investment", "transformation", "acquisition", "partnership", "technology", "regulatory", "earnings"}


def _key(*parts) -> str:
    return hashlib.sha256("|".join(norm_text(str(p)) for p in parts).encode()).hexdigest()[:40]


def _demand(db: Session, account_id: str) -> dict[str, list[dict]]:
    """Demand items per BU (None key = account-wide)."""
    by_bu: dict[str | None, list[dict]] = defaultdict(list)
    ev_ids = defaultdict(list)
    for l in db.scalars(select(EntityEvidenceLink).where(EntityEvidenceLink.account_id == account_id)):
        ev_ids[(l.entity_type, l.entity_id, l.relation)].append(l.evidence_id)
    pri_title = {}
    for p in db.scalars(select(StrategicPriority).where(StrategicPriority.account_id == account_id)):
        pri_title[p.id] = p
        by_bu[p.business_unit_id].append({"kind": "priority", "id": p.id, "text": f"{p.title}. {p.description}", "title": p.title,
                                          "keywords": [], "classification": p.classification, "date": p.effective_date,
                                          "evidence": ev_ids[("strategic_priority", p.id, "supports")],
                                          "contra": ev_ids[("strategic_priority", p.id, "contradicts")], "priority_id": p.id})
    for pr in db.scalars(select(BusinessProblem).where(BusinessProblem.account_id == account_id)):
        bu = pr.business_unit_id or (pri_title[pr.priority_id].business_unit_id if pr.priority_id in pri_title else None)
        by_bu[bu].append({"kind": "problem", "id": pr.id, "text": f"{pr.title}. {pr.description}", "title": pr.title, "keywords": pr.keywords or [],
                          "classification": pr.classification, "date": None, "evidence": ev_ids[("business_problem", pr.id, "supports")],
                          "contra": ev_ids[("business_problem", pr.id, "contradicts")], "priority_id": pr.priority_id})
    for s in db.scalars(select(BusinessSignal).where(BusinessSignal.account_id == account_id)):
        by_bu[s.business_unit_id].append({"kind": "signal", "id": s.id, "text": f"{s.title}. {s.summary}", "title": s.title,
                                          "keywords": s.keywords or [], "classification": s.classification, "date": s.signal_date,
                                          "signal_type": s.signal_type, "impact": s.impact,
                                          "evidence": ev_ids[("business_signal", s.id, "supports")],
                                          "contra": ev_ids[("business_signal", s.id, "contradicts")], "priority_id": None})
    return by_bu


def _crm_cells(db: Session, account_id: str) -> tuple[bool, dict, list[CrmOpportunity]]:
    opps = list(db.scalars(select(CrmOpportunity).where(CrmOpportunity.account_id == account_id, CrmOpportunity.is_active.is_(True))))
    cells: dict[tuple, list[str]] = defaultdict(list)
    for o in opps:
        if o.latest_snapshot_id:
            for m in db.scalars(select(OpportunityPracticeMapping).where(OpportunityPracticeMapping.snapshot_id == o.latest_snapshot_id)):
                cells[(o.business_unit_id, m.practice_id)].append(o.id)
    return bool(opps), cells, opps


def discover(db: Session, account_id: str, *, business_unit_id: str | None = None, practice_id: str | None = None,
             today: date | None = None, run_id: str | None = None) -> dict:
    today = today or date.today()
    matcher = Matcher(db, account_id)
    demand = _demand(db, account_id)
    cov = pres.coverage(db, account_id, today)
    has_presence_data = cov["data_availability"]["revenue"] or cov["data_availability"]["engagements"]
    crm_checked, crm_cells, opps = _crm_cells(db, account_id)
    comp = defaultdict(list)
    for c in db.scalars(select(CompetitorPresence).where(CompetitorPresence.account_id == account_id)):
        comp[(c.business_unit_id, c.practice_id)].append(c)
    comp_names = {c.id: c.name for c in db.scalars(select(Competitor))}
    bus = {b.id: b for b in db.scalars(select(BusinessUnit).where(BusinessUnit.account_id == account_id, BusinessUnit.review_status != "rejected"))}
    presence_by_bu = defaultdict(set)
    for c in cov["cells"]:
        if c["state"] == "confirmed_presence":
            presence_by_bu[c["business_unit_id"]].add(c["practice_id"])

    proposals: list[dict] = []
    for bu_id, bu in bus.items():
        if business_unit_id and bu_id != business_unit_id:
            continue
        items = demand.get(bu_id, [])
        for item in items:
            for m in matcher.match(item["text"], item["keywords"]):
                if practice_id and m.practice_id != practice_id:
                    continue
                state = pres.cell_state(cov, bu_id, m.practice_id)
                base = {"bu": bu, "item": item, "match": m, "state": state}
                classes = []
                if state in ("verified_absent", "limited_presence"):
                    classes.append(("presence", f"Evidenced demand with {state.replace('_', ' ')} for {m.practice}"))
                elif state == "unknown":
                    if has_presence_data and presence_by_bu.get(bu_id):
                        classes.append(("capability", f"Problem matched to {m.capability}; no corresponding engagement identified in {bu.name} "
                                                      f"(presence recorded for other practices in this BU)"))
                    else:
                        classes.append(("unknown_coverage", f"Demand matched to {m.practice}, but presence data is insufficient to determine coverage"))
                if state != "confirmed_presence" and crm_checked and not crm_cells.get((bu_id, m.practice_id)):
                    classes.append(("pipeline", f"Material need without a matching CRM opportunity for {bu.name} x {m.practice} (CRM coverage checked)"))
                if item["kind"] == "signal" and item.get("signal_type") in STRATEGIC_SIGNAL_TYPES and item["date"] and \
                        item["date"] >= today - timedelta(days=365):
                    classes.append(("strategic", f"Recent {item['signal_type']} signal ({item['date'].isoformat()}) creates a new opening"))
                if presence_by_bu.get(bu_id) and m.practice_id not in presence_by_bu[bu_id]:
                    classes.append(("expansion", f"Adjacent to established engagements in {bu.name}"))
                for cp in comp.get((bu_id, m.practice_id), []):
                    if cp.contract_end and cp.contract_end <= today + timedelta(days=540):
                        cname = comp_names.get(cp.competitor_id, "Competitor")
                        uh = (competitor_market_note(cname) or {}).get("upper_hands") or []
                        tip = f"; market upper hand to counter: {uh[0]}" if uh else ""
                        classes.append(("competitive",
                                        f"Incumbent {cname} contract ends {cp.contract_end.isoformat()} — displacement/collaboration window{tip}"))
                if m.is_ai:
                    classes.append(("ai_transformation", f"AI-enabled capability '{m.capability}' addresses the need"))
                for cls, why in classes:
                    proposals.append({**base, "class": cls, "why": why})

    # conversion whitespace: unqualified CRM pursuits in BUs with evidenced demand
    for o in opps:
        if o.qualification_state != "unqualified" or (business_unit_id and o.business_unit_id != business_unit_id):
            continue
        items = demand.get(o.business_unit_id, [])
        if not items or o.business_unit_id not in bus:
            continue
        best = max(items, key=lambda i: similarity(i["title"], o.name or ""))
        proposals.append({"bu": bus[o.business_unit_id], "item": best, "match": None, "state": "n/a", "class": "conversion", "crm": o,
                          "why": f"Unqualified CRM pursuit {o.crm_id} aligns with evidenced demand '{best['title']}'"})

    created, updated, unchanged = 0, 0, 0
    candidate_ids = []
    for p in proposals:
        m, item, bu = p["match"], p["item"], p["bu"]
        anchor = p["crm"].crm_id if p.get("crm") else (m.capability_id if m else "")
        key = _key(account_id, bu.id, p["class"], anchor, item["kind"], item["id"])
        title = (f"Accelerate {p['crm'].crm_id}: {p['crm'].name}" if p.get("crm") else f"{m.capability} for {bu.name}: {item['title']}")[:400]
        fields = dict(business_unit_id=bu.id, practice_id=m.practice_id if m else None, whitespace_class=p["class"],
                      coverage_state=p["state"] if p["state"] != "n/a" else "unknown", title=title,
                      rationale=p["why"] + (f". {m.explanation}" if m else ""),
                      demand_signal_ids=[item["id"]] if item["kind"] == "signal" else [],
                      problem_ids=[item["id"]] if item["kind"] == "problem" else [],
                      priority_ids=[i for i in [item.get("priority_id")] if i],
                      crm_opportunity_ids=[p["crm"].id] if p.get("crm") else crm_cells.get((bu.id, m.practice_id), []) if m else [],
                      capability_ids=[m.capability_id] if m else [], evidence_ids=sorted(set(item["evidence"])),
                      strategy=f"{p['class']}_rule", strategy_version=STRATEGY_VERSION,
                      status="needs_validation" if p["class"] == "unknown_coverage" else "candidate")
        existing = db.scalar(select(WhitespaceCandidate).where(WhitespaceCandidate.account_id == account_id, WhitespaceCandidate.dedupe_key == key))
        if existing:
            changed = any(getattr(existing, k) != v for k, v in fields.items() if k != "status")
            if changed:
                for k, v in fields.items():
                    if k != "status" or existing.status in ("candidate", "needs_validation"):
                        setattr(existing, k, v)
                existing.version += 1
                existing.agent_run_id = run_id
                updated += 1
            else:
                unchanged += 1
            cand = existing
        else:
            cand = WhitespaceCandidate(account_id=account_id, dedupe_key=key, agent_run_id=run_id, **fields)
            db.add(cand)
            created += 1
        db.flush()
        candidate_ids.append(cand.id)
        p["candidate"] = cand
    db.flush()
    offers = OfferingMatcher(db, account_id)
    hyp = _hypotheses_from(db, account_id, proposals, run_id, offers)
    db.commit()
    by_class = defaultdict(int)
    for p in proposals:
        by_class[p["class"]] += 1
    offering_hits: dict[str, int] = defaultdict(int)
    immersion = 0
    for hid in hyp.get("hypothesis_ids") or []:
        h = db.get(OpportunityHypothesis, hid)
        if not h:
            continue
        for m in h.offering_matches or []:
            offering_hits[m["name"]] += 1
        immersion += len(h.engagement_recommendations or [])
    return {"candidates_created": created, "candidates_updated": updated, "candidates_unchanged": unchanged, "by_class": dict(by_class),
            "candidate_ids": sorted(set(candidate_ids)), **hyp,
            "offerings_matched": dict(sorted(offering_hits.items())),
            "immersion_days_suggested": immersion,
            "catalog_gaps": offers.unmatchable,
            "coverage_checks": {"presence_data": has_presence_data, "crm_data": crm_checked}}


def _hypotheses_from(db: Session, account_id: str, proposals: list[dict], run_id: str | None, offers: OfferingMatcher) -> dict:
    """One hypothesis per (BU, capability|crm, demand item); multiple whitespace classes fold into it. Unknown coverage -> no hypothesis."""
    groups: dict[str, list[dict]] = defaultdict(list)
    for p in proposals:
        if p["class"] == "unknown_coverage":
            continue
        anchor = p["crm"].id if p.get("crm") else p["match"].capability_id
        groups[_key(account_id, p["bu"].id, anchor, p["item"]["id"])].append(p)
    created = updated = dup = 0
    ids = []
    existing_titles = [(h.id, h.business_unit_id, h.title) for h in db.scalars(select(OpportunityHypothesis).where(
        OpportunityHypothesis.account_id == account_id, OpportunityHypothesis.duplicate_of.is_(None)))]
    priority_order = ["conversion", "competitive", "presence", "strategic", "pipeline", "capability", "expansion", "ai_transformation"]
    for key, ps in groups.items():
        ps.sort(key=lambda p: priority_order.index(p["class"]))
        lead, item, m, bu = ps[0], ps[0]["item"], ps[0]["match"], ps[0]["bu"]
        classes = sorted({p["class"] for p in ps}, key=priority_order.index)
        cap = db.get(Capability, m.capability_id) if m else None
        crm = lead.get("crm")
        if crm:
            title = f"Accelerate qualification of {crm.crm_id} ({crm.name}) in {bu.name}"
        else:
            title = f"{m.capability} to address '{item['title']}' in {bu.name}"
        offering_matches = offers.match(f"{item['text']} {title}", item["keywords"] + list((cap.keywords or []) if cap else []),
                                        capability_ids=[m.capability_id] if m else [], practice_id=m.practice_id if m else None)
        engagement_recs = offers.engagement_formats(offering_matches, bu.name)
        assumptions = []
        state = lead["state"]
        if state == "unknown" and "capability" in classes:
            assumptions.append(f"No engagement recorded for {bu.name} x {m.practice}; absence not verified by account leadership")
        if any(c == "pipeline" for c in classes):
            assumptions.append("No matching CRM opportunity in the latest committed snapshot")
        if item["classification"] in ("ai_inferred", "unverified"):
            assumptions.append(f"Underlying {item['kind']} is {item['classification']}; requires confirmation")
        fields = dict(
            business_unit_id=bu.id, practice_id=(m.practice_id if m else None), whitespace_candidate_id=lead["candidate"].id,
            whitespace_class=classes[0], title=title[:400], business_problem=item["text"][:2000], priority_id=item.get("priority_id"),
            triggering_signal_ids=[item["id"]] if item["kind"] == "signal" else [], tcs_presence=state if state != "n/a" else "unknown",
            related_crm_opportunity_ids=[crm.id] if crm else lead["candidate"].crm_opportunity_ids,
            capability_ids=[m.capability_id] if m else [], offering_matches=offering_matches, engagement_recommendations=engagement_recs,
            solution_summary=(cap.description if cap else "Accelerate existing CRM pursuit"),
            expected_outcomes=list(cap.outcomes or []) if cap else [], supporting_evidence_ids=sorted(set(item["evidence"])),
            contradicting_evidence_ids=sorted(set(item["contra"])), assumptions=assumptions,
            risks=(["Capability record is illustrative; confirm with practice"] if cap is not None and cap.classification == "illustrative" else []) +
                  (["Contradicting evidence exists"] if item["contra"] else []),
            next_action=("Validate presence and problem with account leadership" if state == "unknown" else
                         f"Propose {engagement_recs[0]['title']}" if engagement_recs else
                         "Confirm sponsor and qualification criteria with client partner" if crm else "Schedule discovery conversation with BU stakeholders"),
            required_validation=["problem_confirmed", "presence_understood", "capability_appropriate", "value_defensible"],
            classification="ai_inferred", value_classification="unknown", origin="whitespace_engine",
        )
        h = db.scalar(select(OpportunityHypothesis).where(OpportunityHypothesis.account_id == account_id, OpportunityHypothesis.dedupe_key == key))
        if h:
            changed = any(getattr(h, k) != v for k, v in fields.items())
            if changed and h.lifecycle_state in ("discovered", "hypothesis_generated"):
                for k, v in fields.items():
                    setattr(h, k, v)
                h.version += 1
                updated += 1
        else:
            # semantic dedupe against existing hypotheses in the same BU
            dup_of = next((hid for hid, hb, ht in existing_titles if hb == bu.id and similarity(ht, title) >= 0.9), None)
            n = (db.scalar(select(func.count()).select_from(OpportunityHypothesis)) or 0) + 1
            h = OpportunityHypothesis(account_id=account_id, code=f"HYP-{n:05d}", dedupe_key=key, agent_run_id=run_id,
                                      lifecycle_state="hypothesis_generated", duplicate_of=dup_of, **fields)
            db.add(h)
            db.flush()
            created += 1
            if dup_of:
                dup += 1
            existing_titles.append((h.id, bu.id, title))
            from app.models import LifecycleTransition
            db.add(LifecycleTransition(hypothesis_id=h.id, from_state="discovered", to_state="hypothesis_generated", actor_id=run_id or "system",
                                       actor_type="agent", comment="Generated by whitespace engine"))
        ids.append(h.id)
        lead["candidate"].status = "promoted" if lead["candidate"].status == "candidate" else lead["candidate"].status
    return {"hypotheses_created": created, "hypotheses_updated": updated, "hypotheses_semantic_duplicates": dup, "hypothesis_ids": ids}
