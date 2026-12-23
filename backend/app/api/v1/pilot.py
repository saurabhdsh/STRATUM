"""Humana reference-pilot bootstrap and the Whitespace → Pipeline workspace."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter
from sqlalchemy.orm import Session

from app.api.deps import DB, CurrentUser
from app.models import User
from app.services import humana_pilot
from app.services.authz import require_account, require_permission

router = APIRouter(tags=["pilot"])


@router.post("/pilot/humana")
def bootstrap_humana(user: User = CurrentUser, db: Session = DB):
    """Create or refresh the Humana reference account: payer taxonomy and labelled story inputs. Does not fabricate CRM rows."""
    require_permission(user, "accounts:create")
    return humana_pilot.seed_humana(db, user)


@router.get("/accounts/{account_id}/reports/whitespace-pipeline")
def whitespace_pipeline(account_id: str, as_of: date | None = None, user: User = CurrentUser, db: Session = DB):
    """Five-stage Whitespace → Pipeline workspace computed from live account records."""
    grant = require_account(db, user, account_id)
    return humana_pilot.workspace(db, grant, as_of)
