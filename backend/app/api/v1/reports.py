from __future__ import annotations

import json

from fastapi import APIRouter
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.deps import DB, CurrentUser, limiter
from app.core.errors import DomainError, NotFound
from app.models import OpportunityHypothesis, User
from app.services import audit
from app.services import reports as svc
from app.services.authz import require_account, require_permission

router = APIRouter(prefix="/accounts/{account_id}/reports", tags=["reports & exports"])

MIME = {"md": "text/markdown; charset=utf-8", "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation", "json": "application/json",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}


@router.get("/kpis")
def kpis(account_id: str, user: User = CurrentUser, db: Session = DB):
    return svc.kpis(db, require_account(db, user, account_id))


@router.get("/cp-readiness")
def cp_readiness(account_id: str, user: User = CurrentUser, db: Session = DB):
    """CP/PMO data contract checklist: pre-filled vs automated vs required, with live account state."""
    return svc.cp_readiness(db, require_account(db, user, account_id))


@router.get("/hypotheses.{fmt}")
def export_hypotheses(account_id: str, fmt: str, user: User = CurrentUser, db: Session = DB):
    g = require_account(db, user, account_id)
    require_permission(user, "export")
    limiter.check(f"export:{user.id}", 60)
    if fmt == "json":
        body = json.dumps({"classification": "AI hypotheses - not CRM pipeline", "items": svc.hypotheses_rows(db, g)}, default=str).encode()
    elif fmt == "xlsx":
        body = svc.hypotheses_xlsx(db, g)
    else:
        raise DomainError("format must be json or xlsx", code="invalid_format", status_code=422)
    audit.record(db, f"export.hypotheses_{fmt}", "account", account_id, actor_id=user.id, account_id=account_id)
    db.commit()
    return Response(body, media_type=MIME[fmt], headers={"content-disposition": f'attachment; filename="hypotheses.{fmt}"'})


@router.get("/kpis.json")
def export_kpis(account_id: str, user: User = CurrentUser, db: Session = DB):
    g = require_account(db, user, account_id)
    require_permission(user, "export")
    limiter.check(f"export:{user.id}", 60)
    audit.record(db, "export.kpis_json", "account", account_id, actor_id=user.id, account_id=account_id)
    db.commit()
    return Response(json.dumps(svc.kpis(db, g), default=str), media_type=MIME["json"],
                    headers={"content-disposition": 'attachment; filename="kpis.json"'})


@router.get("/briefs/{hid}.{fmt}")
def pursuit_brief(account_id: str, hid: str, fmt: str, user: User = CurrentUser, db: Session = DB):
    """Executive pursuit brief retaining evidence references, assumptions and validation status. Built deterministically from records."""
    g = require_account(db, user, account_id)
    require_permission(user, "export")
    limiter.check(f"export:{user.id}", 60)
    h = db.get(OpportunityHypothesis, hid)
    if not h or h.account_id != account_id:
        raise NotFound("Hypothesis")
    b = svc.brief(db, g, h)
    md = svc.brief_markdown(b)
    if fmt == "md":
        body = md.encode()
    elif fmt == "docx":
        body = svc.brief_docx(md)
    elif fmt == "pptx":
        body = svc.brief_pptx(b, md)
    elif fmt == "json":
        body = json.dumps(b, default=str).encode()
    else:
        raise DomainError("format must be md, docx, pptx or json", code="invalid_format", status_code=422)
    audit.record(db, f"export.brief_{fmt}", "opportunity_hypothesis", h.id, actor_id=user.id, account_id=account_id)
    db.commit()
    return Response(body, media_type=MIME[fmt], headers={"content-disposition": f'attachment; filename="{h.code}-brief.{fmt}"'})
