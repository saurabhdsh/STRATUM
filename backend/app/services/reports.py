"""Executive KPIs and exports. Every KPI states its definition, denominator, cohort and semantics. Financial values come
from deterministic queries; AI-assisted pipeline is labeled as association, not proven causation."""
from __future__ import annotations

import io
from collections import defaultdict
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.commercial.serialize import hypothesis_out
from app.knowledge.evidence import evidence_for
from app.models import (
    CrmOpportunity, DataQualityIssue, HypothesisCrmLink, LeadershipValidation, LifecycleTransition, OpportunityHypothesis, SourceDocument,
    UserFeedback, WhitespaceCandidate,
)
from app.services import pipeline as pl
from app.services.authz import AccountGrant

ORDER = ["discovered", "hypothesis_generated", "evidence_reviewed", "account_leader_review", "pursuit_approved", "customer_validated",
         "crm_opportunity_created_or_linked", "qualification_confirmed", "won"]


def _reached(h: OpportunityHypothesis, transitions: dict, state: str) -> bool:
    return state in transitions.get(h.id, {})


def _ratio(n, d):
    return {"numerator": n, "denominator": d, "value": round(n / d, 4) if d else None}


def kpis(db: Session, grant: AccountGrant) -> dict:
    aid = grant.account_id
    hs = list(db.scalars(select(OpportunityHypothesis).where(OpportunityHypothesis.account_id == aid, OpportunityHypothesis.duplicate_of.is_(None))))
    tr: dict[str, dict[str, object]] = defaultdict(dict)
    for t in db.scalars(select(LifecycleTransition).where(LifecycleTransition.hypothesis_id.in_([h.id for h in hs] or [""]))
                        .order_by(LifecycleTransition.occurred_at)):
        tr[t.hypothesis_id].setdefault(t.to_state, t.occurred_at)
    by_state = defaultdict(int)
    for h in hs:
        by_state[h.lifecycle_state] += 1
    approved = [h for h in hs if _reached(h, tr, "pursuit_approved")]
    to_crm = [h for h in approved if _reached(h, tr, "crm_opportunity_created_or_linked")]
    qualified = [h for h in to_crm if _reached(h, tr, "qualification_confirmed")]
    cycle = [(tr[h.id]["qualification_confirmed"] - tr[h.id]["hypothesis_generated"]).days for h in qualified if "hypothesis_generated" in tr[h.id]]
    validated_ws = db.scalar(select(func.count(func.distinct(LeadershipValidation.hypothesis_id))).where(
        LeadershipValidation.hypothesis_id.in_([h.id for h in hs] or [""]), LeadershipValidation.outcome == "approved")) or 0
    # pipeline linked to AI-supported pursuits: distinct CRM opportunities, per currency, current amounts
    links = list(db.scalars(select(HypothesisCrmLink).where(HypothesisCrmLink.hypothesis_id.in_([h.id for h in hs] or [""]))))
    opp_ids = {l.crm_opportunity_id for l in links}
    linked = defaultdict(lambda: {"qualified": Decimal(0), "unqualified": Decimal(0), "opportunities": 0, "missing_amount": 0})
    for o in db.scalars(select(CrmOpportunity).where(CrmOpportunity.id.in_(opp_ids or {""}))):
        b = linked[o.currency or "UNKNOWN"]
        b["opportunities"] += 1
        if o.amount is None or o.amount_status != "actual":
            b["missing_amount"] += 1
        elif o.qualification_state in ("qualified", "unqualified"):
            b[o.qualification_state] += o.amount
    won_ids = [h.id for h in hs if h.lifecycle_state == "won"]
    fb = defaultdict(int)
    for f in db.scalars(select(UserFeedback).where(UserFeedback.account_id == aid)):
        fb[f.category] += 1
    latest_doc = db.scalar(select(func.max(SourceDocument.created_at)).where(SourceDocument.account_id == aid))
    open_issues = db.scalar(select(func.count()).select_from(DataQualityIssue).where(DataQualityIssue.account_id == aid,
                                                                                    DataQualityIssue.status == "open")) or 0
    resolved_issues = db.scalar(select(func.count()).select_from(DataQualityIssue).where(DataQualityIssue.account_id == aid,
                                                                                        DataQualityIssue.status.in_(["resolved", "dismissed"]))) or 0
    summ = pl.summary(db, aid)
    pipeline = ({"qualified": summ["qualified"], "unqualified": summ["unqualified"], "scope": summ["scope"], "has_data": summ["has_data"]}
                if grant.financial_access else {"withheld": True, "reason": "financial access not granted"})
    return {
        "as_of": date.today().isoformat(),
        "verified_crm_pipeline": {**pipeline, "definition": "Distinct CRM opportunities in the latest committed snapshot(s); CRM qualification state preserved."},
        "hypotheses": {"total": len(hs), "by_state": dict(by_state), "definition": "Non-duplicate AI/human opportunity hypotheses (not pipeline)."},
        "whitespace_candidates": {
            "total": db.scalar(select(func.count()).select_from(WhitespaceCandidate).where(WhitespaceCandidate.account_id == aid)) or 0,
            "unknown_coverage": db.scalar(select(func.count()).select_from(WhitespaceCandidate).where(
                WhitespaceCandidate.account_id == aid, WhitespaceCandidate.whitespace_class == "unknown_coverage")) or 0},
        "validated_whitespace": {"count": validated_ws, "definition": "Hypotheses with an approved leadership validation."},
        "approved_pursuits": len(approved),
        "conversion": {
            "hypothesis_to_pursuit": _ratio(len(approved), len(hs)) | {"cohort": "all non-duplicate hypotheses, all time"},
            "pursuit_to_crm": _ratio(len(to_crm), len(approved)) | {"cohort": "hypotheses that reached pursuit_approved"},
            "qualification": _ratio(len(qualified), len(to_crm)) | {"cohort": "hypotheses linked to CRM"},
        },
        "avg_qualification_cycle_days": {"value": round(sum(cycle) / len(cycle), 1) if cycle else None, "n": len(cycle),
                                         "definition": "Days from hypothesis_generated to qualification_confirmed."},
        "pipeline_linked_to_ai_supported_pursuits": (
            {cur: {k: str(v) if isinstance(v, Decimal) else v for k, v in b.items()} for cur, b in linked.items()} if grant.financial_access
            else {"withheld": True}) | {"attribution": "AI-assisted association (CRM records linked to platform pursuits); not proof the platform created the revenue. "
                                                       "Not summed across currencies."},
        "won_traceable_pursuits": {"count": len(won_ids), "note": "Revenue won requires CRM/revenue integration; not inferred."},
        "validation_completion": _ratio(sum(1 for h in hs if h.validation_status != "not_run"), len(hs)),
        "evidence_coverage": _ratio(sum(1 for h in hs if h.supporting_evidence_ids), len(hs)),
        "recommendation_acceptance": _ratio(fb["validated_recommendation"], fb["validated_recommendation"] + fb["rejection"] + fb["irrelevant_recommendation"]),
        "research_freshness": {"latest_document_at": latest_doc.isoformat() if latest_doc else None},
        "data_quality": {"open_issues": open_issues, "resolved_issues": resolved_issues},
    }


