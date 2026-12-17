"""The eleven specialized agents (+ context enrichment). Deterministic tools do arithmetic and rule evaluation; the LLM is
used only for semantic extraction (Customer Research), and its output is grounded-checked before persistence."""
from __future__ import annotations

import hashlib
import re
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.agents.base import AgentContext, AgentSkipped, agent
from app.commercial import planning, scoring, whitespace
from app.commercial.matching import Matcher
from app.commercial.validation import apply_validation
from app.ingestion.normalize import norm_text, parse_amount, parse_date, similarity
from app.knowledge import graph
from app.knowledge.context import build_envelope
from app.knowledge.evidence import create_evidence, link_entity
from app.llm.gateway import detect_injection, wrap_untrusted
from app.models import (
    BusinessProblem, BusinessSignal, BusinessUnit, CrmOpportunity, DataQualityIssue, FinancialMetric, LearningProposal, OpportunityHypothesis,
    OpportunityPracticeMapping, OpportunityScore, PursuitPlan, SourceDocument, SourcePassage, StrategicPriority, UserFeedback,
)
from app.services import pipeline as pl
from app.services import presence as pres

# ---------------------------------------------------------------- 1. Customer Research (LLM, grounded)


class ResearchItem(BaseModel):
    kind: Literal["priority", "signal", "problem", "financial_metric"]
    title: str = Field(max_length=300)
    description: str
    business_unit_hint: str | None = None
    signal_type: str | None = None
    date: str | None = None
    value_text: str | None = None
    source_passage_id: str
    verbatim_excerpt: str = Field(description="Exact quote from the passage supporting the item")
    confidence: float = Field(ge=0, le=1)


class ResearchLLMOutput(BaseModel):
    items: list[ResearchItem]
    notes: str = ""


class ResearchOutput(BaseModel):
    sources_considered: int
    fetched_urls: list[dict]
    proposed: int
    accepted: dict[str, int]
    rejected: list[dict]
    injection_flags: list[dict]
    model: dict | None = None


RESEARCH_INSTRUCTIONS = (
    "Extract customer business intelligence from the sources: strategic priorities, business problems, material business signals "
    "(investments, acquisitions, partnerships, regulatory, earnings, technology, leadership changes) and reported financial metrics. "
    "Each item MUST cite exactly one source_passage_id and include a verbatim_excerpt copied exactly from that passage. "
    "Do not infer facts not stated in the sources. Use ISO dates when the source states a date. If nothing qualifies, return an empty list."
)


def _grounded(excerpt: str, passage: str) -> bool:
    e, p = norm_text(excerpt), norm_text(passage)
    return len(e) >= 12 and e in p


@agent("customer_research", "1.0", "Extracts dated, source-backed priorities, problems, signals and financial metrics from account "
       "documents and approved public URLs (SSRF-protected). Requires a configured LLM provider; never fabricates.",
       ResearchOutput, uses_llm=True, deterministic=False, tools=["fetch_url", "ingest_document", "hybrid_search", "llm.extract"])
