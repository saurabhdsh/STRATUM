"""Standalone background worker process: `uv run python -m app.worker_main`.

Use with STRATUM_RUN_WORKER=false on the API processes. Jobs are claimed with SKIP LOCKED, so several workers are safe.
"""
from __future__ import annotations

import logging
import signal
import threading

import app.agents.orchestrator  # noqa: F401  (registers the "workflow" job handler)
from app.core.config import get_settings
from app.core.db import SessionLocal
from app.services.bootstrap import seed_reference_data
from app.services.worker import HANDLERS, Worker

log = logging.getLogger("stratum.worker")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    s = get_settings()
    if s.is_production and (problems := s.production_problems()):
        raise SystemExit("Refusing to start in production: " + "; ".join(problems))
    with SessionLocal() as db:
        seed_reference_data(db)
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    w = Worker()
    w.start()
    log.info("worker started; handlers=%s", sorted(HANDLERS))
    stop.wait()
    log.info("worker stopping")
    w.stop()


if __name__ == "__main__":
    main()
