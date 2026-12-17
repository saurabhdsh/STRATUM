from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import DB, CurrentUser, limiter
from app.ask import engine
from app.ask.tools import TOOLS
from app.models import AskSession, User

router = APIRouter(prefix="/ask", tags=["ASK STRATUM"])


@router.post("")
def ask(body: dict, user: User = CurrentUser, db: Session = DB):
    limiter.check(f"ask:{user.id}", 30)
    return engine.ask(db, user, body.get("question", ""), session_id=body.get("session_id"), account_id=body.get("account_id"))


@router.get("/tools")
def tools(user: User = CurrentUser):
    return [{"name": n, "description": t.description, "params": t.params.model_json_schema(), "numeric": t.numeric,
             "requires_financial_access": t.needs_financial} for n, t in TOOLS.items()]


@router.get("/sessions")
def sessions(user: User = CurrentUser, db: Session = DB):
    return [{"id": s.id, "title": s.title, "account_id": s.account_id, "created_at": s.created_at.isoformat()}
            for s in db.scalars(select(AskSession).where(AskSession.user_id == user.id).order_by(AskSession.created_at.desc()).limit(50))]


@router.get("/sessions/{session_id}")
def session(session_id: str, user: User = CurrentUser, db: Session = DB):
    return engine.history(db, user, session_id)
