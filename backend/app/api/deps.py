from __future__ import annotations

import time
from collections import defaultdict, deque

import jwt
from fastapi import Depends, Header, Request
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.core.errors import DomainError
from app.core.security import decode_access_token
from app.models import User
from app.services.authz import AccountGrant, require_account

DB = Depends(get_db)


class Unauthorized(DomainError):
    status_code = 401

    def __init__(self, msg: str = "Not authenticated"):
        super().__init__(msg, code="unauthorized")


def current_user(authorization: str | None = Header(default=None), db: Session = DB) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise Unauthorized()
    token = authorization.split(" ", 1)[1]
    try:
        claims = decode_access_token(token)
    except jwt.PyJWTError:
        raise Unauthorized("Invalid or expired token")
    user = db.get(User, claims["sub"])
    if not user or not user.is_active:
        raise Unauthorized("User inactive or missing")
    return user


CurrentUser = Depends(current_user)


def account_grant(level: str = "read"):
    def dep(account_id: str, user: User = CurrentUser, db: Session = DB) -> AccountGrant:
        return require_account(db, user, account_id, level)
    return Depends(dep)


class RateLimiter:
    """In-process sliding-window limiter (per key). Production should use a shared store; documented in SECURITY_MODEL.md."""

    def __init__(self):
        self.hits: dict[str, deque] = defaultdict(deque)

    def check(self, key: str, limit: int, window: float = 60.0) -> None:
        now = time.monotonic()
        q = self.hits[key]
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            raise DomainError("Too many requests", code="rate_limited", status_code=429)
        q.append(now)


limiter = RateLimiter()


def login_rate_limit(request: Request):
    ip = request.client.host if request.client else "unknown"
    limiter.check(f"login:{ip}", get_settings().login_rate_limit_per_minute)
