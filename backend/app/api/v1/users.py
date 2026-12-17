from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import DB, CurrentUser
from app.core.errors import Conflict, DomainError, NotFound
from app.core.security import hash_password
from app.models import RoleDef, User
from app.schemas.common import UserCreate, UserOut
from app.services import audit
from app.services.authz import require_permission

router = APIRouter(prefix="/users", tags=["administration"])


@router.get("", response_model=list[UserOut])
def list_users(user: User = CurrentUser, db: Session = DB):
    require_permission(user, "admin")
    return list(db.scalars(select(User).order_by(User.email)))


@router.post("", response_model=UserOut, status_code=201)
def create_user(body: UserCreate, user: User = CurrentUser, db: Session = DB):
    require_permission(user, "admin")
    if not db.get(RoleDef, body.role):
        raise DomainError(f"Unknown role '{body.role}'", code="invalid_role", status_code=422)
    if db.scalar(select(User).where(User.email == body.email.lower())):
        raise Conflict("User already exists", code="duplicate_user")
    u = User(email=body.email.lower(), full_name=body.full_name, role=body.role, password_hash=hash_password(body.password))
    db.add(u)
    db.flush()
    audit.record(db, "user.create", "user", u.id, actor_id=user.id, payload={"email": u.email, "role": u.role})
    db.commit()
    return u


@router.patch("/{user_id}", response_model=UserOut)
def update_user(user_id: str, body: dict, user: User = CurrentUser, db: Session = DB):
    require_permission(user, "admin")
    u = db.get(User, user_id)
    if not u:
        raise NotFound("User")
    if "role" in body:
        if not db.get(RoleDef, body["role"]):
            raise DomainError("Unknown role", code="invalid_role", status_code=422)
        u.role = body["role"]
    if "is_active" in body:
        u.is_active = bool(body["is_active"])
    if "full_name" in body:
        u.full_name = str(body["full_name"])[:200]
    audit.record(db, "user.update", "user", u.id, actor_id=user.id, payload={k: body[k] for k in body if k in {"role", "is_active", "full_name"}})
    db.commit()
    return u


@router.get("/roles")
def roles(user: User = CurrentUser, db: Session = DB):
    return [{"name": r.name, "description": r.description, "permissions": r.permissions} for r in db.scalars(select(RoleDef))]
