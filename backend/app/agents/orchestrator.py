"""Master Intelligence Orchestrator: persistent, stateful DAG execution of agents.

- Workflows are DAGs of steps; independent steps in a level run in parallel (thread pool, one DB session per step).
- Every step persists status, attempts, input, structured output, observable trace, validation, tokens, cost and duration.
- Retries are bounded and only for retryable errors; engines are idempotent (dedupe keys), so retries are safe.
- Skips (no LLM provider, no sources) are recorded honestly; nothing is fabricated.
- Optional steps may fail without blocking dependents; required-dependency failure blocks dependents.
- Cancellation is cooperative (checked between levels and inside agents); resume re-executes only unfinished steps.
- The run ends at a human-review checkpoint: AI output is never published or progressed without people.
"""
from __future__ import annotations

import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutTimeout
from dataclasses import dataclass

from pydantic import ValidationError
from sqlalchemy import select

from app.agents import agents as _agents  # noqa: F401 - registers agents
from app.agents.base import REGISTRY, AgentContext, AgentInput, AgentSkipped
from app.core.config import get_settings
from app.core.db import SessionLocal, utcnow
from app.core.errors import DomainError, NotFound
from app.llm.base import BudgetExceeded, PolicyViolation, ProviderCallFailed, ProviderNotConfigured
from app.llm.gateway import Gateway, RunBudget
from app.models import AgentExecutionStep, AgentRun, OpportunityHypothesis
from app.services import audit
from app.services.authz import AccountGrant
from app.services.worker import enqueue, handler

WORKFLOW_VERSION = "1.0"
TERMINAL_STEP = {"succeeded", "skipped", "failed", "blocked", "cancelled"}


@dataclass(frozen=True)
class Step:
    key: str
    agent: str
    deps: tuple[str, ...] = ()
    optional: bool = False


def _analysis_tail(after: str) -> list[Step]:
    return [Step("whitespace_discovery", "whitespace_discovery", (after,)),
            Step("opportunity_matching", "opportunity_matching", ("whitespace_discovery",)),
            Step("prioritization", "prioritization", ("opportunity_matching",)),
            Step("validation", "validation", ("prioritization",))]


WORKFLOWS: dict[str, dict] = {
    "full_refresh": {"description": "Research + presence + pipeline -> mapping -> context -> whitespace -> matching -> prioritization -> "
                                    "validation -> action planning -> final validation -> human review",
                     "steps": [Step("customer_research", "customer_research", optional=True),
                               Step("account_presence", "account_presence", optional=True),
                               Step("pipeline_intelligence", "pipeline_intelligence", optional=True),
                               Step("market_signal", "market_signal", optional=True),
                               Step("business_mapping", "business_mapping", ("customer_research", "account_presence", "pipeline_intelligence",
                                                                             "market_signal")),
                               Step("context_enrichment", "context_enrichment", ("business_mapping",)),
                               *_analysis_tail("context_enrichment"),
                               Step("action_planning", "action_planning", ("validation",)),
                               Step("final_validation", "validation", ("action_planning",))]},
    "research_customer": {"description": "Customer research and business mapping",
                          "steps": [Step("customer_research", "customer_research"), Step("market_signal", "market_signal", ("customer_research",)),
                                    Step("business_mapping", "business_mapping", ("market_signal",))]},
    "analyze_bu": {"description": "Whitespace, matching, scoring and validation for one business unit (params.business_unit_id)",
                   "requires": ["business_unit_id"],
                   "steps": [Step("context_enrichment", "context_enrichment"), *_analysis_tail("context_enrichment")]},
    "discover_practice": {"description": "Practice-specific opportunity discovery (params.practice_id)", "requires": ["practice_id"],
                          "steps": [Step("account_presence", "account_presence"), *_analysis_tail("account_presence")]},
    "reassess_opportunity": {"description": "Re-match, re-score and re-validate one hypothesis (params.hypothesis_id)", "requires": ["hypothesis_id"],
                             "steps": [Step("opportunity_matching", "opportunity_matching"), Step("prioritization", "prioritization", ("opportunity_matching",)),
                                       Step("validation", "validation", ("prioritization",))]},
    "generate_growth_plan": {"description": "Prioritize, validate and plan 30-45-60 pursuits for top hypotheses",
                             "steps": [Step("prioritization", "prioritization"), Step("validation", "validation", ("prioritization",)),
                                       Step("action_planning", "action_planning", ("validation",)),
                                       Step("final_validation", "validation", ("action_planning",))]},
    "reconcile_crm": {"description": "Pipeline intelligence and presence reconciliation after a CRM import",
                      "steps": [Step("pipeline_intelligence", "pipeline_intelligence"), Step("account_presence", "account_presence")]},
    "learning_review": {"description": "Analyze feedback and propose rule updates for authorized review",
                        "steps": [Step("learning_feedback", "learning_feedback")]},
}


