"""Ingestion orchestration: upload -> profile -> proposed mapping -> (user corrections) -> preview -> atomic commit -> rollback.

Idempotency: same account + file hash + mapping hash, already committed => replay (no new rows).
Snapshot replacement: committing a second file for an existing (source_system, snapshot_date) requires replace_existing=True,
which rolls back the superseded job in the same transaction.
"""
from __future__ import annotations

import hashlib
import json
from datetime import date
from decimal import Decimal

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.models import Competitor
from app.services import competition
from app.core.config import get_settings
from app.core.db import utcnow
from app.core.errors import Conflict, DomainError, NotFound
from app.ingestion.profiler import FIELDS, profile_workbook
from app.ingestion.readers import Grid, UnsafeFile, detect_kind, read_tabular
from app.ingestion.resolver import bu_resolver, practice_resolver
from app.ingestion.transform import StageLookup, transform
from app.models import (
    AccountRevenue, BusinessUnit, CrmOpportunity, CrmOpportunitySnapshot, DataQualityIssue, Engagement, EntityEvidenceLink,
    EvidenceRecord, IngestionJob, IngestionMapping, OpportunityPracticeMapping, QuarantinedRecord, ServicePractice, SourceDocument,
    StageMapping,
)
from app.services import audit
from app.storage import get_store

TABULAR_KINDS = {"xlsx", "csv", "json"}
VALID_ROLES = {"crm_opportunities", "revenue", "engagements", "business_units", "ignore"}


def scan_for_malware(data: bytes) -> dict:
    """Integration point for an AV/malware scanning service. Unconfigured by default; reported truthfully."""
    return {"status": "not_configured", "detail": "No malware scanning integration configured; file parsed as inert data only."}


def _grids(db: Session, job: IngestionJob) -> dict[str, Grid]:
    doc = db.get(SourceDocument, job.document_id)
    data = get_store().get(doc.storage_key)
    return {g.name: g for g in read_tabular(job.filename, data)}


def upload(db: Session, account_id: str, user_id: str, filename: str, data: bytes, source_system: str = "crm",
           snapshot_date: date | None = None) -> IngestionJob:
    s = get_settings()
    if len(data) > s.max_upload_mb * 1024 * 1024:
        raise UnsafeFile(f"File exceeds {s.max_upload_mb} MB limit")
    if not data:
        raise UnsafeFile("Empty file")
    kind = detect_kind(filename, data)
    if kind not in TABULAR_KINDS:
        raise UnsafeFile(f"'{filename}' is not a supported tabular source (xlsx, csv, json). Use document upload for PDF/Word/PowerPoint.")
    scan = scan_for_malware(data)
    grids = read_tabular(filename, data)  # validates structure & safety before anything is stored
    key, sha = get_store().put(data, suffix="." + filename.rsplit(".", 1)[-1] if "." in filename else "")
    doc = SourceDocument(account_id=account_id, title=filename, source_type="crm_export" if source_system == "crm" else "workbook",
                         origin="internal", filename=filename, storage_key=key, size_bytes=len(data), sha256=sha,
                         retrieved_at=utcnow(), parse_status="parsed", uploaded_by=user_id, credibility=0.9,
                         meta={"kind": kind, "malware_scan": scan})
    prior = db.scalar(select(func.max(SourceDocument.version)).where(SourceDocument.account_id == account_id, SourceDocument.filename == filename))
    doc.version = (prior or 0) + 1
    db.add(doc)
    db.flush()
    profile = profile_workbook(grids)
    job = IngestionJob(account_id=account_id, document_id=doc.id, filename=filename, file_sha256=sha, source_system=source_system,
                       status="profiled", snapshot_date=snapshot_date, profile=profile, created_by=user_id,
                       summary={"malware_scan": scan})
    db.add(job)
    db.flush()
    for sp in profile["sheets"]:
        db.add(IngestionMapping(job_id=job.id, sheet_name=sp["sheet_name"], sheet_role=sp["sheet_role"],
                                header_rows=sp["header_rows"], data_start_row=sp["data_start_row"] or 1,
                                columns=[{k: c[k] for k in ("index", "header", "field", "confidence", "reason", "scale", "currency_hint")}
                                         for c in sp["columns"]],
                                defaults={}, status="proposed"))
    audit.record(db, "ingestion.upload", "ingestion_job", job.id, actor_id=user_id, account_id=account_id,
                 payload={"filename": filename, "sha256": sha, "sheets": len(profile["sheets"])})
    db.commit()
    return job


