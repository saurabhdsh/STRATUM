"""Administration & governance. Credentials are never returned; integration states are reported truthfully."""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import DB, CurrentUser
from app.core.config import get_settings
from app.core.db import utcnow
from app.core.errors import DomainError, NotFound
from app.core.security import mask_secret
from app.models import Account, AuditLog, IntegrationConfig, Schedule, StageMapping, User, ValidationQuestionTemplate
from app.models.enums import values, NormalizedStage, QualificationState
from app.services import audit
from app.services.authz import require_permission

router = APIRouter(prefix="/admin", tags=["administration"])

PROVIDER_ENV = {"openai": ("openai_api_key",), "anthropic": ("anthropic_api_key",), "azure_openai": ("azure_openai_api_key", "azure_openai_endpoint"),
                "gemini": ("gemini_api_key",), "openai_compatible": ("openai_compatible_base_url",)}


def _admin(user: User):
    require_permission(user, "admin")


@router.get("/integrations")
def integrations(user: User = CurrentUser, db: Session = DB):
    _admin(user)
    s = get_settings()
    out = []
    for i in db.scalars(select(IntegrationConfig).order_by(IntegrationConfig.kind, IntegrationConfig.name)):
        creds = PROVIDER_ENV.get(i.name)
        if creds is not None:
            present = all(getattr(s, c) for c in creds)
            state = ("default_provider" if s.resolved_llm_provider() == i.name else "credentials_present") if present else "not_configured"
            masked = {c: mask_secret(getattr(s, c)) if "key" in c else getattr(s, c) for c in creds}
        elif i.name == "malware_scan":
            state, masked = "not_configured", {}
        else:
            state, masked = ("enabled" if i.enabled else "not_configured"), {}
        out.append({"name": i.name, "kind": i.kind, "state": state, "credentials": masked, "last_test_status": i.last_test_status or "never_tested",
                    "last_test_at": i.last_test_at.isoformat() if i.last_test_at else None, "last_test_message": i.last_test_message,
                    "note": "No integration API is assumed; approved contracts must be supplied." if i.kind in
                            ("knowledge_fabric", "governance", "evaluation", "cost", "crm", "revenue") else None})
    return {"integrations": out, "llm": {"default_provider": s.resolved_llm_provider() or None,
                                         "economical_model": s.llm_economical_model or s.openai_model,
                                         "strong_model": s.llm_strong_model or s.openai_model, "allow_confidential": s.llm_allow_confidential,
                                         "run_budget_usd": s.llm_run_budget_usd},
            "embedding_provider": s.embedding_provider}


@router.post("/integrations/{name}/test")
def test_integration(name: str, user: User = CurrentUser, db: Session = DB):
    """Tests LLM providers with a tiny non-confidential call. Other integrations report not_testable until contracts exist."""
    _admin(user)
    i = db.get(IntegrationConfig, name)
    if not i:
        raise NotFound("Integration")
    if name in PROVIDER_ENV:
        from pydantic import BaseModel

        from app.llm.gateway import Gateway
        from app.llm.providers import build_provider

        class Ping(BaseModel):
            ok: bool
        try:
            g = Gateway(provider=build_provider(name), provider_name=name)
            g.complete_json(purpose="integration_test", tier="economical", instructions="Return ok=true.", payload="connectivity test",
                            schema=Ping, confidential=False, max_tokens=512)
            i.last_test_status, i.last_test_message = "passed", "Structured call succeeded"
        except Exception as e:  # noqa: BLE001
            i.last_test_status, i.last_test_message = "failed", f"{type(e).__name__}: {getattr(e, 'message', str(e))[:300]}"
    else:
        i.last_test_status, i.last_test_message = "not_testable", "No approved integration contract configured"
    i.last_test_at = utcnow()
    audit.record(db, "integration.test", "integration", name, actor_id=user.id, payload={"status": i.last_test_status})
    db.commit()
    return {"name": name, "status": i.last_test_status, "message": i.last_test_message}


@router.get("/audit")
def audit_log(account_id: str | None = None, action: str | None = None, entity_id: str | None = None, since: datetime | None = None,
              limit: int = 200, user: User = CurrentUser, db: Session = DB):
    _admin(user)
    q = select(AuditLog)
    for col, v in ((AuditLog.account_id, account_id), (AuditLog.entity_id, entity_id)):
        if v:
            q = q.where(col == v)
    if action:
        q = q.where(AuditLog.action.like(f"{action}%"))
    if since:
        q = q.where(AuditLog.occurred_at >= since)
    return [{"id": a.id, "occurred_at": a.occurred_at.isoformat(), "actor_id": a.actor_id, "actor_type": a.actor_type, "account_id": a.account_id,
             "action": a.action, "entity_type": a.entity_type, "entity_id": a.entity_id, "payload": a.payload, "correlation_id": a.correlation_id}
            for a in db.scalars(q.order_by(AuditLog.occurred_at.desc()).limit(min(limit, 1000)))]


@router.get("/stage-mappings")
def stage_mappings(account_id: str | None = None, user: User = CurrentUser, db: Session = DB):
    _admin(user)
    q = select(StageMapping).where(StageMapping.account_id == account_id) if account_id else select(StageMapping)
    return [{"id": m.id, "account_id": m.account_id, "source_system": m.source_system, "raw_stage": m.raw_stage, "normalized_stage": m.normalized_stage,
             "qualification_state": m.qualification_state, "is_open": m.is_open} for m in db.scalars(q.order_by(StageMapping.raw_stage))]