def customer_research(ctx: AgentContext) -> ResearchOutput:
    from app.knowledge.documents import ingest_document
    from app.knowledge.fetch import BlockedURL, fetch_url
    from app.knowledge.retrieval import search_passages
    if not ctx.gateway.configured:
        raise AgentSkipped("No LLM provider configured; research extraction not performed (no data fabricated)")
    fetched = []
    for url in ctx.params.urls[:10]:
        try:
            f = fetch_url(url)
            doc = ingest_document(ctx.db, account_id=ctx.account_id, user_id=None, filename=url.rsplit("/", 1)[-1] or "page.html",
                                  data=f.content, title=url, source_type="web_page", origin="external", url=f.final_url,
                                  content_type=f.content_type, credibility=0.6)
            fetched.append({"url": url, "status": "ingested", "document_id": doc.id})
        except BlockedURL as e:
            fetched.append({"url": url, "status": "blocked", "reason": e.message})
        except Exception as e:  # noqa: BLE001 - surfaced, not hidden
            fetched.append({"url": url, "status": "failed", "reason": type(e).__name__})
        ctx.trace("fetch", **fetched[-1])
    ctx.db.commit()
    query = ctx.params.query or "strategy priorities investment transformation acquisition partnership regulatory earnings growth cost"
    passages = search_passages(ctx.db, ctx.grant, query, limit=24, include_global=False)
    if not passages:
        docs = ctx.db.scalars(select(SourceDocument.id).where(SourceDocument.account_id == ctx.account_id)).all()
        if docs:
            rows = ctx.db.scalars(select(SourcePassage).where(SourcePassage.document_id.in_(docs)).limit(24)).all()
            passages = [{"passage_id": p.id, "document_id": p.document_id, "text": p.text, "document_title": "", "publication_date": None,
                         "source_type": None, "access_scope": "account", "source_credibility": None} for p in rows
                        if p.account_id == ctx.account_id]
    if not passages:
        raise AgentSkipped("No account documents available to research; upload documents or provide approved URLs")
    by_id = {p["passage_id"]: p for p in passages}
    flags = []
    blocks = []
    for p in passages:
        inj = detect_injection(p["text"])
        if inj:
            flags.append({"passage_id": p["passage_id"], "patterns": inj})
        blocks.append(wrap_untrusted(p["passage_id"], p["text"][:4000], {"title": p.get("document_title") or "", "date": p.get("publication_date") or ""}))
    ctx.trace("retrieved", passages=len(passages), injection_flags=len(flags))
    out, meta = ctx.gateway.complete_json(purpose="customer_research.extract", tier="economical", instructions=RESEARCH_INSTRUCTIONS,
                                          payload="\n\n".join(blocks), schema=ResearchLLMOutput, step_id=ctx.step_id)
    ctx.trace("llm", **{k: meta[k] for k in ("model", "tokens_in", "tokens_out", "cost_usd")})
    bus = list(ctx.db.scalars(select(BusinessUnit).where(BusinessUnit.account_id == ctx.account_id, BusinessUnit.review_status != "rejected")))
    accepted, rejected = Counter(), []
    for it in out.items:
        p = by_id.get(it.source_passage_id)
        if not p:
            rejected.append({"title": it.title, "reason": "cited passage was not provided"})
            continue
        if not _grounded(it.verbatim_excerpt, p["text"]):
            rejected.append({"title": it.title, "reason": "excerpt not found verbatim in cited passage"})
            continue
        bu_id = None
        if it.business_unit_hint:
            best = max(bus, key=lambda b: max([similarity(it.business_unit_hint, n) for n in [b.name, *(b.aliases or [])]]), default=None)
            if best and max(similarity(it.business_unit_hint, n) for n in [best.name, *(best.aliases or [])]) >= 0.85:
                bu_id = best.id
        d = parse_date(it.date) if it.date else None
        ent_type, ent = _persist_research(ctx, it, bu_id, d)
        if ent is None:
            rejected.append({"title": it.title, "reason": ent_type})
            continue
        ev = create_evidence(ctx.db, account_id=ctx.account_id, actor_id=ctx.run_id, actor_type="agent", source_type=p.get("source_type") or "document",
                             source_name=p.get("document_title") or "document", passage_id=p["passage_id"], excerpt=it.verbatim_excerpt[:2000],
                             assertion=it.title, extraction_confidence=it.confidence, extraction_method=f"llm:{meta['model']}",
                             classification="source_backed", source_credibility=p.get("source_credibility"),
                             publication_date=parse_date(p["publication_date"]) if p.get("publication_date") else None)
        link_entity(ctx.db, ev, ent_type, ent.id)
        accepted[it.kind] += 1
    ctx.db.commit()
    return ResearchOutput(sources_considered=len(passages), fetched_urls=fetched, proposed=len(out.items), accepted=dict(accepted),
                          rejected=rejected, injection_flags=flags, model=meta)


