from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.errors import correlation_id_var
from app.core.security import redact
from app.models import AuditLog


def record(db: Session, action: str, entity_type: str, entity_id: str | None = None, *, actor_id: str | None = None,
           actor_type: str = "user", account_id: str | None = None, payload: dict | None = None) -> AuditLog:
    """Append an audit entry (caller commits as part of the same unit of work)."""
    entry = AuditLog(action=action, entity_type=entity_type, entity_id=entity_id, actor_id=actor_id, actor_type=actor_type,
                     account_id=account_id, payload=redact(_jsonable(payload or {})), correlation_id=correlation_id_var.get())
    db.add(entry)
    return entry


def _jsonable(obj):
    from datetime import date, datetime
    from decimal import Decimal
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, Decimal):
        return str(obj)
    if isinstance(obj, (date, datetime)):
        return obj.isoformat()
    return obj
