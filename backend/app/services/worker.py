"""Persistent background job worker (DB-backed queue, in-process thread; multiple workers safe via SKIP LOCKED)."""
from __future__ import annotations

import logging
import threading
import traceback
from collections.abc import Callable
from datetime import timedelta

from sqlalchemy import or_, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import SessionLocal, utcnow
from app.models import BackgroundJob, Schedule

log = logging.getLogger("stratum.worker")

HANDLERS: dict[str, Callable[[Session, dict], None]] = {}


def handler(kind: str):
    def deco(fn):
        HANDLERS[kind] = fn
        return fn
    return deco


def enqueue(db: Session, kind: str, payload: dict, idempotency_key: str | None = None) -> BackgroundJob:
    if idempotency_key:
        existing = db.scalar(select(BackgroundJob).where(BackgroundJob.idempotency_key == idempotency_key))
        if existing:
            return existing
    job = BackgroundJob(kind=kind, payload=payload, idempotency_key=idempotency_key, scheduled_for=utcnow())
    db.add(job)
    db.flush()
    return job


def _load_handlers():
    # importing registers handlers (modules may not exist in early phases)
    import importlib
    for mod in ("app.agents.orchestrator", "app.services.job_handlers"):
        try:
            importlib.import_module(mod)
        except ModuleNotFoundError as e:
            if e.name != mod:
                raise


def claim_next(db: Session) -> BackgroundJob | None:
    stale = utcnow() - timedelta(minutes=30)
    row = db.execute(text(
        "SELECT id FROM background_jobs WHERE (status='queued' AND (scheduled_for IS NULL OR scheduled_for <= now())) "
        "OR (status='running' AND locked_at < :stale) ORDER BY created_at LIMIT 1 FOR UPDATE SKIP LOCKED"), {"stale": stale}).first()
    if not row:
        return None
    job = db.get(BackgroundJob, row[0])
    job.status = "running"
    job.locked_at = utcnow()
    job.attempts += 1
    db.commit()
    return job


def run_one(db: Session) -> bool:
    _load_handlers()
    job = claim_next(db)
    if not job:
        return False
    fn = HANDLERS.get(job.kind)
    try:
        if not fn:
            raise RuntimeError(f"no handler for job kind '{job.kind}'")
        fn(db, job.payload)
        job = db.get(BackgroundJob, job.id)
        job.status = "done"
        job.error = None
    except Exception as e:  # noqa: BLE001
        db.rollback()
        job = db.get(BackgroundJob, job.id)
        job.error = f"{type(e).__name__}: {e}\n{traceback.format_exc(limit=3)}"[:4000]
        job.status = "failed" if job.attempts >= job.max_attempts else "queued"
        job.scheduled_for = utcnow() + timedelta(seconds=5 * job.attempts)
        log.warning("job %s failed (attempt %s): %s", job.id, job.attempts, e)
    db.commit()
    return True


def enqueue_due_schedules(db: Session) -> int:
    n = 0
    now = utcnow()
    for s in db.scalars(select(Schedule).where(Schedule.enabled.is_(True))):
        if s.last_run_at is None or s.last_run_at + timedelta(minutes=s.interval_minutes) <= now:
            enqueue(db, "workflow", {"workflow": s.workflow, "account_id": s.account_id, "params": s.params, "schedule_id": s.id})
            s.last_run_at = now
            n += 1
    db.commit()
    return n


class Worker:
    def __init__(self):
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="stratum-worker", daemon=True)

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._thread.join(timeout=5)

    def _loop(self):
        poll = get_settings().worker_poll_seconds
        while not self._stop.is_set():
            try:
                with SessionLocal() as db:
                    enqueue_due_schedules(db)
                    while not self._stop.is_set() and run_one(db):
                        pass
            except Exception:  # noqa: BLE001
                log.exception("worker loop error")
            self._stop.wait(poll)


__all__ = ["enqueue", "handler", "run_one", "Worker", "or_"]
