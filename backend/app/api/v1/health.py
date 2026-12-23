from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import DB
from app.core.config import get_settings

router = APIRouter(tags=["health"])


@router.get("/health")
def health():
    return {"status": "ok", "service": "stratum-backend"}


@router.get("/health/ready")
def ready(db: Session = DB):
    checks = {}
    try:
        db.execute(text("select 1"))
        checks["database"] = "ok"
        exts = {r[0] for r in db.execute(text("select extname from pg_extension"))}
        checks["pgvector"] = "ok" if "vector" in exts else "missing"
        rev = db.execute(text("select version_num from alembic_version")).scalar()
        checks["migration"] = rev or "none"
    except Exception as e:  # noqa: BLE001
        checks["database"] = f"error: {type(e).__name__}"
    s = get_settings()
    checks["llm_provider"] = s.resolved_llm_provider() or "unconfigured"
    checks["environment"] = s.environment
    ok = checks.get("database") == "ok"
    return {"status": "ready" if ok else "degraded", "checks": checks}