def hypotheses_rows(db: Session, grant: AccountGrant) -> list[dict]:
    hs = db.scalars(select(OpportunityHypothesis).where(OpportunityHypothesis.account_id == grant.account_id))
    return [hypothesis_out(db, h, financial=grant.financial_access, detail=False) for h in hs]


def hypotheses_xlsx(db: Session, grant: AccountGrant) -> bytes:
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Hypotheses"
    ws.append(["Classification: AI hypotheses / internal pursuit candidates - NOT CRM pipeline. Values shown only with financial access."])
    ws.append(["code", "title", "business_unit", "practice", "whitespace_class", "lifecycle_state", "tcs_presence", "validation_status",
               "effective_priority", "commercial_attractiveness", "evidence_confidence", "score_status", "evidence_count",
               "value_low", "value_high", "value_currency", "value_classification", "classification"])
    for r in hypotheses_rows(db, grant):
        sc = r["score"] or {}
        v = r["value"]
        ws.append([r["code"], r["title"], (r["business_unit"] or {}).get("name"), (r["practice"] or {}).get("name"), r["whitespace_class"],
                   r["lifecycle_state"], r["tcs_presence"], r["validation_status"], sc.get("effective_priority"), sc.get("commercial_attractiveness"),
                   sc.get("evidence_confidence"), sc.get("status"), r["evidence_count"], v.get("low"), v.get("high"), v.get("currency"),
                   v.get("classification"), r["classification"]])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def brief(db: Session, grant: AccountGrant, h: OpportunityHypothesis) -> dict:
    d = hypothesis_out(db, h, financial=grant.financial_access, detail=True)
    ev = evidence_for(db, grant, "opportunity_hypothesis", h.id)
    ev_ids = set(h.supporting_evidence_ids or [])
    from app.models import EvidenceRecord
    from app.knowledge.evidence import serialize
    from app.services.authz import allowed_scopes
    scopes = allowed_scopes(grant)
    for eid in ev_ids:
        e = db.get(EvidenceRecord, eid)
        if e and e.account_id == grant.account_id and e.access_scope in scopes and all(x["id"] != e.id for x in ev):
            ev.append(serialize(e))
    d["evidence"] = ev
    return d