@router.post("/stage-mappings", status_code=201)
def upsert_stage_mapping(body: dict, user: User = CurrentUser, db: Session = DB):
    _admin(user)
    if body.get("normalized_stage") not in values(NormalizedStage) or body.get("qualification_state") not in values(QualificationState):
        raise DomainError("Invalid normalized_stage or qualification_state", code="invalid_stage", status_code=422)
    if body.get("account_id") and not db.get(Account, body["account_id"]):
        raise NotFound("Account")
    raw = (body.get("raw_stage") or "").strip().lower()
    if not raw:
        raise DomainError("raw_stage required", code="invalid_stage", status_code=422)
    m = db.scalar(select(StageMapping).where(StageMapping.account_id == body.get("account_id"), StageMapping.raw_stage == raw,
                                             StageMapping.source_system == body.get("source_system", "crm")))
    if not m:
        m = StageMapping(account_id=body.get("account_id"), source_system=body.get("source_system", "crm"), raw_stage=raw)
        db.add(m)
    m.normalized_stage, m.qualification_state, m.is_open = body["normalized_stage"], body["qualification_state"], body.get("is_open", True)
    db.flush()
    audit.record(db, "stage_mapping.upsert", "stage_mapping", m.id, actor_id=user.id, account_id=body.get("account_id"), payload=body)
    db.commit()
    return {"id": m.id, "raw_stage": m.raw_stage, "normalized_stage": m.normalized_stage, "qualification_state": m.qualification_state,
            "note": "Applies to future imports; existing snapshots preserve their original CRM values."}


@router.get("/validation-templates")
def templates(user: User = CurrentUser, db: Session = DB):
    _admin(user)
    return [{"id": t.id, "name": t.name, "version": t.version, "scope": t.scope, "questions": t.questions, "is_active": t.is_active}
            for t in db.scalars(select(ValidationQuestionTemplate).order_by(ValidationQuestionTemplate.name, ValidationQuestionTemplate.version))]


@router.post("/validation-templates", status_code=201)
def create_template(body: dict, user: User = CurrentUser, db: Session = DB):
    """New template version (configurable by account, industry, BU and stage). Earlier versions remain for audit."""
    _admin(user)
    qs = body.get("questions") or []
    if not qs or any(not q.get("key") or not q.get("text") for q in qs) or len({q["key"] for q in qs}) != len(qs):
        raise DomainError("questions must be a non-empty list of unique {key, text, required}", code="invalid_template", status_code=422)
    name = body.get("name", "custom")
    latest = db.scalar(select(ValidationQuestionTemplate).where(ValidationQuestionTemplate.name == name)
                       .order_by(ValidationQuestionTemplate.version.desc()).limit(1))
    scope = {k: v for k, v in (body.get("scope") or {}).items() if k in ("account_id", "industry", "business_unit_id", "stage") and v}
    if latest:
        latest.is_active = False
    t = ValidationQuestionTemplate(name=name, version=(latest.version + 1) if latest else 1, scope=scope,
                                   questions=[{"key": q["key"], "text": q["text"], "required": q.get("required", True)} for q in qs], is_active=True)
    db.add(t)
    db.flush()
    audit.record(db, "validation_template.create", "validation_template", t.id, actor_id=user.id, payload={"name": name, "version": t.version})
    db.commit()
    return {"id": t.id, "name": t.name, "version": t.version, "scope": t.scope, "questions": t.questions}


@router.get("/schedules")
def schedules(user: User = CurrentUser, db: Session = DB):
    _admin(user)
    return [{"id": s.id, "account_id": s.account_id, "workflow": s.workflow, "interval_minutes": s.interval_minutes, "enabled": s.enabled,
             "last_run_at": s.last_run_at.isoformat() if s.last_run_at else None} for s in db.scalars(select(Schedule))]


@router.post("/schedules", status_code=201)
def create_schedule(body: dict, user: User = CurrentUser, db: Session = DB):
    """Continuous intelligence schedules. Runs only when the worker is enabled; LLM steps still require a configured provider."""
    _admin(user)
    from app.agents.orchestrator import WORKFLOWS
    if body.get("workflow") not in WORKFLOWS or not db.get(Account, body.get("account_id", "")):
        raise DomainError("Valid account_id and workflow required", code="invalid_schedule", status_code=422)
    if int(body.get("interval_minutes", 0)) < 15:
        raise DomainError("interval_minutes must be >= 15", code="invalid_schedule", status_code=422)
    s = Schedule(account_id=body["account_id"], workflow=body["workflow"], interval_minutes=int(body["interval_minutes"]),
                 enabled=bool(body.get("enabled", True)), params=body.get("params", {}) | {"_requested_by": user.id})
    db.add(s)
    db.flush()
    audit.record(db, "schedule.create", "schedule", s.id, actor_id=user.id, account_id=s.account_id, payload=body)
    db.commit()
    return {"id": s.id, "workflow": s.workflow, "interval_minutes": s.interval_minutes, "enabled": s.enabled,
            "worker_enabled": get_settings().run_worker}