def _persist_research(ctx, it: ResearchItem, bu_id, d):
    db, aid = ctx.db, ctx.account_id
    if it.kind == "signal":
        key = hashlib.sha256(f"{it.title.lower().strip()}|{d}".encode()).hexdigest()[:64]
        dup = db.scalar(select(BusinessSignal).where(BusinessSignal.account_id == aid, BusinessSignal.dedupe_key == key))
        if dup:
            return "business_signal", dup
        s = BusinessSignal(account_id=aid, business_unit_id=bu_id, signal_type=(it.signal_type or "announcement")[:60], title=it.title,
                           summary=it.description, signal_date=d, classification="ai_inferred", origin="agent", dedupe_key=key)
        db.add(s)
        db.flush()
        return "business_signal", s
    if it.kind == "priority":
        for p in db.scalars(select(StrategicPriority).where(StrategicPriority.account_id == aid)):
            if similarity(p.title, it.title) >= 0.9:
                return "strategic_priority", p
        p = StrategicPriority(account_id=aid, business_unit_id=bu_id, title=it.title, description=it.description, classification="ai_inferred",
                              confidence=it.confidence, effective_date=d, origin="agent")
        db.add(p)
        db.flush()
        return "strategic_priority", p
    if it.kind == "problem":
        for p in db.scalars(select(BusinessProblem).where(BusinessProblem.account_id == aid)):
            if similarity(p.title, it.title) >= 0.9:
                return "business_problem", p
        p = BusinessProblem(account_id=aid, business_unit_id=bu_id, title=it.title, description=it.description, classification="ai_inferred",
                            origin="agent")
        db.add(p)
        db.flush()
        return "business_problem", p
    # financial metric: the stated value must appear in the verbatim excerpt
    if not it.value_text or norm_text(it.value_text) not in norm_text(it.verbatim_excerpt):
        return "financial value not present in excerpt", None
    val, cur, err = parse_amount(it.value_text)
    if val is None:
        return "financial value not parseable", None
    m = FinancialMetric(account_id=aid, business_unit_id=bu_id, metric_name=it.title[:120], value=val, currency=cur, as_of=d,
                        classification="source_backed")
    db.add(m)
    db.flush()
    return "financial_metric", m


# ---------------------------------------------------------------- 2. Business Mapping (deterministic)

class MappingOutput(BaseModel):
    assigned: int
    routed_to_review: int
    proposed_bus_pending_review: int
    graph: dict


def _bu_mentions(text: str, bus: list[BusinessUnit]) -> list[BusinessUnit]:
    t = f" {norm_text(text)} "
    hits = []
    for b in bus:
        names = [b.name, *(b.aliases or [])]
        if any(len(norm_text(n)) >= 3 and f" {norm_text(n)} " in t for n in names):
            hits.append(b)
    return hits


@agent("business_mapping", "1.0", "Maps priorities, problems and signals to business units via names/aliases; ambiguous or missing "
       "mappings go to the human review queue; projects the account into the typed knowledge graph.", MappingOutput,
       tools=["bu_resolver", "review_queue", "graph.sync"])
def business_mapping(ctx: AgentContext) -> MappingOutput:
    db, aid = ctx.db, ctx.account_id
    bus = list(db.scalars(select(BusinessUnit).where(BusinessUnit.account_id == aid, BusinessUnit.review_status != "rejected")))
    assigned = routed = 0
    for model, etype, text_of in ((StrategicPriority, "strategic_priority", lambda x: f"{x.title} {x.description}"),
                                  (BusinessProblem, "business_problem", lambda x: f"{x.title} {x.description}"),
                                  (BusinessSignal, "business_signal", lambda x: f"{x.title} {x.summary}")):
        for e in db.scalars(select(model).where(model.account_id == aid, model.business_unit_id.is_(None))):
            hits = _bu_mentions(text_of(e), bus)
            if len(hits) == 1:
                e.business_unit_id = hits[0].id
                assigned += 1
                ctx.trace("assigned", entity=etype, id=e.id, bu=hits[0].name)
            else:
                exists = db.scalar(select(DataQualityIssue).where(DataQualityIssue.account_id == aid, DataQualityIssue.entity_id == e.id,
                                                                  DataQualityIssue.issue_type == "bu_mapping_review", DataQualityIssue.status == "open"))
                if not exists:
                    db.add(DataQualityIssue(account_id=aid, issue_type="bu_mapping_review", severity="warning", is_review_item=True,
                                            entity_type=etype, entity_id=e.id,
                                            message=("Ambiguous BU mapping: " + ", ".join(h.name for h in hits)) if hits else
                                            "No business unit could be identified",
                                            details={"candidates": [h.id for h in hits]}))
                    routed += 1
    db.flush()
    pending = db.scalar(select(func.count()).select_from(BusinessUnit).where(BusinessUnit.account_id == aid, BusinessUnit.review_status == "proposed")) or 0
    g = graph.sync_account_graph(db, aid)
    db.commit()
    return MappingOutput(assigned=assigned, routed_to_review=routed, proposed_bus_pending_review=pending, graph=g)


