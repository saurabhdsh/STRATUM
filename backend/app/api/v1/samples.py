"""Downloadable synthetic sample files for Data Studio, plus one-click upload onto an account."""
from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.deps import DB, CurrentUser, limiter
from app.core.errors import NotFound
from app.ingestion import service as svc
from app.ingestion.samples import get_sample, list_samples
from app.models import User
from app.models.enums import AccessLevel
from app.services.authz import require_account, require_permission

router = APIRouter(tags=["ingestion samples"])


@router.get("/ingestion/samples")
def samples(user: User = CurrentUser):
    require_permission(user, "ingest")
    return list_samples()


@router.get("/ingestion/samples/{sample_id}")
def download_sample(sample_id: str, user: User = CurrentUser):
    require_permission(user, "ingest")
    try:
        meta, data = get_sample(sample_id)
    except KeyError:
        raise NotFound("Sample")
    return Response(content=data, media_type=meta["content_type"],
                    headers={"content-disposition": f'attachment; filename="{meta["filename"]}"'})


@router.post("/accounts/{account_id}/ingestion/samples/{sample_id}", status_code=201)
def upload_sample(account_id: str, sample_id: str, user: User = CurrentUser, db: Session = DB):
    """Profile a labelled synthetic sample onto the selected account. Preview and commit remain explicit."""
    require_account(db, user, account_id, AccessLevel.WRITE)
    require_permission(user, "ingest")
    limiter.check(f"upload:{user.id}", 30)
    try:
        meta, data = get_sample(sample_id)
    except KeyError:
        raise NotFound("Sample")
    from app.api.v1.ingestion import _job_out
    job = svc.upload(db, account_id, user.id, meta["filename"], data, source_system=meta["source_system"])
    return _job_out(job, include_profile=True)