def catalog() -> dict:
    return {"agents": [a.describe() for a in REGISTRY.values()],
            "workflows": [{"name": k, "description": v["description"], "requires": v.get("requires", []),
                           "steps": [{"key": s.key, "agent": s.agent, "depends_on": list(s.deps), "optional": s.optional} for s in v["steps"]]}
                          for k, v in WORKFLOWS.items()]}


def start_run(db, *, account_id: str, workflow: str, params: dict, grant: AccountGrant, user_id: str, budget_usd: float | None = None,
              enqueue_job: bool = True) -> AgentRun:
    wf = WORKFLOWS.get(workflow)
    if not wf:
        raise DomainError(f"Unknown workflow '{workflow}'", code="unknown_workflow", status_code=422)
    try:
        inp = AgentInput.model_validate(params or {})
    except ValidationError as e:
        raise DomainError("Invalid workflow parameters", code="invalid_params", status_code=422, details={"errors": e.errors()[:5]})
    for r in wf.get("requires", []):
        if not getattr(inp, r):
            raise DomainError(f"Workflow '{workflow}' requires '{r}'", code="invalid_params", status_code=422)
    if inp.hypothesis_id:
        h = db.get(OpportunityHypothesis, inp.hypothesis_id)
        if not h or h.account_id != account_id:
            raise NotFound("Hypothesis")
    s = get_settings()
    run = AgentRun(account_id=account_id, workflow=workflow, workflow_version=WORKFLOW_VERSION, status="pending",
                   params={**inp.model_dump(), "_grant": grant.__dict__}, requested_by=user_id,
                   budget_usd=budget_usd if budget_usd is not None else s.llm_run_budget_usd)
    db.add(run)
    db.flush()
    for st in wf["steps"]:
        spec = REGISTRY[st.agent]
        db.add(AgentExecutionStep(run_id=run.id, step_key=st.key, agent=spec.name, agent_version=spec.version, status="pending",
                                  max_attempts=spec.max_attempts, depends_on=list(st.deps), input={"optional": st.optional}))
    audit.record(db, "agent_run.start", "agent_run", run.id, actor_id=user_id, account_id=account_id, payload={"workflow": workflow})
    if enqueue_job:
        enqueue(db, "workflow", {"run_id": run.id}, idempotency_key=f"run:{run.id}:0")
    db.commit()
    return run


def _update_step(step_id: str, **fields):
    with SessionLocal() as db:
        st = db.get(AgentExecutionStep, step_id)
        for k, v in fields.items():
            setattr(st, k, v)
        db.commit()


def _append_trace(step_id: str, event: str, data: dict):
    with SessionLocal() as db:
        st = db.get(AgentExecutionStep, step_id)
        st.trace = [*(st.trace or []), {"t": utcnow().isoformat(), "event": event, **{k: v for k, v in data.items() if _jsonable(v)}}][-200:]
        db.commit()


def _jsonable(v) -> bool:
    return isinstance(v, (str, int, float, bool, type(None), list, dict))


def _cancelled(run_id: str) -> bool:
    with SessionLocal() as db:
        r = db.get(AgentRun, run_id)
        return bool(r and r.cancel_requested)