def get_job(db: Session, account_id: str, job_id: str) -> IngestionJob:
    job = db.get(IngestionJob, job_id)
    if not job or job.account_id != account_id:
        raise NotFound("Ingestion job")
    return job


def mappings(db: Session, job_id: str) -> list[IngestionMapping]:
    return list(db.scalars(select(IngestionMapping).where(IngestionMapping.job_id == job_id).order_by(IngestionMapping.created_at)))


def update_mapping(db: Session, job: IngestionJob, user_id: str, sheet_name: str, body: dict) -> IngestionMapping:
    if job.status in ("committed", "rolled_back", "duplicate"):
        raise Conflict("Mapping cannot change after commit; upload again to re-import", code="job_immutable")
    m = db.scalar(select(IngestionMapping).where(IngestionMapping.job_id == job.id, IngestionMapping.sheet_name == sheet_name))
    if not m:
        raise NotFound("Sheet mapping")
    if "sheet_role" in body:
        if body["sheet_role"] not in VALID_ROLES:
            raise DomainError(f"Invalid sheet role '{body['sheet_role']}'", code="invalid_mapping", status_code=422)
        m.sheet_role = body["sheet_role"]
    if "data_start_row" in body:
        m.data_start_row = int(body["data_start_row"])
    if "columns" in body:
        cols = {c["index"]: dict(c) for c in m.columns}
        for upd in body["columns"]:
            i = upd["index"]
            if i not in cols:
                raise DomainError(f"Unknown column index {i}", code="invalid_mapping", status_code=422)
            f = upd.get("field")
            if f is not None and f not in FIELDS:
                raise DomainError(f"Unknown canonical field '{f}'", code="invalid_mapping", status_code=422)
            cols[i]["field"] = f
            cols[i]["confidence"] = 1.0 if f else 0.0
            cols[i]["reason"] = "user correction"
            if "scale" in upd:
                cols[i]["scale"] = str(Decimal(str(upd["scale"]))) if upd["scale"] else None
        used = [c["field"] for c in cols.values() if c.get("field")]
        dupes = {f for f in used if used.count(f) > 1}
        if dupes:
            raise DomainError(f"Fields mapped to more than one column: {sorted(dupes)}", code="invalid_mapping", status_code=422)
        m.columns = [cols[k] for k in sorted(cols)]
    if "defaults" in body:
        d = dict(body["defaults"])
        if d.get("currency") and (len(d["currency"]) != 3 or not d["currency"].isalpha()):
            raise DomainError("Default currency must be an ISO-4217 code", code="invalid_mapping", status_code=422)
        m.defaults = d
    m.status = "confirmed"
    m.confirmed_by = user_id
    job.status = "profiled"
    audit.record(db, "ingestion.mapping_update", "ingestion_job", job.id, actor_id=user_id, account_id=job.account_id,
                 payload={"sheet": sheet_name, "change": body})
    db.commit()
    return m


def _mapping_dicts(ms: list[IngestionMapping]) -> list[dict]:
    return [{"sheet_name": m.sheet_name, "sheet_role": m.sheet_role, "data_start_row": m.data_start_row, "columns": m.columns,
             "defaults": m.defaults or {}} for m in ms]


def _stage_lookup(db: Session, account_id: str, source_system: str) -> StageLookup:
    rows = db.scalars(select(StageMapping).where((StageMapping.account_id.is_(None)) | (StageMapping.account_id == account_id)))
    m: dict[str, tuple[str, str]] = {}
    for r in sorted(rows, key=lambda r: (r.account_id is not None, r.source_system != "*")):  # account/source-specific win
        if r.source_system in ("*", source_system):
            m[r.raw_stage] = (r.normalized_stage, r.qualification_state)
    return StageLookup(m)