# ---------------------------------------------------------------- 3. Account Presence (deterministic)

class PresenceOutput(BaseModel):
    cells_by_state: dict[str, int]
    data_availability: dict
    business_units_without_presence_data: list[str]
    note: str


@agent("account_presence", "1.0", "Reconciles revenue, engagements and validated absence into BU x practice coverage; distinguishes "
       "verified presence from unknown coverage.", PresenceOutput, tools=["presence.coverage"])
def account_presence(ctx: AgentContext) -> PresenceOutput:
    cov = pres.coverage(ctx.db, ctx.account_id)
    states = Counter(c["state"] for c in cov["cells"])
    with_data = {c["business_unit_id"] for c in cov["cells"]}
    bus = ctx.db.scalars(select(BusinessUnit).where(BusinessUnit.account_id == ctx.account_id, BusinessUnit.review_status != "rejected")).all()
    return PresenceOutput(cells_by_state=dict(states), data_availability=cov["data_availability"],
                          business_units_without_presence_data=[b.name for b in bus if b.id not in with_data],
                          note="Cells without recorded data are 'unknown', not absent; missing revenue is unknown, not zero.")


# ---------------------------------------------------------------- 4. Pipeline Intelligence (deterministic)

class PipelineOutput(BaseModel):
    has_data: bool
    summary: dict
    possible_duplicates: list[dict]
    missing_bu: list[str]
    missing_practice: list[str]
    stagnant: list[dict]
    stage_inconsistencies: list[dict]
    concentration: dict
    acceleration_candidates: list[dict]


@agent("pipeline_intelligence", "1.0", "Analyzes qualified/unqualified pipeline: duplicates, missing mappings, stagnation, stage "
       "inconsistencies, concentration and acceleration potential. All numbers from deterministic queries.", PipelineOutput,
       tools=["pipeline.summary", "sql.read_only"])
def pipeline_intelligence(ctx: AgentContext) -> PipelineOutput:
    db, aid, today = ctx.db, ctx.account_id, date.today()
    summ = pl.summary(db, aid)
    opps = list(db.scalars(select(CrmOpportunity).where(CrmOpportunity.account_id == aid, CrmOpportunity.is_active.is_(True))))
    by_name = defaultdict(list)
    for o in opps:
        if o.name:
            by_name[norm_text(o.name)].append(o.crm_id)
    dups = [{"name": n, "crm_ids": ids} for n, ids in by_name.items() if len(ids) > 1]
    mapped = set(db.scalars(select(OpportunityPracticeMapping.opportunity_id).join(
        CrmOpportunity, CrmOpportunity.latest_snapshot_id == OpportunityPracticeMapping.snapshot_id).where(CrmOpportunity.account_id == aid)))
    open_stages = {"prospect", "qualifying", "qualified", "proposal", "negotiation", "unknown"}
    stagnant = [{"crm_id": o.crm_id, "close_date": o.close_date.isoformat(), "stage": o.normalized_stage} for o in opps
                if o.close_date and o.close_date < today and o.normalized_stage in open_stages]
    incons = [{"crm_id": o.crm_id, "stage": o.normalized_stage, "qualification": o.qualification_state} for o in opps
              if (o.qualification_state == "qualified" and o.normalized_stage in ("prospect",)) or
              (o.qualification_state == "unqualified" and o.normalized_stage in ("negotiation", "won"))]
    conc = {}
    by_cur = defaultdict(list)
    for o in opps:
        if o.amount is not None and o.amount_status == "actual" and o.qualification_state in ("qualified", "unqualified"):
            by_cur[o.currency or "UNK"].append(o.amount)
    for cur, amts in by_cur.items():
        amts.sort(reverse=True)
        total = sum(amts, Decimal(0))
        conc[cur] = {"opportunities": len(amts), "total": str(total), "top5_share": float(round(sum(amts[:5], Decimal(0)) / total, 4)) if total else None}
    accel = sorted([o for o in opps if o.qualification_state == "unqualified" and o.amount is not None and o.amount_status == "actual"
                    and o.business_unit_id and o.normalized_stage not in ("won", "lost", "deferred")], key=lambda o: -o.amount)[:10]
    return PipelineOutput(has_data=summ["has_data"], summary={k: summ[k] for k in ("qualified", "unqualified", "opportunity_count") if k in summ},
                          possible_duplicates=dups, missing_bu=[o.crm_id for o in opps if not o.business_unit_id],
                          missing_practice=[o.crm_id for o in opps if o.id not in mapped], stagnant=stagnant, stage_inconsistencies=incons,
                          concentration=conc, acceleration_candidates=[{"crm_id": o.crm_id, "name": o.name, "amount": str(o.amount),
                                                                        "currency": o.currency, "stage": o.normalized_stage} for o in accel])