def _execute_step(run_id: str, account_id: str, step_id: str, agent_name: str, params: dict, grant: AccountGrant, upstream: dict,
                  budget: RunBudget) -> str:
    spec = REGISTRY[agent_name]
    inp = AgentInput.model_validate({k: v for k, v in params.items() if not k.startswith("_")})
    status = "failed"
    for attempt in range(1, spec.max_attempts + 1):
        t0 = time.monotonic()
        before = (budget.spent_usd, budget.tokens_in, budget.tokens_out)
        _update_step(step_id, status="running", attempt=attempt, started_at=utcnow())
        _append_trace(step_id, "start", {"attempt": attempt, "agent_version": spec.version})
        err, retry = None, False
        with SessionLocal() as db:
            gw = Gateway(budget=budget, account_id=account_id, run_id=run_id)
            ctx = AgentContext(db=db, account_id=account_id, run_id=run_id, step_id=step_id, grant=grant, gateway=gw, params=inp,
                               upstream=upstream, trace_fn=lambda e, d: _append_trace(step_id, e, d), cancelled=lambda: _cancelled(run_id))
            try:
                out = spec.fn(ctx)
                out = spec.output_model.model_validate(out.model_dump() if hasattr(out, "model_dump") else out)
                status, payload = "succeeded", out.model_dump(mode="json")
            except AgentSkipped as e:
                db.rollback()
                status, payload, err = "skipped", {"reason": str(e)}, str(e)
            except (PolicyViolation, ProviderNotConfigured, BudgetExceeded) as e:
                db.rollback()
                status, payload, err = "failed", {}, f"{e.code}: {e.message}"
            except ProviderCallFailed as e:
                db.rollback()
                status, payload, err, retry = "failed", {}, f"{e.code}: {e.message}", e.retryable
            except DomainError as e:
                db.rollback()
                status, payload, err = "failed", {}, f"{e.code}: {e.message}"
            except Exception as e:  # noqa: BLE001 - recorded, never swallowed silently
                db.rollback()
                status, payload, err, retry = "failed", {}, f"{type(e).__name__}: {str(e)[:500]}", True
                _append_trace(step_id, "exception", {"traceback": traceback.format_exc(limit=4)[-2000:]})
        dur = int((time.monotonic() - t0) * 1000)
        _update_step(step_id, status=status, output=payload, error=err, finished_at=utcnow(), duration_ms=dur,
                     validation={"output_schema": spec.output_model.__name__, "valid": status == "succeeded"},
                     cost_usd=round(budget.spent_usd - before[0], 6), tokens_in=budget.tokens_in - before[1], tokens_out=budget.tokens_out - before[2])
        _append_trace(step_id, "end", {"status": status, "error": err, "duration_ms": dur})
        if status != "failed" or not retry or attempt == spec.max_attempts or _cancelled(run_id):
            return status
        time.sleep(min(2 ** attempt * 0.1, 2))
    return status


def execute_run(run_id: str) -> AgentRun:
    with SessionLocal() as db:
        run = db.get(AgentRun, run_id)
        if not run:
            raise NotFound("Run")
        if run.status in ("succeeded", "partial", "failed", "cancelled", "awaiting_review"):
            return run
        run.status, run.started_at = "running", run.started_at or utcnow()
        db.commit()
        params, account_id = dict(run.params), run.account_id
        grant = AccountGrant(**params["_grant"])
        budget = RunBudget(limit_usd=run.budget_usd if run.budget_usd is not None else get_settings().llm_run_budget_usd, spent_usd=run.cost_usd or 0.0)
        steps = {s.step_key: s for s in db.scalars(select(AgentExecutionStep).where(AgentExecutionStep.run_id == run_id))}
        state = {k: s.status for k, s in steps.items()}
        outputs = {k: s.output for k, s in steps.items() if s.status == "succeeded"}
        meta = {k: (s.id, s.agent, tuple(s.depends_on or []), bool((s.input or {}).get("optional"))) for k, s in steps.items()}
    optional = {k for k, m in meta.items() if m[3]}
    with ThreadPoolExecutor(max_workers=4) as pool:
        while True:
            if _cancelled(run_id):
                for k, st in state.items():
                    if st == "pending":
                        _update_step(meta[k][0], status="cancelled", error="Run cancelled")
                        state[k] = "cancelled"
                break
            ready, blocked = [], []
            for k, st in state.items():
                if st != "pending":
                    continue
                deps = meta[k][2]
                if any(state[d] in ("failed", "blocked", "cancelled") and d not in optional for d in deps):
                    blocked.append(k)
                elif all(state[d] in TERMINAL_STEP for d in deps):
                    ready.append(k)
            for k in blocked:
                _update_step(meta[k][0], status="blocked", error="A required upstream step did not succeed")
                state[k] = "blocked"
            if not ready:
                if not blocked:
                    break
                continue
            futs = {k: pool.submit(_execute_step, run_id, account_id, meta[k][0], meta[k][1], params, grant,
                                   {d: outputs.get(d, {}) for d in meta[k][2]}, budget) for k in ready}
            timeout = max(REGISTRY[meta[k][1]].timeout_seconds for k in ready) * REGISTRY[meta[ready[0]][1]].max_attempts
            for k, f in futs.items():
                try:
                    state[k] = f.result(timeout=timeout)
                except FutTimeout:
                    _update_step(meta[k][0], status="failed", error=f"Timed out after {timeout}s")
                    state[k] = "failed"
                if state[k] == "succeeded":
                    with SessionLocal() as db:
                        outputs[k] = db.get(AgentExecutionStep, meta[k][0]).output
    with SessionLocal() as db:
        run = db.get(AgentRun, run_id)
        counts = {s: sum(1 for v in state.values() if v == s) for s in set(state.values())}
        if run.cancel_requested:
            run.status = "cancelled"
        elif counts.get("failed") or counts.get("blocked"):
            run.status = "partial" if counts.get("succeeded") else "failed"
        else:
            run.status = "awaiting_review"  # human review checkpoint
        run.result = {"steps": counts, "human_review": "Hypotheses, mappings and plans produced by this run require human review before "
                                                        "progression; nothing has been qualified or written to CRM."}
        run.cost_usd, run.tokens_in, run.tokens_out = round(budget.spent_usd, 6), budget.tokens_in, budget.tokens_out
        run.finished_at = utcnow()
        audit.record(db, "agent_run.finish", "agent_run", run.id, actor_type="agent", account_id=run.account_id, payload={"status": run.status, **counts})
        db.commit()
        db.refresh(run)
        return run