def run_transform(db: Session, job: IngestionJob) -> dict:
    ms = _mapping_dicts(mappings(db, job.id))
    acct_settings = {}
    from app.models import Account
    acct = db.get(Account, job.account_id)
    acct_settings = acct.settings or {}
    return transform(job.account_id, job.filename, _grids(db, job), ms, bu_res=bu_resolver(db, job.account_id),
                     practice_res=practice_resolver(db), stages=_stage_lookup(db, job.account_id, job.source_system),
                     low_conf_threshold=float(acct_settings.get("low_confidence_threshold", 0.7)), default_snapshot=job.snapshot_date)


def mapping_hash(db: Session, job: IngestionJob) -> str:
    ms = _mapping_dicts(mappings(db, job.id))
    payload = json.dumps({"m": ms, "snap": str(job.snapshot_date), "src": job.source_system}, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode()).hexdigest()


def preview(db: Session, job: IngestionJob, user_id: str) -> dict:
    if job.status in ("committed", "rolled_back"):
        return job.preview
    result = run_transform(db, job)
    issues = result["issues"]
    summary = {
        "snapshot_date": result["snapshot_date"],
        "stats": result["stats"],
        "issues_by_type": _count(issues, "issue_type"),
        "issues_by_severity": _count(issues, "severity"),
        "quarantined": len(result["quarantine"]),
        "new_business_units": sorted({o["raw_business_unit"] for o in result["opportunities"]
                                      if o["bu_match"] and o["bu_match"]["method"] == "new"}),
        "totals_preview": _totals(result["opportunities"]),
    }
    job.preview = {"summary": summary, "opportunities": result["opportunities"][:500], "issues": issues[:1000],
                   "quarantine": result["quarantine"][:500], "revenue": result["revenue"][:200],
                   "engagements": result["engagements"][:200], "business_units": result["business_units"][:200]}
    job.status = "previewed"
    db.commit()
    return job.preview


def _count(items, key):
    out: dict[str, int] = {}
    for i in items:
        out[i[key]] = out.get(i[key], 0) + 1
    return out


def _totals(opps: list[dict]) -> dict:
    """Preview totals by qualification/currency over distinct opportunities with actual amounts."""
    out: dict[str, dict[str, str]] = {}
    for o in opps:
        if o["amount_status"] != "actual" or not o["currency"] or o["amount"] is None:
            continue
        b = out.setdefault(o["qualification_state"], {})
        b[o["currency"]] = str(Decimal(b.get(o["currency"], "0")) + Decimal(o["amount"]))
    return out


# --------------------------------------------------------------------------------------------------------------
def commit(db: Session, job: IngestionJob, user_id: str, replace_existing: bool = False) -> dict:
    if job.status == "rolled_back":
        raise Conflict("Job was rolled back; upload the file again", code="job_rolled_back")
    mh = mapping_hash(db, job)
    if job.status == "committed":
        return {**job.summary, "idempotent_replay": True}
    if job.status == "duplicate":
        dup = db.get(IngestionJob, (job.summary or {}).get("idempotent_replay_of"))
        return {**(dup.summary if dup else {}), "idempotent_replay": True, "replayed_job_id": dup.id if dup else None}
    dup = db.scalar(select(IngestionJob).where(IngestionJob.account_id == job.account_id, IngestionJob.file_sha256 == job.file_sha256,
                                               IngestionJob.mapping_hash == mh, IngestionJob.status == "committed",
                                               IngestionJob.id != job.id))
    if dup:
        job.status = "duplicate"
        job.summary = {**(job.summary or {}), "idempotent_replay_of": dup.id}
        job.error = f"Identical file and mapping already committed as job {dup.id}; nothing imported"
        db.commit()
        return {**dup.summary, "idempotent_replay": True, "replayed_job_id": dup.id}

    result = run_transform(db, job)
    snap = date.fromisoformat(result["snapshot_date"])
    blocking = [i for i in result["issues"] if i["issue_type"] == "multiple_snapshot_dates"]
    if blocking:
        raise DomainError(blocking[0]["message"], code="ingestion_blocked", status_code=422)
    try:
        if result["opportunities"]:
            existing = db.scalar(select(IngestionJob).join(CrmOpportunitySnapshot, CrmOpportunitySnapshot.ingestion_job_id == IngestionJob.id)
                                 .where(IngestionJob.account_id == job.account_id, IngestionJob.source_system == job.source_system,
                                        IngestionJob.status == "committed", CrmOpportunitySnapshot.snapshot_date == snap).limit(1))
            if existing:
                if not replace_existing:
                    raise Conflict(f"A snapshot for {snap} from '{job.source_system}' already exists (job {existing.id}). "
                                   "Re-submit with replace_existing=true to supersede it.", code="snapshot_exists",
                                   details={"existing_job_id": existing.id})
                _rollback_records(db, existing)
                existing.status, existing.rolled_back_at = "rolled_back", utcnow()
                job.supersedes_job_id = existing.id
                db.flush()
                result = run_transform(db, job)  # re-resolve against post-rollback entities
        job.status, job.committed_at, job.mapping_hash = "committed", utcnow(), mh  # within the transaction
        db.flush()
        summary = _persist(db, job, result, snap, user_id)
        job.summary = {**(job.summary or {}), **summary}
        audit.record(db, "ingestion.commit", "ingestion_job", job.id, actor_id=user_id, account_id=job.account_id, payload=summary)
        db.commit()
    except Exception as e:
        db.rollback()
        if not isinstance(e, DomainError):
            job = db.get(IngestionJob, job.id)
            job.status, job.error = "failed", f"{type(e).__name__}: {e}"[:2000]
            db.commit()
        raise
    return job.summary