# ---------------------------------------------------------------- Context enrichment

class ContextOutput(BaseModel):
    graph: dict
    envelope_stats: dict


@agent("context_enrichment", "1.0", "Refreshes the knowledge graph and checks the context envelope available to downstream agents.",
       ContextOutput, tools=["graph.sync", "context.envelope"])
def context_enrichment(ctx: AgentContext) -> ContextOutput:
    g = graph.sync_account_graph(ctx.db, ctx.account_id)
    ctx.db.commit()
    env = build_envelope(ctx.db, ctx.grant, business_unit_id=ctx.params.business_unit_id, query=ctx.params.query, max_passages=5)
    stats = {k: len(v) for k, v in env.items() if isinstance(v, list)}
    return ContextOutput(graph=g, envelope_stats=stats)


# ---------------------------------------------------------------- 5. Whitespace Discovery

class WhitespaceOutput(BaseModel):
    result: dict


@agent("whitespace_discovery", "1.0", "Runs the Whitespace Inference Engine strategies (presence, capability, strategic, competitive, "
       "expansion, pipeline, conversion, AI transformation, unknown coverage) with deduplication.", WhitespaceOutput,
       tools=["whitespace.discover"])
def whitespace_discovery(ctx: AgentContext) -> WhitespaceOutput:
    res = whitespace.discover(ctx.db, ctx.account_id, business_unit_id=ctx.params.business_unit_id, practice_id=ctx.params.practice_id,
                              run_id=ctx.run_id)
    ctx.trace("discovered", **{k: v for k, v in res.items() if not k.endswith("_ids")})
    return WhitespaceOutput(result={k: v for k, v in res.items() if k not in ("candidate_ids",)})


# ---------------------------------------------------------------- 6. Opportunity Matching

class MatchingOutput(BaseModel):
    matched: list[dict]
    without_match: list[str]


def _target_hypotheses(ctx: AgentContext, states=("hypothesis_generated", "evidence_reviewed", "account_leader_review")):
    q = select(OpportunityHypothesis).where(OpportunityHypothesis.account_id == ctx.account_id, OpportunityHypothesis.duplicate_of.is_(None),
                                            OpportunityHypothesis.lifecycle_state.in_(states))
    if ctx.params.hypothesis_id:
        q = select(OpportunityHypothesis).where(OpportunityHypothesis.account_id == ctx.account_id, OpportunityHypothesis.id == ctx.params.hypothesis_id)
    if ctx.params.business_unit_id:
        q = q.where(OpportunityHypothesis.business_unit_id == ctx.params.business_unit_id)
    if ctx.params.practice_id:
        q = q.where(OpportunityHypothesis.practice_id == ctx.params.practice_id)
    return list(ctx.db.scalars(q))


@agent("opportunity_matching", "1.0", "Matches each hypothesis' business problem to the approved capability catalog with explanations, "
       "outcomes, prerequisites and gaps. Never invents capabilities.", MatchingOutput, tools=["catalog.match"])
def opportunity_matching(ctx: AgentContext) -> MatchingOutput:
    m = Matcher(ctx.db, ctx.account_id)
    matched, none = [], []
    for h in _target_hypotheses(ctx):
        ms = m.match(h.business_problem, top_k=3)
        if not ms:
            none.append(h.code)
            continue
        matched.append({"hypothesis": h.code, "matches": [x.as_dict() for x in ms]})
    return MatchingOutput(matched=matched, without_match=none)


# ---------------------------------------------------------------- 7. Prioritization

class PrioritizationOutput(BaseModel):
    scored: int
    complete: int
    provisional: int
    incomplete: int
    top: list[dict]


