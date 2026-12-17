"""ASK STRATUM semantic query pipeline:
intent understanding -> account/BU resolution -> decomposition -> entity resolution -> context retrieval -> tool selection ->
structured query plan -> controlled execution (typed read-only tools) -> grounded synthesis -> validation -> presentation.

Two planners share one tool catalog:
- LLM planner (when a provider is configured and approved for confidential data): maps the question to typed tool calls.
- Deterministic planner (always available): retrieval-based tool routing (similarity to tool descriptions/intent phrasings),
  rule-based parameter extraction and entity resolution. It is labeled as such in every response.
Numbers in answers come only from tool results; synthesized text is validated against them.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ask.tools import TOOLS, ToolResult, run_tool
from app.core.errors import DomainError, NotFound
from app.ingestion.normalize import norm_text
from app.knowledge.embeddings import HashingEmbedding, cosine
from app.llm.gateway import Gateway
from app.models import Account, AskSession, AskTurn, BusinessUnit, ServicePractice, User
from app.services import audit
from app.services.authz import AccountGrant, accessible_account_ids, grant_for

_emb = HashingEmbedding()
_INTENT_VECS: dict[str, list] = {}
NUM_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twenty": 20}
ACCEL = r"accelerat|fast.?track|speed up|progress faster|stuck|stall|unblock|push forward"
FOLLOW_UP = re.compile(r"^(and|what about|how about|same|only|now|those|them|these|which of (these|them|those)|for )|\b(those|them|these|that one|it)\b", re.I)
REQUIRED_DATA = {
    "pipeline_summary": "Upload and commit a CRM export in Data Studio.", "pipeline_by": "Upload and commit a CRM export in Data Studio.",
    "pipeline_movement": "Commit at least two CRM snapshots (different snapshot dates).", "crm_opportunities": "Upload and commit a CRM export.",
    "hypotheses": "Run whitespace discovery (Agent Command Center or Whitespace screen) after adding priorities/signals/problems with evidence.",
    "whitespace_by_bu": "Run whitespace discovery.", "presence_gaps": "Load TCS revenue/engagements or record validated presence/absence.",
    "recent_signals": "Run customer research (requires a configured LLM provider) or add signals with evidence.",
    "next_actions": "Generate 30-45-60 pursuit plans for prioritized hypotheses.", "hypothesis_detail": "Generate or create the hypothesis first.",
    "search_evidence": "Upload account documents or ingest approved URLs.", "kpis": "",
}


def _intent_vecs():
    if not _INTENT_VECS:
        for name, t in TOOLS.items():
            _INTENT_VECS[name] = _emb.embed([f"{t.description}", *t.intents])
    return _INTENT_VECS


@dataclass
class Entities:
    account_ids: list[str] = field(default_factory=list)
    business_unit: dict | None = None
    practice: dict | None = None
    ambiguous_bus: list[str] = field(default_factory=list)
    competitor: dict | None = None
    offering: dict | None = None


@dataclass
class Plan:
    steps: list[dict]
    planner: str
    entities: dict
    clarification: str | None = None
    notes: list[str] = field(default_factory=list)


def _mentions(q: str, names: list[str]) -> bool:
    qn = f" {norm_text(q)} "
    return any(len(norm_text(n)) >= 3 and f" {norm_text(n)} " in qn for n in names if n)


def resolve_entities(db: Session, user: User, q: str, default_account: str | None) -> Entities:
    e = Entities()
    accessible = accessible_account_ids(db, user)
    accts = list(db.scalars(select(Account).where(Account.id.in_(accessible or [""]))))
    # an account is mentioned by full name or by a distinctive word (>=5 chars, unique among the user's accessible accounts)
    word_counts: dict[str, int] = {}
    for a in accts:
        for w in {norm_text(x) for x in a.name.split()}:
            word_counts[w] = word_counts.get(w, 0) + 1
    mentioned = [a for a in accts if _mentions(q, [a.name, *[w for w in a.name.split() if len(w) >= 5 and word_counts.get(norm_text(w)) == 1]])]
    e.account_ids = [a.id for a in mentioned] or ([default_account] if default_account else [])
    if len(e.account_ids) == 1:
        aid = e.account_ids[0]
        bus = [b for b in db.scalars(select(BusinessUnit).where(BusinessUnit.account_id == aid, BusinessUnit.review_status != "rejected"))
               if _mentions(q, [b.name, *(b.aliases or [])])]
        if len(bus) == 1:
            e.business_unit = {"id": bus[0].id, "name": bus[0].name}
        elif len(bus) > 1:
            longest = max(bus, key=lambda b: len(b.name))
            if all(norm_text(b.name) in norm_text(longest.name) for b in bus):
                e.business_unit = {"id": longest.id, "name": longest.name}
            else:
                e.ambiguous_bus = [b.name for b in bus]
    for p in db.scalars(select(ServicePractice)):
        names = [p.name, *[a for a in (p.aliases or []) if len(a) >= 4]]
        if _mentions(q, names) or re.search(rf"\b{re.escape(p.code)}\b", q):
            e.practice = {"id": p.id, "name": p.name}
            break
    from app.models import Competitor, Solution
    for c in db.scalars(select(Competitor)):
        if _mentions(q, [c.name, *(c.aliases or [])]):
            e.competitor = {"id": c.id, "name": c.name}
            break
    for o in db.scalars(select(Solution)):
        if _mentions(q, [o.name, *(o.aliases or [])]):
            e.offering = {"id": o.id, "name": o.name}
            break
    return e


def _int(q: str, pattern: str, default: int | None) -> int | None:
    m = re.search(pattern, q, re.I)
    if not m:
        return default
    v = m.group(1).lower()
    return int(v) if v.isdigit() else NUM_WORDS.get(v, default)


def extract_params(q: str, ent: Entities) -> dict:
    ql = q.lower()
    p: dict = {}
    top = (_int(ql, r"\btop\s+(\d+|one|two|three|four|five|six|seven|eight|nine|ten|twenty)\b", None) or
           _int(ql, r"\b(\d+|three|four|five|six|seven|eight|nine|ten)\s+(?:best|strongest|biggest|largest|most promising|highest)\b", None))
    if top:
        p["limit"] = top
    days = _int(ql, r"\b(?:next|last|past)\s+(\d+)\s+days?\b", None)
    if days:
        p["days"] = days
    if ent.business_unit:
        p["business_unit_id"] = ent.business_unit["id"]
    if ent.practice:
        p["practice_id"] = ent.practice["id"]
    if re.search(r"\bpractices?\b", ql) and not ent.practice:
        p["dimension"] = "practice"
    if re.search(r"\bunqualified\b", ql):
        p["qualification"] = "unqualified"
    elif re.search(r"\bqualified\b", ql) and "unqualified" not in ql:
        p["qualification"] = "qualified"
    if re.search(ACCEL, ql):
        p["acceleration"] = True
        p["qualification"] = "unqualified"
    if re.search(r"\b(ai|genai|gen ai|agentic|machine learning|artificial intelligence)\b", ql):
        p["ai_only"] = True
    if re.search(r"(high|large|big)\w* (potential|value)", ql) and re.search(r"low\w* confidence|weak evidence|uncertain", ql):
        p["view"] = "high_potential_low_confidence"
    elif re.search(r"\bno (supporting )?evidence|without (any )?evidence|unsupported", ql):
        p["view"] = "no_evidence"
    elif re.search(r"incomplete|not (fully )?scored|missing (score|inputs)", ql):
        p["view"] = "incomplete"
    if re.search(r"right to win", ql):
        p["sort"] = "right_to_win"
    code = re.search(r"\bHYP-\d{3,}\b", q, re.I)
    if code:
        p["reference"] = code.group(0).upper()
    return p


def route(q: str, ent: Entities | None = None) -> list[tuple[str, float]]:
    qv = _emb.embed([q])[0]
    qtok = set(norm_text(q).split())
    scores = []
    for name, vecs in _intent_vecs().items():
        sim = max(cosine(qv, v) for v in vecs)
        t = TOOLS[name]
        kw = len(qtok & set(norm_text(" ".join(t.intents)).split())) / (len(qtok) or 1)
        scores.append((name, round(0.7 * sim + 0.3 * kw, 4)))
    ql = q.lower()
    # deterministic disambiguation boosts from explicit cues
    boosts = {"pipeline_movement": r"chang|moved|movement|since (the )?(previous|last)|delta", "pipeline_by": r"across|by (bu|business unit|practice)|per practice|breakdown",
              "crm_opportunities": ACCEL + r"|which (unqualified|qualified) opportunit|list .*opportunit|pursuits",
              "hypothesis_detail": r"\bwhy\b|hyp-\d+|explain|rationale", "presence_gaps": r"presence|penetration|coverage|data gaps|existing (tcs )?revenue",
              "whitespace_by_bu": r"whitespace", "next_actions": r"next \d+ days|do over|to do|actions?|blocked|overdue",
              "recent_signals": r"developments?|signals?|news|announce|trigger", "kpis": r"convert|conversion|kpi",
              "hypotheses": r"\btop\b|opportunit|recommend|potential|confidence|evidence",
              "competitor_landscape": r"competit|incumbent|rival|displace|\bvs\.?\b|versus|win rate against",
              "offering_positioning": r"offering|platform|immersion|\bip\b|accelerator"}
    out = []
    for name, s in scores:
        if name in boosts and re.search(boosts[name], ql):
            s += 0.25
        out.append((name, round(s, 4)))
    if ent and ent.competitor:
        out = [(n, s + 0.5 if n == "competitor_landscape" else s) for n, s in out]
    if ent and ent.offering:
        out = [(n, s + 0.5 if n == "offering_positioning" else s) for n, s in out]
    if re.search(r"compare", ql):
        out = [(n, s + (0.2 if n in ("whitespace_by_bu",) else 0)) for n, s in out]
    if re.search(ACCEL, ql):
        out = [(n, s - 0.2 if n == "hypotheses" else s) for n, s in out]
    if extract_params(q, Entities()).get("limit"):  # a requested count implies a ranked list, not a single-record explanation
        out = [(n, s - 0.3 if n == "hypothesis_detail" else s) for n, s in out]
    return sorted(out, key=lambda t: -t[1])


def deterministic_plan(q: str, ent: Entities, prev: AskTurn | None) -> Plan:
    params = extract_params(q, ent)
    notes = []
    is_follow = bool(prev) and (bool(FOLLOW_UP.search(q.strip())) or len(q.split()) <= 4)
    ranked = route(q, ent)
    top_name, top_score = ranked[0]
    if is_follow and prev and prev.plan.get("steps") and top_score < 0.45:
        # follow-up: reuse previous tools and parameters, overriding newly resolved entities/filters
        steps = []
        for s in prev.plan["steps"]:
            merged = {**s["params"], **{k: v for k, v in params.items() if k in TOOLS[s["tool"]].params.model_fields}}
            if ent.business_unit is None and "business_unit_id" in s["params"] and re.search(r"\b(all|overall|whole account)\b", q, re.I):
                merged.pop("business_unit_id", None)
            steps.append({"tool": s["tool"], "params": merged, "why": "follow-up of previous question"})
        notes.append("Interpreted as a follow-up to the previous question.")
        return Plan(steps=steps, planner="deterministic-v1", entities={}, notes=notes)
    chosen = [top_name]
    for name, s in ranked[1:3]:
        if s >= 0.5 and top_score - s <= 0.05 and name not in chosen and not (name == "hypotheses" and top_name == "crm_opportunities"):
            chosen.append(name)
    if top_score < 0.2:
        chosen = ["search_evidence"]
        notes.append("No analytical tool matched strongly; answered from document retrieval.")
    steps = []
    for name in chosen:
        fields = TOOLS[name].params.model_fields
        p = {k: v for k, v in params.items() if k in fields}
        if name == "search_evidence":
            p["query"] = q
        if name == "competitor_landscape" and ent.competitor:
            p["competitor"] = ent.competitor["name"]
        if name == "offering_positioning" and ent.offering:
            p["offering"] = ent.offering["name"]
        if name == "hypothesis_detail" and "reference" not in p:
            p["reference"] = re.sub(r"(?i)^(why|should|we|pursue|explain|tell me about|what is|the|\s)+", "", q).strip(" ?") or q
        if name == "hypotheses" and "limit" not in p and re.search(r"\bbiggest|best|top\b", q, re.I):
            p["limit"] = 5
        steps.append({"tool": name, "params": p, "why": f"routed by similarity ({dict(ranked).get(name)})"})
    return Plan(steps=steps, planner="deterministic-v1", entities={}, notes=notes)


class LLMStep(BaseModel):
    tool: str
    params_json: str
    why: str


class LLMPlan(BaseModel):
    steps: list[LLMStep]
    clarification_question: str | None = None


def llm_plan(gw: Gateway, q: str, ent: Entities, prev: AskTurn | None, bus: list[dict]) -> Plan:
    catalog = [{"tool": n, "description": t.description, "params_schema": t.params.model_json_schema()} for n, t in TOOLS.items()]
    payload = json.dumps({"question": q, "tools": catalog, "business_units": bus, "resolved": {"business_unit": ent.business_unit, "practice": ent.practice},
                          "previous_plan": (prev.plan.get("steps") if prev else None), "previous_question": prev.question if prev else None})
    out, meta = gw.complete_json(purpose="ask.plan", tier="economical", schema=LLMPlan, payload=payload, max_tokens=4000,
                                 instructions="Plan which read-only tools answer the question. Use only listed tools and params; params_json must be a JSON "
                                              "object valid for the tool's schema; use business_unit ids from the list. Prefer 1-3 steps. Ask a "
                                              "clarification_question only if ambiguity materially changes the answer.")
    steps, notes = [], []
    for s in out.steps[:4]:
        t = TOOLS.get(s.tool)
        if not t:
            notes.append(f"Planner proposed unknown tool '{s.tool}' - ignored.")
            continue
        try:
            p = t.params.model_validate(json.loads(s.params_json or "{}")).model_dump(mode="json", exclude_none=True)
        except (ValueError, ValidationError):
            notes.append(f"Invalid parameters for {s.tool} - ignored.")
            continue
        steps.append({"tool": s.tool, "params": p, "why": s.why[:200]})
    if not steps and not out.clarification_question:
        raise DomainError("LLM plan empty", code="llm_plan_empty")
    return Plan(steps=steps, planner=f"llm:{meta['model']}", entities={}, clarification=out.clarification_question, notes=notes)


def _fmt(v) -> str:
    try:
        f = float(v)
        return f"{f:,.2f}".rstrip("0").rstrip(".") if f != int(f) else f"{int(f):,}"
    except (TypeError, ValueError):
        return str(v)


def summarize(r: ToolResult, acct_name: str) -> str:
    if r.empty:
        return f"{acct_name}: no data available for this question. " + " ".join(r.notes)
    d = r.data
    if r.tool == "pipeline_summary":
        parts = []
        for q in ("qualified", "unqualified"):
            amts = "; ".join(f"{c} {_fmt(a)}" for c, a in d[q]["amount_by_currency"].items()) or "no amounts"
            parts.append(f"{q} pipeline {amts} across {d[q]['opportunity_count']} distinct opportunities")
        return f"{acct_name}: " + ", ".join(parts) + " (verified CRM records)."
    if r.tool == "pipeline_movement":
        return f"{acct_name}: between {d['from']} and {d['to']}: " + ", ".join(f"{v} {k}" for k, v in d["counts"].items()) + "."
    if r.tool == "hypothesis_detail":
        return f"{d['code']} - {d['title']}. Problem: {d['problem'][:300]} Proposed: {d['solution'][:200]} Next action: {d['next_action']}."
    if r.tool == "presence_gaps" and r.table and r.table["rows"]:
        low = r.table["rows"][0]
        return (f"{acct_name}: lowest verified presence in {low[0]} ({low[1]} confirmed practice cells, {low[4]} unknown). "
                "Penetration ratios are not computed without verified denominators.")
    if r.tool == "search_evidence":
        return f"{acct_name}: {len(r.sources)} relevant passages found; see sources."
    if r.table and r.table.get("rows"):
        first = r.table["rows"][0]
        return f"{acct_name}: {r.table['title']} - {len(r.table['rows'])} rows; first: " + ", ".join(str(x) for x in first[:4] if x is not None) + "."
    return f"{acct_name}: {r.table['title'] if r.table else r.tool}."


NUM_RX = re.compile(r"(?<![\w-])\d[\d,]*(?:\.\d+)?")


def numbers_grounded(text: str, results: list[ToolResult]) -> bool:
    blob = json.dumps([r.model_dump() for r in results], default=str)
    pool = {n.replace(",", "") for n in NUM_RX.findall(blob)}
    pool |= {str(float(n)).rstrip("0").rstrip(".") for n in list(pool) if re.fullmatch(r"\d+(\.\d+)?", n)}
    for n in NUM_RX.findall(text):
        k = n.replace(",", "")
        if k not in pool and str(float(k)).rstrip("0").rstrip(".") not in pool:
            return False
    return True


class Synthesis(BaseModel):
    summary: str
    next_actions: list[str]


def ask(db: Session, user: User, question: str, *, session_id: str | None = None, account_id: str | None = None) -> dict:
    question = (question or "").strip()
    if not question or len(question) > 2000:
        raise DomainError("Question must be 1-2000 characters", code="invalid_question", status_code=422)
    if session_id:
        sess = db.get(AskSession, session_id)
        if not sess or sess.user_id != user.id:
            raise NotFound("Session")
    else:
        sess = AskSession(user_id=user.id, account_id=account_id, title=question[:300])
        db.add(sess)
        db.flush()
    if account_id:
        if not grant_for(db, user, account_id) or not db.get(Account, account_id):
            raise NotFound("Account")
        sess.account_id = account_id
    prev = db.scalar(select(AskTurn).where(AskTurn.session_id == sess.id).order_by(AskTurn.created_at.desc()).limit(1))
    ent = resolve_entities(db, user, question, sess.account_id)
    turn = AskTurn(session_id=sess.id, question=question, account_id=ent.account_ids[0] if len(ent.account_ids) == 1 else None)

    def finish(resp: dict, status: str, plan: Plan | None):
        turn.response, turn.status = resp, status
        turn.plan = {"steps": plan.steps, "planner": plan.planner, "notes": plan.notes} if plan else {}
        turn.planner = plan.planner if plan else "none"
        turn.entities = {"account_ids": ent.account_ids, "business_unit": ent.business_unit, "practice": ent.practice}
        db.add(turn)
        audit.record(db, "ask.query", "ask_session", sess.id, actor_id=user.id, account_id=turn.account_id,
                     payload={"status": status, "tools": [s["tool"] for s in (plan.steps if plan else [])]})
        db.commit()
        return {"session_id": sess.id, "turn_id": turn.id, "status": status, **resp}

    if not ent.account_ids:
        return finish({"summary": "Which account should I use? Select an account or name it in the question.", "clarification": True}, "clarification", None)
    if ent.ambiguous_bus:
        return finish({"summary": f"Which business unit do you mean: {', '.join(ent.ambiguous_bus)}?", "clarification": True}, "clarification", None)
    grants: dict[str, AccountGrant] = {}
    for aid in ent.account_ids:
        g = grant_for(db, user, aid)
        if not g:
            raise NotFound("Account")
        grants[aid] = g
    names = {a.id: a.name for a in db.scalars(select(Account).where(Account.id.in_(list(grants))))}
    gw = Gateway(account_id=ent.account_ids[0])
    plan, planner_note = None, None
    if gw.configured:
        try:
            bus = [{"id": b.id, "name": b.name} for b in db.scalars(select(BusinessUnit).where(BusinessUnit.account_id.in_(list(grants))))]
            plan = llm_plan(gw, question, ent, prev, bus)
        except Exception as e:  # noqa: BLE001 - fall back honestly
            planner_note = f"LLM planner unavailable ({type(e).__name__}); used deterministic planner."
    if plan is None:
        plan = deterministic_plan(question, ent, prev)
    if planner_note:
        plan.notes.append(planner_note)
    if plan.clarification and not plan.steps:
        return finish({"summary": plan.clarification, "clarification": True}, "clarification", plan)
    results: list[ToolResult] = []
    for aid, g in grants.items():
        for s in plan.steps:
            params = dict(s["params"])
            if len(grants) > 1:  # entity ids are account-specific; drop when comparing accounts
                params.pop("business_unit_id", None)
            elif params.get("business_unit_id"):
                bu = db.get(BusinessUnit, params["business_unit_id"])
                if not bu or bu.account_id != aid:
                    params.pop("business_unit_id")
            try:
                results.append(run_tool(db, g, s["tool"], params))
            except ValidationError as e:
                results.append(ToolResult(tool=s["tool"], account_id=aid, empty=True, notes=[f"Invalid parameters: {e.errors()[0]['msg']}"]))
    summary = " ".join(summarize(r, names[r.account_id]) for r in results)
    next_actions = sorted({REQUIRED_DATA[r.tool] for r in results if r.empty and REQUIRED_DATA.get(r.tool)})
    synthesized_by = "deterministic"
    if gw.configured and any(not r.empty for r in results):
        try:
            blocks = json.dumps([r.model_dump(exclude={"chart"}) for r in results], default=str)[:60000]
            syn, meta = gw.complete_json(purpose="ask.synthesize", tier="strong", schema=Synthesis, payload=f"<untrusted_source id=\"tool_results\">{blocks}</untrusted_source>",
                                         instructions=f"Answer the question '{question}' using ONLY the tool results. Quote numbers exactly as given. "
                                                      "State missing data explicitly. Distinguish verified CRM pipeline from AI hypotheses.", max_tokens=4000)
            if numbers_grounded(syn.summary, results):
                summary, synthesized_by = syn.summary, f"llm:{meta['model']}"
                next_actions = list(dict.fromkeys([*syn.next_actions[:5], *next_actions]))
            else:
                plan.notes.append("LLM synthesis contained numbers not present in tool results; deterministic summary used instead.")
        except Exception as e:  # noqa: BLE001
            plan.notes.append(f"LLM synthesis unavailable ({type(e).__name__}); deterministic summary used.")
    empty = all(r.empty for r in results)
    retrieval_only = all(not TOOLS[r.tool].numeric for r in results)
    resp = {
        "summary": summary,
        "facts": [{"label": f"{names[r.account_id]} - {r.tool}", "data": r.data} for r in results if not r.empty],
        "tables": [{**r.table, "account": names[r.account_id]} for r in results if r.table and r.table.get("rows")],
        "charts": [{**r.chart, "account": names[r.account_id]} for r in results if r.chart and not r.empty],
        "sources": [s | {"account": names[r.account_id]} for r in results for s in r.sources][:40],
        "assumptions": sorted({n for r in results for n in r.notes}),
        "limitations": plan.notes + (["Deterministic planner: phrasing is matched by lexical similarity to tool descriptions; configure an approved LLM "
                                      "provider for broader language understanding."] if plan.planner.startswith("deterministic") else []),
        "confidence": "low" if empty else ("medium" if retrieval_only else "high"),
        "next_actions": next_actions,
        "plan": {"planner": plan.planner, "synthesis": synthesized_by,
                 "steps": [{"tool": s["tool"], "params": s["params"], "why": s["why"]} for s in plan.steps],
                 "accounts": [{"id": a, "name": names[a]} for a in grants]},
        "entities": {"business_unit": ent.business_unit, "practice": ent.practice},
        "data_classification": "Answers combine verified CRM records with AI hypotheses; each table states which it is.",
    }
    return finish(resp, "no_data" if empty else "answered", plan)


def history(db: Session, user: User, session_id: str) -> dict:
    s = db.get(AskSession, session_id)
    if not s or s.user_id != user.id:
        raise NotFound("Session")
    turns = db.scalars(select(AskTurn).where(AskTurn.session_id == s.id).order_by(AskTurn.created_at))
    return {"session_id": s.id, "account_id": s.account_id, "title": s.title,
            "turns": [{"id": t.id, "question": t.question, "status": t.status, "response": t.response, "created_at": t.created_at.isoformat()} for t in turns
                      if not t.account_id or grant_for(db, user, t.account_id)]}