def _persist(db: Session, job: IngestionJob, result: dict, snap: date, user_id: str) -> dict:
    acct_id = job.account_id
    created_bus: list[str] = []
    created_practices: list[str] = []
    counts = {"opportunities_created": 0, "opportunities_updated": 0, "snapshots": 0, "practice_mappings": 0, "issues": 0,
              "review_items": 0, "quarantined": 0, "revenue_rows": 0, "engagements": 0, "evidence_records": 0}

    bu_by_norm: dict[str, str] = {}

    def ensure_bu(match: dict | None, raw: str | None, unit_type: str = "business_unit", description: str = "") -> str | None:
        if not raw:
            return None
        if match and match.get("id") and match["method"] in ("exact", "alias", "fuzzy"):
            return match["id"]
        from app.ingestion.normalize import norm_text
        k = norm_text(raw)
        if k in bu_by_norm:
            return bu_by_norm[k]
        existing = db.scalar(select(BusinessUnit).where(BusinessUnit.account_id == acct_id, func.lower(BusinessUnit.name) == raw.strip().lower()))
        if existing:
            bu_by_norm[k] = existing.id
            return existing.id
        ut = "horizontal_function" if "horizontal" in raw.lower() or "enterprise" in raw.lower() and "function" in raw.lower() else unit_type
        bu = BusinessUnit(account_id=acct_id, name=raw.strip()[:200], unit_type=ut, origin="import", classification="source_backed",
                          review_status="approved", description=description)
        db.add(bu)
        db.flush()
        created_bus.append(bu.id)
        bu_by_norm[k] = bu.id
        return bu.id

    pr_by_norm: dict[str, str] = {}

    def ensure_practice(match: dict | None, raw: str | None) -> str | None:
        if not raw:
            return None
        if match and match.get("id"):
            return match["id"]
        from app.ingestion.normalize import norm_text
        k = norm_text(raw)
        if k in pr_by_norm:
            return pr_by_norm[k]
        existing = db.scalar(select(ServicePractice).where(func.lower(ServicePractice.name) == raw.strip().lower()))
        if existing:
            pr_by_norm[k] = existing.id
            return existing.id
        p = ServicePractice(name=raw.strip()[:160], approved=False, origin="import", taxonomy_version="import",
                            description="Created from import; pending catalog review")
        db.add(p)
        db.flush()
        created_practices.append(p.id)
        pr_by_norm[k] = p.id
        return p.id

    for b in result["business_units"]:
        ensure_bu(None, b["name"], description=b["description"])

    doc = db.get(SourceDocument, job.document_id)
    opp_ids_by_crm: dict[str, str] = {}
    for o in result["opportunities"]:
        bu_id = ensure_bu(o["bu_match"], o["raw_business_unit"])
        opp = db.scalar(select(CrmOpportunity).where(CrmOpportunity.account_id == acct_id, CrmOpportunity.source_system == job.source_system,
                                                     CrmOpportunity.crm_id == o["crm_id"]))
        if not opp:
            opp = CrmOpportunity(account_id=acct_id, source_system=job.source_system, crm_id=o["crm_id"], id_resolution=o["id_resolution"],
                                 first_ingestion_job_id=job.id)
            db.add(opp)
            db.flush()
            counts["opportunities_created"] += 1
        else:
            counts["opportunities_updated"] += 1
        opp_ids_by_crm[o["crm_id"]] = opp.id
        snapshot = CrmOpportunitySnapshot(
            opportunity_id=opp.id, account_id=acct_id, ingestion_job_id=job.id, snapshot_date=snap, name=o["name"], business_unit_id=bu_id,
            raw_business_unit=o["raw_business_unit"], bu_mapping_confidence=(o["source_confidence"] if o["source_confidence"] is not None
                                                                              else (o["bu_match"] or {}).get("confidence")),
            raw_stage=o["raw_stage"], normalized_stage=o["normalized_stage"], raw_qualification=o["raw_qualification"],
            qualification_state=o["qualification_state"], amount=Decimal(o["amount"]) if o["amount"] is not None else None,
            raw_amount=o["raw_amount"], amount_type=o["amount_type"], amount_status=o["amount_status"], currency=o["currency"],
            close_date=date.fromisoformat(o["close_date"]) if o["close_date"] else None, owner=o["owner"], lineage=o["lineage"],
            extra={"bu_match": o["bu_match"], "bu_low_confidence": o["bu_low_confidence"], "competitors": o.get("competitors", [])})
        db.add(snapshot)
        db.flush()
        for cn in o.get("competitors", []):  # register competitors named in CRM (names only; no facts asserted)
            if not competition.resolve(db, cn):
                db.add(Competitor(name=cn[:200], origin="crm_import"))
                db.flush()
        counts["snapshots"] += 1
        for p in o["practices"]:
            pid = ensure_practice(p["match"], p["raw"])
            db.add(OpportunityPracticeMapping(
                snapshot_id=snapshot.id, opportunity_id=opp.id, practice_id=pid, business_unit_id=bu_id, raw_practice=p["raw"],
                practice_mapping_confidence=p["match"]["confidence"], allocated_amount=Decimal(p["allocated_amount"]) if p["allocated_amount"] else None,
                allocation_method="explicit" if p["allocated_amount"] is not None else "none", mapping_confidence_source=p["source_confidence"],
                review_status="needs_review" if (p["needs_review"] or o["bu_low_confidence"]) else "approved", lineage=p["lineage"]))
            counts["practice_mappings"] += 1
        ev = EvidenceRecord(account_id=acct_id, document_id=doc.id, source_type="crm_export", source_name=job.filename,
                            source_ref=f"ingestion_job:{job.id}", location=o["lineage"][0], structured_field={
                                "crm_id": o["crm_id"], "amount": o["amount"], "currency": o["currency"], "stage": o["raw_stage"],
                                "qualification": o["raw_qualification"], "snapshot_date": snap.isoformat(), "rows": o["lineage"]},
                            assertion=f"CRM opportunity {o['crm_id']} recorded as {o['qualification_state']}", effective_date=snap,
                            source_credibility=0.9, extraction_confidence=1.0, extraction_method="deterministic_parser",
                            source_version=doc.version, classification="source_backed", verification_state="unverified")
        db.add(ev)
        db.flush()
        db.add(EntityEvidenceLink(evidence_id=ev.id, entity_type="crm_opportunity", entity_id=opp.id, relation="supports", account_id=acct_id))
        counts["evidence_records"] += 1

    for r in result["revenue"]:
        db.add(AccountRevenue(account_id=acct_id, business_unit_id=ensure_bu(r["bu_match"], r["raw_bu"]),
                              practice_id=ensure_practice(r["practice_match"], r["raw_practice"]),
                              period_start=date.fromisoformat(r["period_start"]), period_end=date.fromisoformat(r["period_end"]),
                              amount=Decimal(r["amount"]), currency=r["currency"], revenue_type="recognized", classification="actual",
                              ingestion_job_id=job.id, source_row={"lineage": r["lineage"], "raw": r["raw"]}))
        counts["revenue_rows"] += 1
    for e in result["engagements"]:
        db.add(Engagement(account_id=acct_id, business_unit_id=ensure_bu(e["bu_match"], e["raw_bu"]),
                          practice_id=ensure_practice(e["practice_match"], e["raw_practice"]), name=e["name"][:300],
                          description=e["description"], start_date=date.fromisoformat(e["start_date"]) if e["start_date"] else None,
                          end_date=date.fromisoformat(e["end_date"]) if e["end_date"] else None,
                          tcv=Decimal(e["tcv"]) if e["tcv"] else None, currency=e["currency"], classification="source_backed",
                          ingestion_job_id=job.id))
        counts["engagements"] += 1

    for i in result["issues"]:
        crm = i["details"].get("crm_id")
        db.add(DataQualityIssue(account_id=acct_id, ingestion_job_id=job.id, issue_type=i["issue_type"], severity=i["severity"],
                                message=i["message"], lineage=i["lineage"], details=i["details"], is_review_item=i["is_review_item"],
                                entity_type="crm_opportunity" if crm in opp_ids_by_crm else None, entity_id=opp_ids_by_crm.get(crm)))
        counts["issues"] += 1
        counts["review_items"] += int(i["is_review_item"])
    for q in result["quarantine"]:
        db.add(QuarantinedRecord(ingestion_job_id=job.id, account_id=acct_id, sheet_name=q["sheet_name"], row_number=q["row_number"],
                                 raw=q["raw"], reasons=q["reasons"]))
        counts["quarantined"] += 1
    db.flush()
    recompute_current(db, acct_id, job.source_system)
    return {**counts, "snapshot_date": snap.isoformat(), "created_business_unit_ids": created_bus,
            "created_practice_ids": created_practices, "stats": result["stats"]}


