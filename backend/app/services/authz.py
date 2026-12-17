"""Server-side authorization: RBAC + account-level segregation + document/financial access policies.

Every account-scoped read/write goes through `require_account`. Cross-account access is denied by default.
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Forbidden, NotFound
from app.models import Account, AccountPermission, User
from app.models.enums import AccessLevel, Role

_LEVEL_RANK = {AccessLevel.READ: 1, AccessLevel.WRITE: 2, AccessLevel.LEAD: 3}

ROLE_PERMISSIONS: dict[str, set[str]] = {
    Role.ADMIN: {"admin", "accounts:create", "catalog:write", "policy:approve", "agents:run", "ingest", "export"},
    Role.ACCOUNT_LEADER: {"accounts:create", "agents:run", "ingest", "export", "policy:propose"},
    Role.ACCOUNT_MEMBER: {"agents:run", "ingest", "export"},
    Role.PRACTICE_HEAD: {"agents:run", "export", "catalog:write"},
    Role.ANALYST: {"agents:run", "ingest", "export"},
    Role.VIEWER: {"export"},
}


@dataclass
class AccountGrant:
    account_id: str
    level: str
    financial_access: bool
    restricted_document_access: bool


def has_permission(user: User, perm: str) -> bool:
    return perm in ROLE_PERMISSIONS.get(user.role, set())


def require_permission(user: User, perm: str) -> None:
    if not has_permission(user, perm):
        raise Forbidden(f"Role '{user.role}' lacks permission '{perm}'")


def grant_for(db: Session, user: User, account_id: str) -> AccountGrant | None:
    if user.role == Role.ADMIN:
        return AccountGrant(account_id, AccessLevel.LEAD, True, True)
    p = db.scalar(select(AccountPermission).where(AccountPermission.user_id == user.id, AccountPermission.account_id == account_id))
    if not p:
        return None
    return AccountGrant(account_id, p.access_level, p.financial_access, p.restricted_document_access)


def require_account(db: Session, user: User, account_id: str, level: str = AccessLevel.READ) -> AccountGrant:
    """Raises NotFound when the user has no grant (avoid leaking existence), Forbidden when level insufficient."""
    acct = db.get(Account, account_id)
    g = grant_for(db, user, account_id) if acct else None
    if not acct or not g:
        raise NotFound("Account")
    if _LEVEL_RANK[AccessLevel(g.level)] < _LEVEL_RANK[AccessLevel(level)]:
        raise Forbidden(f"Requires '{level}' access to this account")
    return g


def require_financial(grant: AccountGrant) -> None:
    if not grant.financial_access:
        raise Forbidden("Financial data access is not granted for this account")


def accessible_account_ids(db: Session, user: User) -> list[str]:
    if user.role == Role.ADMIN:
        return list(db.scalars(select(Account.id)))
    return list(db.scalars(select(AccountPermission.account_id).where(AccountPermission.user_id == user.id)))


def allowed_scopes(grant: AccountGrant) -> list[str]:
    """Document access scopes a grant can see."""
    return ["account", "public", "restricted"] if grant.restricted_document_access else ["account", "public"]
