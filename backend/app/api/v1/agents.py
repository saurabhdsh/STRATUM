from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.agents import orchestrator as orch
from app.api.deps import DB, CurrentUser, limiter
from app.core.db import SessionLocal
from app.core.errors import NotFound
from app.llm.gateway import Gateway
from app.models import AgentExecutionStep, AgentRun, ModelUsage, User
from app.models.enums import AccessLevel
from app.services.authz import has_permission, require_account, require_permission

router = APIRouter(tags=["agents"])


@router.get("/agents")
def agent_catalog(user: User = CurrentUser):
    gw = Gateway()
    return {**orch.catalog(), "llm": {"provider": gw.provider_name, "configured": gw.configured,
                                      "note": "LLM-dependent steps are skipped (not simulated) when no provider is configured."}}


def _step_out(s: AgentExecutionStep, show_trace: bool) -> dict:
    return {"id": s.id, "step_key": s.step_key, "agent": s.agent, "agent_version": s.agent_version, "status": s.status, "attempt": s.attempt,
            "max_attempts": s.max_attempts, "depends_on": s.depends_on, "output": s.output, "validation": s.validation, "error": s.error,
            "trace": s.trace if show_trace else None, "started_at": s.started_at.isoformat() if s.started_at else None,
            "finished_at": s.finished_at.isoformat() if s.finished_at else None, "duration_ms": s.duration_ms, "cost_usd": s.cost_usd,
            "tokens_in": s.tokens_in, "tokens_out": s.tokens_out}


def _run_out(db: Session, r: AgentRun, steps: bool = True, show_trace: bool = True) -> dict:
    d = {"id": r.id, "account_id": r.account_id, "workflow": r.workflow, "workflow_version": r.workflow_version, "status": r.status,
         "params": {k: v for k, v in (r.params or {}).items() if not k.startswith("_")}, "result": r.result, "error": r.error,
         "requested_by": r.requested_by, "created_at": r.created_at.isoformat() if r.created_at else None,
         "started_at": r.started_at.isoformat() if r.started_at else None, "finished_at": r.finished_at.isoformat() if r.finished_at else None,
         "cancel_requested": r.cancel_requested, "budget_usd": r.budget_usd, "cost_usd": r.cost_usd, "tokens_in": r.tokens_in, "tokens_out": r.tokens_out}
    if steps:
        d["steps"] = [_step_out(s, show_trace) for s in db.scalars(select(AgentExecutionStep).where(AgentExecutionStep.run_id == r.id)
                                                                   .order_by(AgentExecutionStep.created_at))]
    return d


def _get_run(db, user, account_id, run_id, level=AccessLevel.READ):
    require_account(db, user, account_id, level)
    r = db.get(AgentRun, run_id)
    if not r or r.account_id != account_id:
        raise NotFound("Run")
    return r


@router.post("/accounts/{account_id}/agents/runs", status_code=202)
def start(account_id: str, body: dict, user: User = CurrentUser, db: Session = DB):
    g = require_account(db, user, account_id, AccessLevel.WRITE)
    require_permission(user, "agents:run")
    limiter.check(f"agents:{user.id}", 20)
    r = orch.start_run(db, account_id=account_id, workflow=body.get("workflow", "full_refresh"), params=body.get("params") or {}, grant=g,
                       user_id=user.id, budget_usd=body.get("budget_usd"))
    return _run_out(db, r)


@router.get("/accounts/{account_id}/agents/runs")
def list_runs(account_id: str, limit: int = 50, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id)
    rs = db.scalars(select(AgentRun).where(AgentRun.account_id == account_id).order_by(AgentRun.created_at.desc()).limit(min(limit, 200)))
    return [_run_out(db, r, steps=False) for r in rs]


@router.get("/accounts/{account_id}/agents/runs/{run_id}")
def get_run(account_id: str, run_id: str, user: User = CurrentUser, db: Session = DB):
    r = _get_run(db, user, account_id, run_id)
    return _run_out(db, r, show_trace=has_permission(user, "agents:run"))


@router.post("/accounts/{account_id}/agents/runs/{run_id}/cancel")
def cancel(account_id: str, run_id: str, user: User = CurrentUser, db: Session = DB):
    r = _get_run(db, user, account_id, run_id, AccessLevel.WRITE)
    return _run_out(db, orch.cancel_run(db, r, user.id))


@router.post("/accounts/{account_id}/agents/runs/{run_id}/resume", status_code=202)
def resume(account_id: str, run_id: str, user: User = CurrentUser, db: Session = DB):
    r = _get_run(db, user, account_id, run_id, AccessLevel.WRITE)
    require_permission(user, "agents:run")
    return _run_out(db, orch.resume_run(db, r, user.id))


@router.get("/accounts/{account_id}/agents/runs/{run_id}/events")
async def events(account_id: str, run_id: str, request: Request, user: User = CurrentUser, db: Session = DB):
    """Server-Sent Events: step status snapshots until the run reaches a terminal state."""
    _get_run(db, user, account_id, run_id)

    async def gen():
        last = None
        for _ in range(3600):
            if await request.is_disconnected():
                return
            with SessionLocal() as s:
                r = s.get(AgentRun, run_id)
                snap = {"run_status": r.status, "steps": [{"step_key": x.step_key, "status": x.status, "attempt": x.attempt}
                                                          for x in s.scalars(select(AgentExecutionStep).where(AgentExecutionStep.run_id == run_id)
                                                                             .order_by(AgentExecutionStep.created_at))]}
            if snap != last:
                yield f"event: progress\ndata: {json.dumps(snap)}\n\n"
                last = snap
            if snap["run_status"] in ("succeeded", "partial", "failed", "cancelled", "awaiting_review"):
                yield f"event: done\ndata: {json.dumps({'status': snap['run_status']})}\n\n"
                return
            await asyncio.sleep(1.0)
    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@router.get("/accounts/{account_id}/agents/usage")
def usage(account_id: str, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id)
    rows = db.execute(select(ModelUsage.provider, ModelUsage.model, ModelUsage.purpose, func.count(), func.sum(ModelUsage.tokens_in),
                             func.sum(ModelUsage.tokens_out), func.sum(ModelUsage.cost_usd), func.sum(case((ModelUsage.success.is_(False), 1), else_=0)))
                      .where(ModelUsage.account_id == account_id).group_by(ModelUsage.provider, ModelUsage.model, ModelUsage.purpose)).all()
    return [{"provider": r[0], "model": r[1], "purpose": r[2], "calls": r[3], "tokens_in": int(r[4] or 0), "tokens_out": int(r[5] or 0),
             "cost_usd": str(r[6] or 0), "failures": int(r[7] or 0), "note": "Cost is estimated from configured per-token pricing"} for r in rows]