def recompute_current(db: Session, account_id: str, source_system: str) -> None:
    """Mirror each opportunity's latest snapshot into canonical current fields; mark absent-from-latest as inactive."""
    latest_date = db.scalar(select(func.max(CrmOpportunitySnapshot.snapshot_date)).join(IngestionJob)
                            .where(CrmOpportunitySnapshot.account_id == account_id, IngestionJob.source_system == source_system,
                                   IngestionJob.status == "committed"))
    opps = db.scalars(select(CrmOpportunity).where(CrmOpportunity.account_id == account_id, CrmOpportunity.source_system == source_system))
    for opp in opps:
        snap = db.scalar(select(CrmOpportunitySnapshot).join(IngestionJob).where(
            CrmOpportunitySnapshot.opportunity_id == opp.id, IngestionJob.status == "committed")
            .order_by(CrmOpportunitySnapshot.snapshot_date.desc(), CrmOpportunitySnapshot.created_at.desc()).limit(1))
        if not snap:
            continue
        opp.latest_snapshot_id = snap.id
        for f in ("name", "business_unit_id", "raw_stage", "normalized_stage", "qualification_state", "amount", "amount_type",
                  "amount_status", "currency", "close_date", "owner", "snapshot_date"):
            setattr(opp, f, getattr(snap, f))
        opp.is_active = snap.snapshot_date == latest_date