def brief_markdown(b: dict) -> str:
    sc = b.get("score") or {}
    lines = [f"# Executive Pursuit Brief - {b['code']}", "",
             "> Classification: AI-generated opportunity hypothesis (internal). Not CRM pipeline. Validation status: "
             f"**{b['validation_status']}**; lifecycle: **{b['lifecycle_state']}**.", "",
             f"## {b['title']}", "", f"**Business unit:** {(b['business_unit'] or {}).get('name', 'unknown')}  ",
             f"**Practice:** {(b['practice'] or {}).get('name', 'unknown')}  ", f"**Whitespace class:** {b['whitespace_class']}  ",
             f"**Current TCS presence:** {b['tcs_presence']}", "", "## Business problem", b["business_problem"] or "_not stated_", "",
             "## Proposed solution", b["solution_summary"] or "_not stated_", "", "## Capabilities (catalog)"]
    lines += [f"- {c['name']} ({c['classification']}, maturity: {c['maturity'] or 'unknown'})" for c in b["capabilities"]] or ["- none matched"]
    lines += ["", "## Expected outcomes"] + ([f"- {o}" for o in b["expected_outcomes"]] or ["- not stated"])
    v = b["value"]
    lines += ["", "## Commercial potential"]
    if v.get("withheld"):
        lines.append("_Withheld (financial access not granted)._")
    elif v.get("low") is None and v.get("high") is None:
        lines.append("Unknown - no defensible estimate recorded (not zero).")
    else:
        lines.append(f"{v['low']} - {v['high']} {v['currency']} ({v['period']}); {v['classification']}; method: {v['method']}")
    lines += ["", "## Priority score", (f"Effective pursuit priority {sc.get('effective_priority')} (attractiveness {sc.get('commercial_attractiveness')}, "
                                        f"evidence confidence {sc.get('evidence_confidence')}, status {sc.get('status')}, policy v{sc.get('policy_version')}). "
                                        "Not a win probability.") if sc else "Not scored."]
    lines += ["", "## Assumptions"] + ([f"- {a}" for a in b["assumptions"]] or ["- none recorded"])
    lines += ["", "## Risks"] + ([f"- {a}" for a in b["risks"]] or ["- none recorded"])
    lines += ["", "## Validation findings"] + ([f"- [{f['severity']}] {f['message']}" for f in b["validation_findings"]] or ["- none / not run"])
    lines += ["", "## Evidence"]
    lines += [f"- [{e['classification']}] {e['source_name']}: \"{(e.get('excerpt') or e.get('assertion') or '')[:300]}\" (evidence {e['id']})"
              for e in b["evidence"]] or ["- No supporting evidence available."]
    if b["has_contradicting_evidence"]:
        lines.append("- Contradicting evidence exists; see Evidence Inspector.")
    lines += ["", "## Next action", b["next_action"] or "-", "", "## Discovery agenda (proposed)",
              "1. Confirm the business problem and its owner", "2. Understand current process, systems and providers",
              "3. Explore the outcomes in scope and how they are measured", "4. Agree next steps and stakeholders for a solution workshop"]
    return "\n".join(lines)


def brief_docx(md: str) -> bytes:
    import docx
    d = docx.Document()
    for line in md.splitlines():
        if line.startswith("# "):
            d.add_heading(line[2:], 0)
        elif line.startswith("## "):
            d.add_heading(line[3:], 1)
        elif line.startswith("- ") or line[:2].rstrip(".").isdigit():
            d.add_paragraph(line[2:].strip() if line.startswith("- ") else line, style="List Bullet" if line.startswith("- ") else None)
        elif line.strip():
            d.add_paragraph(line.replace("**", "").lstrip("> "))
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def brief_pptx(b: dict, md: str) -> bytes:
    from pptx import Presentation
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[0])
    s.shapes.title.text = b["title"][:120]
    s.placeholders[1].text = f"{b['code']} - AI hypothesis (not CRM pipeline) - validation: {b['validation_status']}"
    sections = md.split("\n## ")[1:]
    for sec in sections[:8]:
        head, _, body = sec.partition("\n")
        sl = p.slides.add_slide(p.slide_layouts[1])
        sl.shapes.title.text = head
        sl.placeholders[1].text = body.strip()[:1200] or "-"
    buf = io.BytesIO()
    p.save(buf)
    return buf.getvalue()