@agent("prioritization", "1.0", "Applies the approved, versioned scoring policy: factor-level explanations, separate evidence "
       "confidence, scoring coverage and provisional/incomplete status.", PrioritizationOutput, tools=["scoring.score"])
def prioritization(ctx: AgentContext) -> PrioritizationOutput:
    if ctx.params.hypothesis_id:
        h = ctx.db.get(OpportunityHypothesis, ctx.params.hypothesis_id)
        s = scoring.score_hypothesis(ctx.db, h)
        ctx.db.commit()
        counts = {"scored": 1, "complete": 0, "provisional": 0, "incomplete": 0, s.status: 1}
    else:
        counts = scoring.score_account(ctx.db, ctx.account_id)
    rows = ctx.db.execute(select(OpportunityHypothesis.code, OpportunityHypothesis.title, OpportunityScore.effective_priority, OpportunityScore.status)
                          .join(OpportunityScore, OpportunityScore.hypothesis_id == OpportunityHypothesis.id)
                          .where(OpportunityHypothesis.account_id == ctx.account_id, OpportunityScore.is_current.is_(True),
                                 OpportunityScore.effective_priority.is_not(None))
                          .order_by(OpportunityScore.effective_priority.desc()).limit(ctx.params.top_n)).all()
    return PrioritizationOutput(**counts, top=[{"code": r[0], "title": r[1], "effective_priority": r[2], "status": r[3]} for r in rows])


# ---------------------------------------------------------------- 9. Validation (used twice in the default DAG)

class ValidationOutput(BaseModel):
    checked: int
    passed: int
    warnings: int
    blocked: int
    findings_by_code: dict[str, int]


@agent("validation", "1.0", "Detects missing evidence, unsupported claims/valuations, fabricated financials, invalid BU mappings, "
       "unsupported capabilities, duplicates, unverified stakeholders, stage inconsistencies and contradictions. Critical findings block publishing.",
       ValidationOutput, tools=["validation.rules"])
def validation(ctx: AgentContext) -> ValidationOutput:
    c = Counter()
    codes = Counter()
    hs = _target_hypotheses(ctx, states=("hypothesis_generated", "evidence_reviewed", "account_leader_review", "pursuit_approved",
                                         "customer_validated", "crm_opportunity_created_or_linked", "qualification_confirmed"))
    for h in hs:
        r = apply_validation(ctx.db, h)
        c[r["status"]] += 1
        for f in r["findings"]:
            codes[f["code"]] += 1
    ctx.db.commit()
    return ValidationOutput(checked=len(hs), passed=c["passed"], warnings=c["warnings"], blocked=c["blocked"], findings_by_code=dict(codes))


# ---------------------------------------------------------------- 8. Action Planning

class PlanningOutput(BaseModel):
    plans_created: list[dict]
    skipped: list[dict]


@agent("action_planning", "1.0", "Generates proposed 30-45-60-day pursuit plans for top-priority, non-blocked hypotheses. Names people "
       "only when they are verified executives; owners and milestones remain proposed until accepted.", PlanningOutput,
       tools=["planning.generate"])
def action_planning(ctx: AgentContext) -> PlanningOutput:
    db = ctx.db
    hs = _target_hypotheses(ctx, states=tuple(planning.PLANNABLE))
    prio = {s.hypothesis_id: (s.effective_priority or -1) for s in db.scalars(select(OpportunityScore).where(
        OpportunityScore.hypothesis_id.in_([h.id for h in hs] or [""]), OpportunityScore.is_current.is_(True)))}
    hs.sort(key=lambda h: -prio.get(h.id, -1))
    created, skipped = [], []
    for h in hs[: ctx.params.top_n]:
        if h.validation_status == "blocked":
            skipped.append({"hypothesis": h.code, "reason": "validation blocked"})
            continue
        if db.scalar(select(PursuitPlan.id).where(PursuitPlan.hypothesis_id == h.id).limit(1)):
            skipped.append({"hypothesis": h.code, "reason": "plan already exists"})
            continue
        p = planning.generate_plan(db, h, None)
        created.append({"hypothesis": h.code, "plan_id": p.id})
    db.commit()
    return PlanningOutput(plans_created=created, skipped=skipped)


# ---------------------------------------------------------------- 10. Market Signal Intelligence (rule-based)