def _rollback_records(db: Session, job: IngestionJob) -> dict:
    acct = job.account_id
    snap_opp_ids = set(db.scalars(select(CrmOpportunitySnapshot.opportunity_id).where(CrmOpportunitySnapshot.ingestion_job_id == job.id)))
    n_snap = db.execute(delete(CrmOpportunitySnapshot).where(CrmOpportunitySnapshot.ingestion_job_id == job.id)).rowcount
    db.execute(delete(DataQualityIssue).where(DataQualityIssue.ingestion_job_id == job.id))
    db.execute(delete(QuarantinedRecord).where(QuarantinedRecord.ingestion_job_id == job.id))
    db.execute(delete(AccountRevenue).where(AccountRevenue.ingestion_job_id == job.id))
    db.execute(delete(Engagement).where(Engagement.ingestion_job_id == job.id))
    ev_ids = list(db.scalars(select(EvidenceRecord.id).where(EvidenceRecord.source_ref == f"ingestion_job:{job.id}")))
    if ev_ids:
        db.execute(delete(EvidenceRecord).where(EvidenceRecord.id.in_(ev_ids)))
    db.flush()
    removed_opps = 0
    for oid in snap_opp_ids:
        remaining = db.scalar(select(func.count()).select_from(CrmOpportunitySnapshot).where(CrmOpportunitySnapshot.opportunity_id == oid))
        if not remaining:
            db.execute(delete(CrmOpportunity).where(CrmOpportunity.id == oid))
            removed_opps += 1
    db.flush()
    recompute_current(db, acct, job.source_system)
    removed_bus = 0
    for bu_id in (job.summary or {}).get("created_business_unit_ids", []):
        from app.services.references import bu_is_referenced
        if not bu_is_referenced(db, bu_id):
            db.execute(delete(BusinessUnit).where(BusinessUnit.id == bu_id))
            removed_bus += 1
    for pid in (job.summary or {}).get("created_practice_ids", []):
        used = db.scalar(select(func.count()).select_from(OpportunityPracticeMapping).where(OpportunityPracticeMapping.practice_id == pid))
        if not used:
            db.execute(delete(ServicePractice).where(ServicePractice.id == pid, ServicePractice.approved.is_(False)))
    return {"snapshots_removed": n_snap, "opportunities_removed": removed_opps, "business_units_removed": removed_bus}


