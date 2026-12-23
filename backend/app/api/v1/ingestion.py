from __future__ import annotations

from datetime import date

from fastapi import APIRouter, File, Form, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import DB, CurrentUser, limiter
from app.ingestion import service as svc
from app.ingestion.profiler import FIELDS
from app.models import DataQualityIssue, IngestionJob, QuarantinedRecord, User
from app.models.enums import AccessLevel
from app.services.authz import require_account, require_permission

router = APIRouter(prefix="/accounts/{account_id}/ingestion", tags=["crm ingestion"])


def _job_out(j: IngestionJob, include_profile: bool = False) -> dict:
    d = {"id": j.id, "account_id": j.account_id, "filename": j.filename, "file_sha256": j.file_sha256, "source_system": j.source_system,
         "status": j.status, "snapshot_date": j.snapshot_date.isoformat() if j.snapshot_date else None, "summary": j.summary,
         "error": j.error, "created_at": j.created_at.isoformat(), "committed_at": j.committed_at.isoformat() if j.committed_at else None,
         "rolled_back_at": j.rolled_back_at.isoformat() if j.rolled_back_at else None, "supersedes_job_id": j.supersedes_job_id,
         "document_id": j.document_id}
    if include_profile:
        d["profile"] = j.profile
    return d


@router.get("/fields")
def canonical_fields(account_id: str, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id)
    return [{"field": f, "kind": k, "synonyms": syn} for f, (syn, k) in FIELDS.items()]


@router.post("/uploads", status_code=201)
async def upload(account_id: str, file: UploadFile = File(...), source_system: str = Form("crm"),
                 snapshot_date: date | None = Form(None), user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id, AccessLevel.WRITE)
    require_permission(user, "ingest")
    limiter.check(f"upload:{user.id}", 30)
    data = await file.read()
    job = svc.upload(db, account_id, user.id, file.filename or "upload", data, source_system=source_system[:60], snapshot_date=snapshot_date)
    return _job_out(job, include_profile=True)


@router.get("/jobs")
def list_jobs(account_id: str, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id)
    return [_job_out(j) for j in db.scalars(select(IngestionJob).where(IngestionJob.account_id == account_id).order_by(IngestionJob.created_at.desc()))]


@router.get("/jobs/{job_id}")
def get_job(account_id: str, job_id: str, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id)
    job = svc.get_job(db, account_id, job_id)
    return {**_job_out(job, include_profile=True), "preview": job.preview,
            "mappings": [{"sheet_name": m.sheet_name, "sheet_role": m.sheet_role, "header_rows": m.header_rows,
                          "data_start_row": m.data_start_row, "columns": m.columns, "defaults": m.defaults, "status": m.status}
                         for m in svc.mappings(db, job.id)]}


@router.put("/jobs/{job_id}/mappings/{sheet_name}")
def update_mapping(account_id: str, job_id: str, sheet_name: str, body: dict, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id, AccessLevel.WRITE)
    job = svc.get_job(db, account_id, job_id)
    m = svc.update_mapping(db, job, user.id, sheet_name, body)
    return {"sheet_name": m.sheet_name, "sheet_role": m.sheet_role, "columns": m.columns, "defaults": m.defaults, "status": m.status}


@router.post("/jobs/{job_id}/preview")
def preview(account_id: str, job_id: str, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id, AccessLevel.WRITE)
    return svc.preview(db, svc.get_job(db, account_id, job_id), user.id)


@router.post("/jobs/{job_id}/commit")
def commit(account_id: str, job_id: str, replace_existing: bool = False, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id, AccessLevel.WRITE)
    require_permission(user, "ingest")
    return svc.commit(db, svc.get_job(db, account_id, job_id), user.id, replace_existing=replace_existing)


@router.post("/jobs/{job_id}/rollback")
def rollback(account_id: str, job_id: str, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id, AccessLevel.LEAD)
    return svc.rollback(db, svc.get_job(db, account_id, job_id), user.id)


@router.get("/jobs/{job_id}/quarantine")
def quarantine(account_id: str, job_id: str, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id)
    svc.get_job(db, account_id, job_id)
    return [{"id": q.id, "sheet_name": q.sheet_name, "row_number": q.row_number, "raw": q.raw, "reasons": q.reasons}
            for q in db.scalars(select(QuarantinedRecord).where(QuarantinedRecord.ingestion_job_id == job_id).order_by(QuarantinedRecord.row_number))]


@router.get("/issues")
def issues(account_id: str, status: str | None = "open", review_only: bool = False, job_id: str | None = None,
           issue_type: str | None = None, limit: int = 200, offset: int = 0, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id)
    q = select(DataQualityIssue).where(DataQualityIssue.account_id == account_id)
    if status:
        q = q.where(DataQualityIssue.status == status)
    if review_only:
        q = q.where(DataQualityIssue.is_review_item.is_(True))
    if job_id:
        q = q.where(DataQualityIssue.ingestion_job_id == job_id)
    if issue_type:
        q = q.where(DataQualityIssue.issue_type == issue_type)
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    items = db.scalars(q.order_by(DataQualityIssue.severity.desc(), DataQualityIssue.created_at).limit(min(limit, 1000)).offset(offset))
    return {"total": total, "limit": limit, "offset": offset, "items": [
        {"id": i.id, "issue_type": i.issue_type, "severity": i.severity, "message": i.message, "lineage": i.lineage, "details": i.details,
         "status": i.status, "is_review_item": i.is_review_item, "entity_type": i.entity_type, "entity_id": i.entity_id,
         "ingestion_job_id": i.ingestion_job_id, "resolution": i.resolution} for i in items]}


@router.post("/issues/{issue_id}/resolve")
def resolve(account_id: str, issue_id: str, body: dict, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id, AccessLevel.WRITE)
    i = svc.resolve_issue(db, account_id, issue_id, user.id, body)
    return {"id": i.id, "status": i.status, "resolution": i.resolution}