class SignalOutput(BaseModel):
    classified: int
    material: list[dict]
    method: str = "rule-based v1 (recency, signal type, BU mention); no LLM"


HIGH_IMPACT_TYPES = {"acquisition", "investment", "regulatory", "transformation", "leadership_change"}


@agent("market_signal", "1.0", "Classifies impact, urgency, affected BUs and actionability of customer signals using transparent rules.",
       SignalOutput, tools=["signals.classify"])
def market_signal(ctx: AgentContext) -> SignalOutput:
    db, today = ctx.db, date.today()
    bus = list(db.scalars(select(BusinessUnit).where(BusinessUnit.account_id == ctx.account_id, BusinessUnit.review_status != "rejected")))
    n, material = 0, []
    for s in db.scalars(select(BusinessSignal).where(BusinessSignal.account_id == ctx.account_id)):
        changed = False
        if not s.impact:
            s.impact = "high" if s.signal_type in HIGH_IMPACT_TYPES else "medium"
            changed = True
        if not s.urgency and s.signal_date:
            age = (today - s.signal_date).days
            s.urgency = "high" if age <= 90 else "medium" if age <= 365 else "low"
            changed = True
        if not s.actionability:
            s.actionability = "high" if s.business_unit_id and s.impact == "high" else "medium" if s.business_unit_id else "low"
            changed = True
        n += changed
        affected = [b.name for b in _bu_mentions(f"{s.title} {s.summary}", bus)]
        if s.impact == "high" and (s.urgency in ("high", "medium")):
            material.append({"signal_id": s.id, "title": s.title, "type": s.signal_type, "date": s.signal_date.isoformat() if s.signal_date else None,
                             "affected_bus": affected, "classification": s.classification})
    db.commit()
    return SignalOutput(classified=n, material=material)


# ---------------------------------------------------------------- 11. Learning & Feedback

class LearningOutput(BaseModel):
    feedback_analyzed: int
    proposals_created: list[dict]
    note: str = "Proposals require authorized review; production rules are never modified automatically."


@agent("learning_feedback", "1.0", "Analyzes corrections, rejections and conversions to propose mapping aliases and scoring/strategy "
       "adjustments for authorized review.", LearningOutput, tools=["feedback.read", "proposals.create"])
def learning_feedback(ctx: AgentContext) -> LearningOutput:
    db, aid = ctx.db, ctx.account_id
    fb = list(db.scalars(select(UserFeedback).where(UserFeedback.account_id == aid, UserFeedback.status == "open")))
    created = []

    def propose(ptype, payload, rationale, ids):
        key = hashlib.sha256(f"{ptype}|{sorted(payload.items())}".encode()).hexdigest()[:16]
        exists = [p for p in db.scalars(select(LearningProposal).where(LearningProposal.account_id == aid, LearningProposal.proposal_type == ptype))
                  if (p.payload or {}).get("_key") == key]
        if exists:
            return
        db.add(LearningProposal(account_id=aid, proposal_type=ptype, payload={**payload, "_key": key}, rationale=rationale, feedback_ids=ids,
                                status="proposed"))
        created.append({"type": ptype, "payload": payload})
    for f in fb:
        corr = f.correction or {}
        if f.category == "incorrect_mapping" and corr.get("alias") and corr.get("business_unit_id"):
            propose("bu_alias", {"alias": corr["alias"], "business_unit_id": corr["business_unit_id"]}, f"User correction: {f.comment or ''}", [f.id])
    rej = defaultdict(list)
    for f in fb:
        if f.category in ("irrelevant_recommendation", "rejection") and f.entity_type == "opportunity_hypothesis":
            h = db.get(OpportunityHypothesis, f.entity_id)
            if h:
                rej[h.whitespace_class].append(f.id)
    for cls, ids in rej.items():
        if len(ids) >= 3:
            propose("strategy_review", {"whitespace_class": cls, "rejections": len(ids)},
                    f"{len(ids)} rejections of '{cls}' hypotheses; review strategy thresholds", ids)
    prio = [f.id for f in fb if f.category == "incorrect_prioritization"]
    if len(prio) >= 3:
        propose("scoring_review", {"count": len(prio)}, "Repeated prioritization corrections; review scoring weights via scenario analysis", prio)
    db.commit()
    return LearningOutput(feedback_analyzed=len(fb), proposals_created=created)