def rollback(db: Session, job: IngestionJob, user_id: str) -> dict:
    if job.status != "committed":
        raise Conflict(f"Only committed jobs can be rolled back (status={job.status})", code="invalid_state")
    try:
        res = _rollback_records(db, job)
        job.status, job.rolled_back_at = "rolled_back", utcnow()
        job.summary = {**(job.summary or {}), "rollback": res}
        audit.record(db, "ingestion.rollback", "ingestion_job", job.id, actor_id=user_id, account_id=job.account_id, payload=res)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return res


def resolve_issue(db: Session, account_id: str, issue_id: str, user_id: str, body: dict) -> DataQualityIssue:
    """Human resolution of a review item. Corrections (e.g. BU reassignment) are applied and learned as aliases."""
    issue = db.get(DataQualityIssue, issue_id)
    if not issue or issue.account_id != account_id:
        raise NotFound("Issue")
    action = body.get("action", "resolve")
    if action not in ("resolve", "dismiss", "reassign_bu", "approve_mapping"):
        raise DomainError("Unknown action", code="invalid_action", status_code=422)
    if action == "reassign_bu":
        bu = db.get(BusinessUnit, body.get("business_unit_id"))
        if not bu or bu.account_id != account_id:
            raise NotFound("Business unit")
        if issue.entity_type == "crm_opportunity" and issue.entity_id:
            opp = db.get(CrmOpportunity, issue.entity_id)
            if opp and opp.latest_snapshot_id:
                snap = db.get(CrmOpportunitySnapshot, opp.latest_snapshot_id)
                snap.business_unit_id = bu.id
                snap.bu_mapping_confidence = 1.0
                snap.extra = {**(snap.extra or {}), "bu_corrected_by": user_id}
                db.execute(update(OpportunityPracticeMapping).where(OpportunityPracticeMapping.snapshot_id == snap.id)
                           .values(business_unit_id=bu.id, review_status="corrected"))
                opp.business_unit_id = bu.id
                raw = (issue.details or {}).get("raw_bu") or snap.raw_business_unit
                if raw and raw.lower() != bu.name.lower() and raw not in (bu.aliases or []):
                    bu.aliases = [*(bu.aliases or []), raw]  # human-approved correction becomes reusable knowledge
    elif action == "approve_mapping" and issue.entity_type == "crm_opportunity" and issue.entity_id:
        opp = db.get(CrmOpportunity, issue.entity_id)
        if opp and opp.latest_snapshot_id:
            db.execute(update(OpportunityPracticeMapping).where(OpportunityPracticeMapping.snapshot_id == opp.latest_snapshot_id)
                       .values(review_status="approved"))
    issue.status = "dismissed" if action == "dismiss" else "resolved"
    issue.resolution = {"action": action, "comment": body.get("comment"), "business_unit_id": body.get("business_unit_id")}
    issue.resolved_by = user_id
    audit.record(db, "review.resolve", "data_quality_issue", issue.id, actor_id=user_id, account_id=account_id, payload=issue.resolution)
    db.commit()
    return issue