def cancel_run(db, run: AgentRun, user_id: str) -> AgentRun:
    if run.status in ("succeeded", "partial", "failed", "cancelled", "awaiting_review"):
        raise DomainError("Run already finished", code="invalid_state", status_code=409)
    run.cancel_requested = True
    if run.status == "pending":
        run.status = "cancelled"
        for st in db.scalars(select(AgentExecutionStep).where(AgentExecutionStep.run_id == run.id, AgentExecutionStep.status == "pending")):
            st.status, st.error = "cancelled", "Run cancelled"
    audit.record(db, "agent_run.cancel", "agent_run", run.id, actor_id=user_id, account_id=run.account_id)
    db.commit()
    return run


def resume_run(db, run: AgentRun, user_id: str, enqueue_job: bool = True) -> AgentRun:
    """Incremental re-execution: only failed/blocked/cancelled/pending steps are re-run; succeeded/skipped outputs are reused."""
    if run.status not in ("partial", "failed", "cancelled"):
        raise DomainError("Only partial, failed or cancelled runs can be resumed", code="invalid_state", status_code=409)
    n = 0
    for st in db.scalars(select(AgentExecutionStep).where(AgentExecutionStep.run_id == run.id)):
        if st.status in ("failed", "blocked", "cancelled", "pending", "running"):
            st.status, st.error, st.attempt = "pending", None, 0
            n += 1
    run.status, run.cancel_requested, run.finished_at = "pending", False, None
    audit.record(db, "agent_run.resume", "agent_run", run.id, actor_id=user_id, account_id=run.account_id, payload={"steps_reset": n})
    if enqueue_job:
        enqueue(db, "workflow", {"run_id": run.id}, idempotency_key=f"run:{run.id}:{utcnow().timestamp()}")
    db.commit()
    return run


@handler("workflow")
def _workflow_job(db, payload: dict):
    run_id = payload.get("run_id")
    if not run_id:  # scheduled refresh: run with the scheduling user's *current* grant (revoked access -> no run)
        from app.models import User
        from app.services.authz import grant_for
        params = dict(payload.get("params") or {})
        uid = params.pop("_requested_by", None)
        user = db.get(User, uid) if uid else None
        g = grant_for(db, user, payload["account_id"]) if user and user.is_active else None
        if not g:
            raise DomainError("Scheduling user no longer has access to the account", code="forbidden", status_code=403)
        run_id = start_run(db, account_id=payload["account_id"], workflow=payload["workflow"], params=params, grant=g, user_id=uid,
                           enqueue_job=False).id
    execute_run(run_id)
