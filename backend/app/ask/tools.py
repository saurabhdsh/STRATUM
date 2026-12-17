"""ASK STRATUM analytical tools: typed, parameterized, read-only and permission-scoped. Numbers come only from these
deterministic queries; no model-generated SQL is ever executed. Each tool returns {data, table?, chart?, sources, notes}."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.commercial.serialize import hypothesis_out
from app.models import BusinessSignal, BusinessUnit, OpportunityHypothesis, PursuitAction, PursuitPlan, ServicePractice, WhitespaceCandidate
from app.services import pipeline as pl
from app.services import presence as pres
from app.services import reports
from app.services.authz import AccountGrant

MAX_ROWS = 50


class ToolResult(BaseModel):
    tool: str
    account_id: str
    data: dict = {}
    table: dict | None = None
    chart: dict | None = None
    sources: list[dict] = []
    notes: list[str] = []
    empty: bool = False


@dataclass
class Tool:
    name: str
    description: str
    params: type[BaseModel]
    fn: Callable
    intents: list[str] = field(default_factory=list)  # example phrasings used by the retrieval-based router (not fixed handlers)
    numeric: bool = True
    needs_financial: bool = False


TOOLS: dict[str, Tool] = {}


def tool(name, description, params, intents, numeric=True, needs_financial=False):
    def deco(fn):
        TOOLS[name] = Tool(name, description, params, fn, intents, numeric, needs_financial)
        return fn
    return deco


def _names(db, aid):
    bus = {b.id: b.name for b in db.scalars(select(BusinessUnit).where(BusinessUnit.account_id == aid))}
    prs = {p.id: p.name for p in db.scalars(select(ServicePractice))}
    return bus, prs


# ---------------------------------------------------------------- pipeline


class NoParams(BaseModel):
    as_of: date | None = None


@tool("pipeline_summary", "Verified CRM pipeline totals: qualified, unqualified and combined, distinct opportunities, by currency.", NoParams,
      ["what is our qualified pipeline", "total unqualified pipeline", "how much pipeline do we have", "pipeline overview", "crm totals"],
      needs_financial=True)
def pipeline_summary(db: Session, g: AccountGrant, p: NoParams) -> ToolResult:
    s = pl.summary(db, g.account_id, p.as_of)
    if not s["has_data"]:
        return ToolResult(tool="pipeline_summary", account_id=g.account_id, empty=True, notes=["No committed CRM snapshot for this account."])
    rows = []
    for q in ("qualified", "unqualified"):
        for cur, amt in s[q]["amount_by_currency"].items():
            rows.append([q, cur, amt, s[q]["opportunity_count"], sum(s[q]["excluded"].values())])
    return ToolResult(tool="pipeline_summary", account_id=g.account_id, data={k: s[k] for k in ("qualified", "unqualified", "combined_reported", "scope")},
                      table={"title": "Verified CRM pipeline", "columns": ["qualification", "currency", "amount", "opportunities", "excluded (no amount)"],
                             "rows": rows},
                      chart={"type": "bar", "title": "Qualified vs unqualified (verified CRM)", "x": [r[0] + " " + r[1] for r in rows],
                             "series": [{"name": "amount", "data": [float(r[2]) for r in rows]}]},
                      sources=[{"type": "crm_snapshot", **sc} for sc in s["scope"]],
                      notes=["Distinct opportunities; amounts not summed across currencies.",
                             *(["Some opportunities have missing/conflicting amounts and are excluded, not zero."] if any(r[4] for r in rows) else [])])


class ByParams(BaseModel):
    dimension: Literal["business_unit", "practice"] = "business_unit"
    as_of: date | None = None


@tool("pipeline_by", "Qualified/unqualified CRM pipeline broken down by business unit or service practice.", ByParams,
      ["pipeline by business unit", "qualified and unqualified pipeline across practices", "show pipeline by practice", "which bu has most pipeline",
       "pipeline per practice"], needs_financial=True)
def pipeline_by(db, g, p: ByParams) -> ToolResult:
    r = pl.by_dimension(db, g.account_id, p.dimension, p.as_of)
    if not r["rows"]:
        return ToolResult(tool="pipeline_by", account_id=g.account_id, empty=True, notes=["No committed CRM data."])
    rows = []
    for x in r["rows"]:
        curs = sorted(set(x["qualified"]["amount_by_currency"]) | set(x["unqualified"]["amount_by_currency"])) or ["-"]
        for c in curs:
            rows.append([x["label"], c, x["qualified"]["amount_by_currency"].get(c, "0"), x["unqualified"]["amount_by_currency"].get(c, "0"),
                         x["qualified"]["opportunity_count"] + x["unqualified"]["opportunity_count"]])
    notes = [r["additivity"]]
    return ToolResult(tool="pipeline_by", account_id=g.account_id, data={"dimension": p.dimension, "rows": r["rows"]},
                      table={"title": f"CRM pipeline by {p.dimension.replace('_', ' ')}", "columns": [p.dimension, "currency", "qualified", "unqualified", "opportunities"],
                             "rows": rows, "additive": p.dimension == "business_unit"},
                      chart={"type": "stacked_bar", "title": f"Pipeline by {p.dimension.replace('_', ' ')}", "x": [r_[0] for r_ in rows],
                             "series": [{"name": "qualified", "data": [float(r_[2]) for r_ in rows]},
                                        {"name": "unqualified", "data": [float(r_[3]) for r_ in rows]}]},
                      sources=[{"type": "crm_snapshot", **sc} for sc in r["scope"]], notes=notes)


class MovementParams(BaseModel):
    from_date: date | None = None
    to_date: date | None = None


@tool("pipeline_movement", "Changes between two CRM snapshots: new, removed, qualified, stage/amount changes and deltas.", MovementParams,
      ["what changed since the previous crm snapshot", "pipeline movement", "new opportunities since last import", "what moved", "changes since last snapshot"],
      needs_financial=True)
def pipeline_movement(db, g, p: MovementParams) -> ToolResult:
    snaps = sorted({s["snapshot_date"] for s in pl.available_snapshots(db, g.account_id) if s.get("source_system", "crm") == "crm"})
    if p.from_date and p.to_date:
        a, b = p.from_date, p.to_date
    elif len(snaps) >= 2:
        a, b = (date.fromisoformat(snaps[-2]) if isinstance(snaps[-2], str) else snaps[-2]), (date.fromisoformat(snaps[-1]) if isinstance(snaps[-1], str) else snaps[-1])
    else:
        return ToolResult(tool="pipeline_movement", account_id=g.account_id, empty=True,
                          notes=[f"Movement requires two CRM snapshots; {len(snaps)} available."])
    m = pl.movement(db, g.account_id, a, b)
    if not m["available"]:
        return ToolResult(tool="pipeline_movement", account_id=g.account_id, empty=True, notes=[m["reason"]])
    rows = [[c["crm_id"], c["change"], ", ".join(f"{k}: {v['from']} -> {v['to']}" for k, v in (c.get("diffs") or {}).items())] for c in m["changes"]]
    return ToolResult(tool="pipeline_movement", account_id=g.account_id, data={k: m[k] for k in ("from", "to", "counts", "delta")},
                      table={"title": f"CRM changes {m['from']} -> {m['to']}", "columns": ["crm_id", "change", "details"], "rows": rows[:MAX_ROWS]},
                      sources=[{"type": "crm_snapshot", "snapshot_date": m["from"]}, {"type": "crm_snapshot", "snapshot_date": m["to"]}])


class OppParams(BaseModel):
    qualification: Literal["qualified", "unqualified", "any"] = "any"
    business_unit_id: str | None = None
    practice_id: str | None = None
    acceleration: bool = False
    limit: int = Field(10, ge=1, le=MAX_ROWS)


@tool("crm_opportunities", "List CRM opportunities (verified records) filtered by qualification, BU or practice; acceleration candidates.", OppParams,
      ["which unqualified opportunities can be accelerated", "list unqualified opportunities", "largest qualified opportunities",
       "crm opportunities in claims", "show opportunities"], needs_financial=True)
def crm_opportunities(db, g, p: OppParams) -> ToolResult:
    d = pl.drilldown(db, g.account_id, business_unit_id=p.business_unit_id, practice_id=p.practice_id)
    items = d["items"] if isinstance(d, dict) else d
    if p.qualification != "any":
        items = [i for i in items if i["qualification_state"] == p.qualification]
    notes = []
    if p.acceleration:
        items = [i for i in items if i["qualification_state"] == "unqualified" and i["normalized_stage"] not in ("won", "lost", "deferred")]
        notes.append("Acceleration candidates = open unqualified CRM pursuits, ranked by recorded amount; validate with the account team.")
    items.sort(key=lambda i: -(float(i["amount"]) if i["amount"] else -1))
    rows = [[i["crm_id"], i["name"], i["business_unit"], i["qualification_state"], i["normalized_stage"], i["amount"] or "unknown", i["currency"],
             i["close_date"]] for i in items[: p.limit]]
    return ToolResult(tool="crm_opportunities", account_id=g.account_id, data={"count": len(items)}, empty=not items,
                      table={"title": "CRM opportunities (verified records)", "columns": ["crm_id", "name", "business_unit", "qualification", "stage", "amount",
                                                                                          "currency", "close_date"], "rows": rows},
                      sources=[{"type": "crm_record", "crm_id": i["crm_id"], "lineage": i.get("lineage")} for i in items[: p.limit]], notes=notes)


# ---------------------------------------------------------------- hypotheses & whitespace


class HypParams(BaseModel):
    whitespace_class: str | None = None
    business_unit_id: str | None = None
    practice_id: str | None = None
    ai_only: bool = False
    view: Literal["all", "high_potential_low_confidence", "no_evidence", "incomplete"] = "all"
    sort: Literal["priority", "right_to_win", "attractiveness"] = "priority"
    limit: int = Field(10, ge=1, le=MAX_ROWS)


@tool("hypotheses", "Ranked AI opportunity hypotheses (not pipeline) with scores, filters for class, BU, practice, AI transformation, "
      "high potential/low confidence, no evidence, incomplete scoring.", HypParams,
      ["top ai transformation opportunities", "top five opportunities", "which opportunities have high potential but low confidence",
       "which opportunities have no supporting evidence", "best whitespace opportunities", "recommended opportunities in pharmacy",
       "opportunities with incomplete scoring", "where should we focus"], numeric=False)
def hypotheses(db, g, p: HypParams) -> ToolResult:
    q = select(OpportunityHypothesis).where(OpportunityHypothesis.account_id == g.account_id, OpportunityHypothesis.duplicate_of.is_(None),
                                            OpportunityHypothesis.lifecycle_state.notin_(["rejected", "lost"]))
    for col, v in ((OpportunityHypothesis.whitespace_class, p.whitespace_class), (OpportunityHypothesis.business_unit_id, p.business_unit_id),
                   (OpportunityHypothesis.practice_id, p.practice_id)):
        if v:
            q = q.where(col == v)
    rows = [hypothesis_out(db, h, financial=g.financial_access) for h in db.scalars(q)]
    if p.ai_only:
        from app.models import Capability
        ai_caps = {c.id for c in db.scalars(select(Capability).where(Capability.is_ai.is_(True)))}
        keep = {h.id for h in db.scalars(q) if h.whitespace_class == "ai_transformation" or set(h.capability_ids or []) & ai_caps}
        rows = [r for r in rows if r["id"] in keep]
    notes = ["Hypotheses are AI-generated propositions, not CRM pipeline; scores are priority indicators, not win probabilities."]
    if p.view == "high_potential_low_confidence":
        rows = [r for r in rows if r["score"] and (r["score"]["commercial_attractiveness"] or 0) >= 50 and
                (r["score"]["evidence_confidence"] is None or r["score"]["evidence_confidence"] < 50)]
        notes.append("High potential = commercial attractiveness >= 50; low confidence = evidence confidence < 50 or unknown.")
    elif p.view == "no_evidence":
        rows = [r for r in rows if r["evidence_count"] == 0]
    elif p.view == "incomplete":
        rows = [r for r in rows if not r["score"] or r["score"]["status"] != "complete"]
    key = {"priority": "effective_priority", "right_to_win": "right_to_win", "attractiveness": "commercial_attractiveness"}[p.sort]
    rows.sort(key=lambda r: -((r["score"] or {}).get(key) or -1))
    top = rows[: p.limit]
    unscored = sum(1 for r in top if not r["score"])
    if unscored:
        notes.append(f"{unscored} listed hypotheses are not yet scored.")
    return ToolResult(tool="hypotheses", account_id=g.account_id, data={"count": len(rows), "items": top}, empty=not rows,
                      table={"title": "Opportunity hypotheses (AI, not pipeline)", "columns": ["code", "title", "business_unit", "class", "priority",
                                                                                                "confidence", "score_status", "evidence", "state"],
                             "rows": [[r["code"], r["title"], (r["business_unit"] or {}).get("name"), r["whitespace_class"],
                                       (r["score"] or {}).get("effective_priority"), (r["score"] or {}).get("evidence_confidence"),
                                       (r["score"] or {}).get("status"), r["evidence_count"], r["lifecycle_state"]] for r in top]},
                      chart={"type": "scatter", "title": "Commercial attractiveness vs right to win",
                             "points": [{"label": r["code"], "x": (r["score"] or {}).get("commercial_attractiveness"),
                                         "y": (r["score"] or {}).get("right_to_win")} for r in top if r["score"]]},
                      sources=[{"type": "hypothesis", "id": r["id"], "code": r["code"]} for r in top], notes=notes)


class WSParams(BaseModel):
    pass


@tool("whitespace_by_bu", "Whitespace position per business unit: hypotheses, candidate classes, unknown coverage and verified presence.", WSParams,
      ["where does tcs have the biggest whitespace", "whitespace by business unit", "which bus have the most whitespace",
       "compare whitespace positions", "whitespace summary"], numeric=False)
def whitespace_by_bu(db, g, p: WSParams) -> ToolResult:
    bus, _ = _names(db, g.account_id)
    agg = defaultdict(lambda: {"hypotheses": 0, "validated": 0, "unknown_coverage_candidates": 0, "confirmed_presence_cells": 0, "top_priority": None})
    for h in db.scalars(select(OpportunityHypothesis).where(OpportunityHypothesis.account_id == g.account_id, OpportunityHypothesis.duplicate_of.is_(None),
                                                            OpportunityHypothesis.lifecycle_state.notin_(["rejected", "lost"]))):
        a = agg[h.business_unit_id]
        a["hypotheses"] += 1
        if h.lifecycle_state not in ("discovered", "hypothesis_generated", "evidence_reviewed"):
            a["validated"] += 1
        sc = hypothesis_out(db, h, financial=False)["score"]
        if sc and sc["effective_priority"] is not None:
            a["top_priority"] = max(a["top_priority"] or 0, sc["effective_priority"])
    for c in db.scalars(select(WhitespaceCandidate).where(WhitespaceCandidate.account_id == g.account_id, WhitespaceCandidate.whitespace_class == "unknown_coverage")):
        agg[c.business_unit_id]["unknown_coverage_candidates"] += 1
    for c in pres.coverage(db, g.account_id)["cells"]:
        if c["state"] == "confirmed_presence":
            agg[c["business_unit_id"]]["confirmed_presence_cells"] += 1
    rows = sorted(([bus.get(k, "Unassigned"), v["hypotheses"], v["validated"], v["top_priority"], v["unknown_coverage_candidates"], v["confirmed_presence_cells"]]
                   for k, v in agg.items()), key=lambda r: (-(r[3] or 0), -r[1]))
    return ToolResult(tool="whitespace_by_bu", account_id=g.account_id, data={"rows": rows}, empty=not rows,
                      table={"title": "Whitespace position by business unit", "columns": ["business_unit", "hypotheses", "leader-reviewed+",
                                                                                         "top priority score", "unknown-coverage candidates",
                                                                                         "confirmed presence cells"], "rows": rows},
                      chart={"type": "bar", "title": "Hypotheses by business unit", "x": [r[0] for r in rows],
                             "series": [{"name": "hypotheses", "data": [r[1] for r in rows]}]},
                      notes=["'Biggest whitespace' is ranked by top effective priority, then hypothesis count - not by monetary size, which is unknown "
                             "unless defensible estimates exist."])


class PresenceParams(BaseModel):
    business_unit_id: str | None = None


@tool("presence_gaps", "Verified TCS presence vs unknown coverage per BU; data gaps and lowest verified penetration.", PresenceParams,
      ["where are our presence data gaps", "which bus have the lowest verified tcs penetration", "tcs presence by business unit",
       "where do we have no presence", "coverage gaps", "existing tcs revenue"], numeric=True)
def presence_gaps(db, g, p: PresenceParams) -> ToolResult:
    bus, prs = _names(db, g.account_id)
    cov = pres.coverage(db, g.account_id)
    per = defaultdict(lambda: defaultdict(int))
    for c in cov["cells"]:
        per[c["business_unit_id"]][c["state"]] += 1
    rows = []
    for bid, name in sorted(bus.items(), key=lambda kv: kv[1]):
        if p.business_unit_id and bid != p.business_unit_id:
            continue
        s = per.get(bid, {})
        known = sum(s.values())
        rows.append([name, s.get("confirmed_presence", 0), s.get("limited_presence", 0), s.get("verified_absent", 0), len(prs) - known])
    rows.sort(key=lambda r: (r[1], -r[4]))
    notes = ["Cells without recorded presence data are UNKNOWN, not absent. Penetration ratios are not computed because revenue/spend "
             "denominators are not verified."]
    rev = pres.revenue_summary(db, g.account_id) if g.financial_access else {"status": "withheld"}
    if rev.get("status") == "unknown":
        notes.append("No verified TCS revenue has been loaded for this account; existing revenue is unknown (not zero).")
    return ToolResult(tool="presence_gaps", account_id=g.account_id, data={"rows": rows, "data_availability": cov["data_availability"],
                                                                            "revenue_status": rev.get("status")},
                      table={"title": "Verified presence by business unit (practice cells)", "columns": ["business_unit", "confirmed", "limited",
                                                                                                        "verified absent", "unknown"], "rows": rows},
                      notes=notes, empty=not rows)


class SignalParams(BaseModel):
    days: int = Field(365, ge=1, le=3650)
    business_unit_id: str | None = None


@tool("recent_signals", "Customer developments and signals that could trigger opportunities, with dates, impact and evidence status.", SignalParams,
      ["what customer developments could trigger new opportunities", "recent news", "latest signals", "acquisitions and investments",
       "what is the customer investing in", "market developments"], numeric=False)
def recent_signals(db, g, p: SignalParams) -> ToolResult:
    since = date.today() - timedelta(days=p.days)
    q = select(BusinessSignal).where(BusinessSignal.account_id == g.account_id)
    if p.business_unit_id:
        q = q.where(BusinessSignal.business_unit_id == p.business_unit_id)
    bus, _ = _names(db, g.account_id)
    sigs = [s for s in db.scalars(q) if not s.signal_date or s.signal_date >= since]
    sigs.sort(key=lambda s: s.signal_date or date.min, reverse=True)
    rows = [[s.signal_date.isoformat() if s.signal_date else "undated", s.title, s.signal_type, s.impact or "unclassified", bus.get(s.business_unit_id, "-"),
             s.classification] for s in sigs[:MAX_ROWS]]
    return ToolResult(tool="recent_signals", account_id=g.account_id, data={"count": len(sigs)}, empty=not sigs,
                      table={"title": f"Customer signals (last {p.days} days)", "columns": ["date", "signal", "type", "impact", "business_unit", "classification"],
                             "rows": rows}, sources=[{"type": "business_signal", "id": s.id} for s in sigs[:MAX_ROWS]],
                      notes=["Signals marked ai_inferred or unverified require validation."])


class ActionParams(BaseModel):
    days: int = Field(30, ge=1, le=120)


@tool("next_actions", "Pursuit plan actions due in the next N days with owners, status and blockers.", ActionParams,
      ["what should the account team do over the next 30 days", "upcoming actions", "overdue pursuit actions", "next steps for the team",
       "what is blocked"], numeric=False)
def next_actions(db, g, p: ActionParams) -> ToolResult:
    today = date.today()
    plans = {pl_.id: pl_ for pl_ in db.scalars(select(PursuitPlan).where(PursuitPlan.account_id == g.account_id, PursuitPlan.status.in_(["proposed", "active"])))}
    acts = [a for a in db.scalars(select(PursuitAction).where(PursuitAction.plan_id.in_(list(plans) or [""])))
            if a.status not in ("done", "cancelled") and a.due_date and a.due_date <= today + timedelta(days=p.days)]
    acts.sort(key=lambda a: a.due_date)
    codes = {h.id: h.code for h in db.scalars(select(OpportunityHypothesis).where(OpportunityHypothesis.account_id == g.account_id))}
    rows = [[a.due_date.isoformat(), codes.get(plans[a.plan_id].hypothesis_id), a.phase, a.title, a.stakeholder_role, a.owner_status, a.status,
             "OVERDUE" if a.due_date < today else ""] for a in acts[:MAX_ROWS]]
    return ToolResult(tool="next_actions", account_id=g.account_id, data={"count": len(acts)}, empty=not acts,
                      table={"title": f"Pursuit actions due in the next {p.days} days", "columns": ["due", "hypothesis", "phase", "action", "stakeholder",
                                                                                                    "owner", "status", "flag"], "rows": rows},
                      notes=["Proposed owners/milestones are not commitments until accepted."])


class DetailParams(BaseModel):
    reference: str = Field(description="Hypothesis code (HYP-00001) or words from its title")


@tool("hypothesis_detail", "Why pursue a specific opportunity: problem, evidence, capabilities, score explanation, risks and next action.",
      DetailParams, ["why should we pursue claims modernization", "explain this opportunity", "tell me about HYP-00001", "rationale for the opportunity"],
      numeric=False)
def hypothesis_detail(db, g, p: DetailParams) -> ToolResult:
    from app.ingestion.normalize import norm_text, similarity
    hs = list(db.scalars(select(OpportunityHypothesis).where(OpportunityHypothesis.account_id == g.account_id, OpportunityHypothesis.duplicate_of.is_(None))))
    ref = norm_text(p.reference)
    best = next((h for h in hs if norm_text(h.code) == ref), None)
    if not best and hs:
        scored = sorted(((max(similarity(p.reference, h.title), _overlap(ref, norm_text(h.title + " " + h.business_problem))), h) for h in hs),
                        key=lambda t: -t[0])
        if scored[0][0] >= 0.34:
            best = scored[0][1]
    if not best:
        return ToolResult(tool="hypothesis_detail", account_id=g.account_id, empty=True, notes=[f"No hypothesis matches '{p.reference}'."])
    b = reports.brief(db, g, best)
    sc = b.get("score") or {}
    facts = [["Business unit", (b["business_unit"] or {}).get("name")], ["Whitespace class", b["whitespace_class"]], ["TCS presence", b["tcs_presence"]],
             ["Lifecycle", b["lifecycle_state"]], ["Validation", b["validation_status"]], ["Effective priority", sc.get("effective_priority")],
             ["Evidence confidence", sc.get("evidence_confidence")], ["Capabilities", ", ".join(c["name"] for c in b["capabilities"])]]
    return ToolResult(tool="hypothesis_detail", account_id=g.account_id,
                      data={"code": b["code"], "title": b["title"], "problem": b["business_problem"], "solution": b["solution_summary"],
                            "assumptions": b["assumptions"], "risks": b["risks"], "next_action": b["next_action"],
                            "factor_explanations": {k: v.get("explanation") for k, v in (sc.get("factors") or {}).items() if not k.startswith("_")}},
                      table={"title": f"{b['code']} - {b['title']}", "columns": ["attribute", "value"], "rows": facts},
                      sources=[{"type": "evidence", "id": e["id"], "source_name": e["source_name"], "excerpt": (e.get("excerpt") or "")[:300],
                                "classification": e["classification"]} for e in b["evidence"]],
                      notes=([] if b["evidence"] else ["No supporting evidence is linked to this hypothesis."]))


def _overlap(a: str, b: str) -> float:
    ta, tb = set(a.split()) - {"the", "a", "of", "we", "should", "why", "pursue"}, set(b.split())
    return len(ta & tb) / len(ta) if ta else 0.0


class SearchParams(BaseModel):
    query: str


@tool("search_evidence", "Hybrid keyword/semantic search over permitted account documents and evidence passages (with provenance).", SearchParams,
      ["what are the customer's strategic priorities", "what does the annual report say about", "find evidence about", "what is the strategy",
       "documents mentioning"], numeric=False)
def search_evidence(db, g, p: SearchParams) -> ToolResult:
    from app.knowledge.retrieval import search_passages
    res = search_passages(db, g, p.query, limit=6, include_global=False)
    return ToolResult(tool="search_evidence", account_id=g.account_id, data={"count": len(res)}, empty=not res,
                      sources=[{"type": "passage", "passage_id": r["passage_id"], "document_id": r["document_id"], "title": r["document_title"],
                                "location": r["location"], "excerpt": r["text"][:500], "publication_date": r["publication_date"],
                                "access_scope": r["access_scope"], "is_synthetic": r["is_synthetic"]} for r in res],
                      notes=[f"Retrieval: {res[0]['retrieval']['embedding_model']} (semantic={res[0]['retrieval']['semantic']})"] if res else [])


@tool("kpis", "Executive KPIs: hypotheses, validated whitespace, approved pursuits, conversion rates, evidence coverage, data quality.", NoParams,
      ["how are we converting hypotheses into pipeline", "conversion performance", "executive kpis", "account dashboard numbers", "evidence coverage"])
def kpis(db, g, p: NoParams) -> ToolResult:
    k = reports.kpis(db, g)
    conv = k["conversion"]
    rows = [["Hypotheses", k["hypotheses"]["total"]], ["Validated whitespace", k["validated_whitespace"]["count"]],
            ["Approved pursuits", k["approved_pursuits"]],
            ["Hypothesis -> pursuit", f"{conv['hypothesis_to_pursuit']['numerator']}/{conv['hypothesis_to_pursuit']['denominator']}"],
            ["Pursuit -> CRM", f"{conv['pursuit_to_crm']['numerator']}/{conv['pursuit_to_crm']['denominator']}"],
            ["Evidence coverage", f"{k['evidence_coverage']['numerator']}/{k['evidence_coverage']['denominator']}"],
            ["Open data-quality issues", k["data_quality"]["open_issues"]]]
    return ToolResult(tool="kpis", account_id=g.account_id, data=k, table={"title": "Executive KPIs", "columns": ["metric", "value"], "rows": rows},
                      notes=["AI-assisted pipeline is an association, not proof of causation."])


class CompetitorParams(BaseModel):
    competitor: str | None = Field(None, description="competitor name or alias; omit for the whole landscape")
    business_unit_id: str | None = None


@tool("competitor_landscape", "Competitors at the account: recorded incumbents/presence by BU and practice, renewal windows, CRM opportunities "
      "naming each competitor (open/won/lost), and mentions in account documents. Never infers competitor revenue or share.", CompetitorParams,
      ["how are competitors doing", "where is accenture present", "who are the incumbents", "competitive landscape", "which competitors do we face",
       "where can we displace an incumbent", "competitor renewal windows", "win rate against competitors"], numeric=True)
def competitor_landscape(db, g, p: CompetitorParams) -> ToolResult:
    from app.services import competition
    land = competition.landscape(db, g.account_id, g)
    comps = land["competitors"]
    if p.competitor:
        c = competition.resolve(db, p.competitor)
        comps = [x for x in comps if c and x["id"] == c.id]
        if not comps:
            return ToolResult(tool="competitor_landscape", account_id=g.account_id, empty=True,
                              notes=[f"'{p.competitor}' is not in the competitor registry."])
    bus, _ = _names(db, g.account_id)
    if p.business_unit_id:
        bn = bus.get(p.business_unit_id)
        comps = [{**x, "presence": [pp for pp in x["presence"] if pp["business_unit_id"] == p.business_unit_id],
                  "crm": {**x["crm"], "records": [r for r in x["crm"]["records"] if r["business_unit_id"] == p.business_unit_id]}}
                 for x in comps if bn in x["business_units"]]
    recorded = [x for x in comps if x["status"] == "data_recorded"]
    rows = []
    for x in recorded[:MAX_ROWS]:
        cr = x["crm"]
        wr = cr["tcs_win_rate"]
        rows.append([x["name"], len(x["presence"]), ", ".join(x["business_units"]) or "-", x["renewal_windows"], cr["opportunities"],
                     cr["open"], f"{cr['won']}/{cr['lost']}", f"{wr['numerator']}/{wr['denominator']}" if wr else "n/a", len(x["mentions"])])
    notes = list(land["notes"])
    unknown = [x["name"] for x in comps if x["status"] != "data_recorded"]
    if unknown:
        notes.append("No account data recorded (unknown, not absent) for: " + ", ".join(unknown[:15]))
    detail = []
    for x in recorded[:5]:
        for pp in x["presence"]:
            detail.append({"type": "competitor_presence", "id": pp["id"], "competitor": x["name"], "business_unit": pp["business_unit"],
                           "practice": pp["practice"], "relationship": pp["relationship"], "contract_end": pp["contract_end"],
                           "classification": pp["classification"]})
        for m in x["mentions"][:3]:
            detail.append({"type": "passage" if m["kind"] == "document" else "business_signal", "id": m.get("passage_id") or m.get("signal_id"),
                           "title": m["title"], "excerpt": m["excerpt"][:300], "competitor": x["name"]})
    return ToolResult(tool="competitor_landscape", account_id=g.account_id, data={"summary": land["summary"], "competitors": len(recorded)},
                      table={"title": "Competitive landscape (recorded data only)",
                             "columns": ["competitor", "presence records", "business units", "renewal windows", "crm opps naming", "open",
                                         "TCS won/lost", "TCS win rate", "document mentions"], "rows": rows},
                      sources=detail, notes=notes, empty=not rows)


class OfferingParams(BaseModel):
    offering: str | None = Field(None, description="TCS offering name (e.g. a platform or Immersion Day); omit for all offerings")
    business_unit_id: str | None = None


@tool("offering_positioning", "Where TCS offerings (platforms/IP, accelerators, solutions, engagement formats like Immersion Day) fit this "
      "account: matched opportunity hypotheses per business unit and catalog gaps.", OfferingParams,
      ["where can we position our platforms", "which opportunities fit our offerings", "where should we run an immersion day",
       "tcs offerings for this account", "which business units need our platform", "offering fit"], numeric=False)
def offering_positioning(db, g, p: OfferingParams) -> ToolResult:
    from app.models import Solution
    from app.ingestion.normalize import norm_text
    offs = list(db.scalars(select(Solution)))
    if p.offering:
        on = norm_text(p.offering)
        offs = [o for o in offs if on in {norm_text(x) for x in [o.name, *(o.aliases or [])]} or norm_text(o.name) in on]
        if not offs:
            return ToolResult(tool="offering_positioning", account_id=g.account_id, empty=True, notes=[f"'{p.offering}' is not in the offerings catalog."])
    ids = {o.id for o in offs}
    bus, _ = _names(db, g.account_id)
    rows, srcs = [], []
    q = select(OpportunityHypothesis).where(OpportunityHypothesis.account_id == g.account_id, OpportunityHypothesis.duplicate_of.is_(None))
    if p.business_unit_id:
        q = q.where(OpportunityHypothesis.business_unit_id == p.business_unit_id)
    for h in db.scalars(q):
        for m in h.offering_matches or []:
            if m["offering_id"] in ids:
                rec = next((r["title"] for r in h.engagement_recommendations or [] if r["for_offering_id"] == m["offering_id"]), "-")
                rows.append([m["name"], h.code, h.title, bus.get(h.business_unit_id, "-"), round(m["score"], 2), rec])
                srcs.append({"type": "opportunity_hypothesis", "id": h.id, "code": h.code, "label": "AI hypothesis - not CRM pipeline"})
    rows.sort(key=lambda r: -r[4])
    gaps = [o.name for o in offs if o.offering_type != "engagement_format" and not (o.approved and (o.description or "").strip())]
    notes = ["Matches are AI hypotheses against the offerings catalog, not CRM pipeline."]
    if gaps:
        notes.append("Not matchable until an approved description is supplied: " + ", ".join(gaps))
    return ToolResult(tool="offering_positioning", account_id=g.account_id, data={"matches": len(rows), "catalog_gaps": gaps},
                      table={"title": "TCS offering positioning", "columns": ["offering", "hypothesis", "title", "business_unit", "match score",
                                                                              "recommended session"], "rows": rows[:MAX_ROWS]},
                      sources=srcs[:MAX_ROWS], notes=notes, empty=not rows)


def run_tool(db, grant: AccountGrant, name: str, params: dict) -> ToolResult:
    t = TOOLS[name]
    p = t.params.model_validate(params or {})
    if t.needs_financial and not grant.financial_access:
        return ToolResult(tool=name, account_id=grant.account_id, empty=True, notes=["Financial data withheld: financial access not granted."])
    r = t.fn(db, grant, p)
    _ = Decimal
    return r
