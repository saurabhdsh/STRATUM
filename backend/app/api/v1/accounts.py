from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import DB, CurrentUser
from app.core.errors import Conflict, NotFound
from app.models import Account, AccountPermission, BusinessUnit, Industry, User
from app.models.enums import AccessLevel
from app.schemas.common import (
    AccountIn, AccountOut, AccountPatch, BusinessUnitIn, BusinessUnitOut, PermissionIn, PermissionOut,
)
from app.services import audit
from app.services.authz import accessible_account_ids, require_account, require_permission

router = APIRouter(prefix="/accounts", tags=["accounts"])


@router.get("", response_model=list[AccountOut])
def list_accounts(user: User = CurrentUser, db: Session = DB):
    ids = accessible_account_ids(db, user)
    if not ids:
        return []
    return list(db.scalars(select(Account).where(Account.id.in_(ids)).order_by(Account.name)))


@router.post("", response_model=AccountOut, status_code=201)
def create_account(body: AccountIn, user: User = CurrentUser, db: Session = DB):
    """Create a customer account (e.g. Humana, Pfizer). The creating user is granted lead + financial access so the
    account appears in their selector immediately. Additional users are granted separately under Administration."""
    require_permission(user, "accounts:create")
    if db.scalar(select(Account).where(func.lower(Account.name) == body.name.lower())):
        raise Conflict(f"Account '{body.name}' already exists", code="duplicate_account")
    industry_id = None
    if body.industry:
        ind = db.scalar(select(Industry).where(func.lower(Industry.name) == body.industry.lower()))
        if not ind:
            ind = Industry(name=body.industry)
            db.add(ind)
            db.flush()
        industry_id = ind.id
    acct = Account(**body.model_dump(exclude={"industry"}), industry_id=industry_id)
    db.add(acct)
    db.flush()
    # Creator always gets lead access so the account is usable without a separate grant step.
    db.add(AccountPermission(account_id=acct.id, user_id=user.id, access_level=AccessLevel.LEAD,
                             financial_access=True, restricted_document_access=True))
    audit.record(db, "account.create", "account", acct.id, actor_id=user.id, account_id=acct.id, payload=body.model_dump())
    audit.record(db, "permission.grant", "account_permission", None, actor_id=user.id, account_id=acct.id,
                 payload={"user_id": user.id, "access_level": AccessLevel.LEAD, "financial_access": True,
                          "restricted_document_access": True, "reason": "creator_auto_grant"})
    db.commit()
    return acct


@router.get("/{account_id}", response_model=AccountOut)
def get_account(account_id: str, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id)
    return db.get(Account, account_id)


@router.patch("/{account_id}", response_model=AccountOut)
def patch_account(account_id: str, body: AccountPatch, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id, AccessLevel.LEAD)
    acct = db.get(Account, account_id)
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        setattr(acct, k, v)
    audit.record(db, "account.update", "account", acct.id, actor_id=user.id, account_id=acct.id, payload=changes)
    db.commit()
    return acct


@router.get("/{account_id}/permissions", response_model=list[PermissionOut])
def list_permissions(account_id: str, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id, AccessLevel.LEAD)
    return list(db.scalars(select(AccountPermission).where(AccountPermission.account_id == account_id)))


@router.put("/{account_id}/permissions", response_model=PermissionOut)
def grant_permission(account_id: str, body: PermissionIn, user: User = CurrentUser, db: Session = DB):
    require_permission(user, "admin")
    require_account(db, user, account_id)
    if not db.get(User, body.user_id):
        raise NotFound("User")
    p = db.scalar(select(AccountPermission).where(AccountPermission.account_id == account_id, AccountPermission.user_id == body.user_id))
    if not p:
        p = AccountPermission(account_id=account_id, user_id=body.user_id, access_level=body.access_level)
        db.add(p)
    p.access_level = body.access_level
    p.financial_access = body.financial_access
    p.restricted_document_access = body.restricted_document_access
    audit.record(db, "permission.grant", "account_permission", None, actor_id=user.id, account_id=account_id, payload=body.model_dump())
    db.commit()
    return p


@router.delete("/{account_id}/permissions/{user_id}", status_code=204)
def revoke_permission(account_id: str, user_id: str, user: User = CurrentUser, db: Session = DB):
    require_permission(user, "admin")
    p = db.scalar(select(AccountPermission).where(AccountPermission.account_id == account_id, AccountPermission.user_id == user_id))
    if not p:
        raise NotFound("Permission")
    db.delete(p)
    audit.record(db, "permission.revoke", "account_permission", None, actor_id=user.id, account_id=account_id, payload={"user_id": user_id})
    db.commit()


# ---- Business units -------------------------------------------------------------------------

@router.get("/{account_id}/business-units", response_model=list[BusinessUnitOut])
def list_bus(account_id: str, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id)
    return list(db.scalars(select(BusinessUnit).where(BusinessUnit.account_id == account_id).order_by(BusinessUnit.unit_type, BusinessUnit.name)))


@router.post("/{account_id}/business-units", response_model=BusinessUnitOut, status_code=201)
def create_bu(account_id: str, body: BusinessUnitIn, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id, AccessLevel.WRITE)
    if db.scalar(select(BusinessUnit).where(BusinessUnit.account_id == account_id, func.lower(BusinessUnit.name) == body.name.lower())):
        raise Conflict("Business unit already exists", code="duplicate_business_unit")
    if body.parent_id:
        parent = db.get(BusinessUnit, body.parent_id)
        if not parent or parent.account_id != account_id:
            raise NotFound("Parent business unit")
    bu = BusinessUnit(account_id=account_id, **body.model_dump(), origin="manual", classification="human_validated")
    db.add(bu)
    db.flush()
    audit.record(db, "business_unit.create", "business_unit", bu.id, actor_id=user.id, account_id=account_id, payload=body.model_dump())
    db.commit()
    return bu


@router.patch("/{account_id}/business-units/{bu_id}", response_model=BusinessUnitOut)
def update_bu(account_id: str, bu_id: str, body: dict, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id, AccessLevel.WRITE)
    bu = db.get(BusinessUnit, bu_id)
    if not bu or bu.account_id != account_id:
        raise NotFound("Business unit")
    allowed = {"name", "description", "aliases", "unit_type", "review_status", "geography", "parent_id"}
    changes = {k: v for k, v in body.items() if k in allowed}
    for k, v in changes.items():
        setattr(bu, k, v)
    if changes.get("review_status") == "approved":
        bu.classification = "human_validated"
    audit.record(db, "business_unit.update", "business_unit", bu.id, actor_id=user.id, account_id=account_id, payload=changes)
    db.commit()
    return bu
