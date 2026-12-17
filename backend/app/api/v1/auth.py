from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import DB, CurrentUser, Unauthorized, login_rate_limit
from app.core.config import get_settings
from app.core.db import utcnow
from app.core.security import create_access_token, verify_password
from app.models import User
from app.schemas.common import LoginIn, TokenOut, UserOut
from app.services import audit
from app.services.authz import ROLE_PERMISSIONS, accessible_account_ids

router = APIRouter(prefix="/auth", tags=["authentication"])


@router.post("/login", response_model=TokenOut, dependencies=[Depends(login_rate_limit)])
def login(body: LoginIn, db: Session = DB):
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if not user or not user.is_active or not user.password_hash or not verify_password(body.password, user.password_hash):
        audit.record(db, "auth.login_failed", "user", None, actor_type="anonymous", payload={"email": body.email.lower()})
        db.commit()
        raise Unauthorized("Invalid credentials")
    user.last_login_at = utcnow()
    audit.record(db, "auth.login", "user", user.id, actor_id=user.id)
    db.commit()
    s = get_settings()
    return TokenOut(access_token=create_access_token(user.id, {"role": user.role}), expires_in=s.access_token_minutes * 60)


@router.get("/me")
def me(user: User = CurrentUser, db: Session = DB):
    return {
        "user": UserOut.model_validate(user).model_dump(),
        "permissions": sorted(ROLE_PERMISSIONS.get(user.role, set())),
        "account_ids": accessible_account_ids(db, user),
        "sso": {"configured": False, "note": "Enterprise SSO (OIDC) adapter is unconfigured; local password auth is active."},
    }
