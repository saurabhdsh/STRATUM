from __future__ import annotations

import csv
import io
import json
from datetime import date
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.deps import DB, CurrentUser
from app.core.errors import DomainError, NotFound
from app.models import User
from app.services import audit
from app.services import pipeline as pl
from app.services.authz import require_account, require_financial, require_permission

router = APIRouter(prefix="/accounts/{account_id}/pipeline", tags=["pipeline & financial metrics"])
BASELINE_DIR = Path(__file__).resolve().parents[3] / "fixtures" / "reference_baselines"


def _fin(db, user, account_id):
    g = require_account(db, user, account_id)
    require_financial(g)
    return g


@router.get("/snapshots")
def snapshots(account_id: str, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id)
    return pl.available_snapshots(db, account_id)


@router.get("/summary")
def summary(account_id: str, as_of: date | None = None, user: User = CurrentUser, db: Session = DB):
    _fin(db, user, account_id)
    return pl.summary(db, account_id, as_of)


@router.get("/by/{dimension}")
def by_dimension(account_id: str, dimension: str, as_of: date | None = None, user: User = CurrentUser, db: Session = DB):
    _fin(db, user, account_id)
    if dimension not in ("business_unit", "practice"):
        raise DomainError("dimension must be business_unit or practice", code="invalid_dimension", status_code=422)
    return pl.by_dimension(db, account_id, dimension, as_of)


@router.get("/matrix")
def matrix(account_id: str, as_of: date | None = None, user: User = CurrentUser, db: Session = DB):
    _fin(db, user, account_id)
    return pl.matrix(db, account_id, as_of)


@router.get("/opportunities")
def opportunities(account_id: str, as_of: date | None = None, business_unit_id: str | None = None, practice_id: str | None = None,
                  qualification: str | None = None, limit: int = 500, offset: int = 0, user: User = CurrentUser, db: Session = DB):
    _fin(db, user, account_id)
    return pl.drilldown(db, account_id, as_of, business_unit_id=business_unit_id, practice_id=practice_id,
                        qualification=qualification, limit=min(limit, 2000), offset=offset)


@router.get("/movement")
def movement(account_id: str, from_date: date, to_date: date, source_system: str = "crm", user: User = CurrentUser, db: Session = DB):
    _fin(db, user, account_id)
    return pl.movement(db, account_id, from_date, to_date, source_system)


@router.get("/baselines")
def baselines(account_id: str, user: User = CurrentUser, db: Session = DB):
    require_account(db, user, account_id)
    return [{"id": p.stem, **{k: v for k, v in json.loads(p.read_text()).items() if k in ("label", "classification", "account_name", "snapshot_date")}}
            for p in sorted(BASELINE_DIR.glob("*.json"))]


@router.post("/reconcile")
def reconcile(account_id: str, body: dict, as_of: date | None = None, user: User = CurrentUser, db: Session = DB):
    """Body: {"baseline_id": "<fixture id>"} or {"baseline": {...}}."""
    _fin(db, user, account_id)
    baseline = body.get("baseline")
    if body.get("baseline_id"):
        p = BASELINE_DIR / f"{Path(body['baseline_id']).name}.json"
        if not p.exists():
            raise NotFound("Baseline")
        baseline = json.loads(p.read_text())
    if not isinstance(baseline, dict):
        raise DomainError("Provide baseline_id or baseline", code="invalid_baseline", status_code=422)
    return pl.reconcile_baseline(db, account_id, baseline, as_of)


@router.get("/export.csv")
def export_csv(account_id: str, as_of: date | None = None, user: User = CurrentUser, db: Session = DB):
    """Row-level reconciliation export (one row per opportunity x practice mapping) with lineage."""
    _fin(db, user, account_id)
    require_permission(user, "export")
    data = pl.drilldown(db, account_id, as_of, limit=100_000)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["classification", "crm_id", "id_resolution", "opportunity", "business_unit", "raw_business_unit", "qualification_state",
                "raw_qualification", "normalized_stage", "raw_stage", "amount", "amount_status", "amount_type", "currency", "practice",
                "raw_practice", "allocated_amount", "allocation_method", "snapshot_date", "source_rows"])
    for r in data["items"]:
        for p in r["practices"] or [{}]:
            w.writerow(["CRM pipeline (source-backed)", r["crm_id"], r["id_resolution"], r["name"], r["business_unit"], r["raw_business_unit"],
                        r["qualification_state"], r["raw_qualification"], r["normalized_stage"], r["raw_stage"], r["amount"], r["amount_status"],
                        r["amount_type"], r["currency"], p.get("practice"), p.get("raw"), p.get("allocated_amount"), p.get("allocation_method"),
                        r["snapshot_date"], "; ".join(f"{l['sheet']}!{l['row']}" for l in r["lineage"])])
    audit.record(db, "export.pipeline_csv", "account", account_id, actor_id=user.id, account_id=account_id, payload={"rows": data["total"]})
    db.commit()
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"content-disposition": f'attachment; filename="pipeline_{account_id[:8]}.csv"'})
