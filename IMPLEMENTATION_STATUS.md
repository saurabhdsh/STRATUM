# STRATUM AI — Implementation Status

Spec: `CLAUDE.md` (authoritative). This file is the persistent tracker; update after every phase.

## Resume here
Next action: Phase 2 — Data Intelligence (ingestion engine).

## Phase checklist
| Phase | Status | Acceptance gate | Evidence |
|---|---|---|---|
| 1 Foundation | DONE | health/ready, migrations, auth, RBAC, account segregation, audit | `tests/test_phase1_foundation.py` 10 passed |
| 2 Data Intelligence | IN PROGRESS | | |
| 3 Knowledge & Context | TODO | | |
| 4 Agentic Intelligence | TODO | | |
| 5 Commercial Intelligence | TODO | | |
| 6 Backend Validation | TODO | | |
| 7 Application Experience | TODO | | |
| 8 ASK STRATUM | TODO | | |
| 9 Production Hardening | TODO | | |

## Environment (verified 2026-12-17)
- macOS, Python 3.12 (uv), PostgreSQL 16.13 (Homebrew), pgvector 0.8.0 built from source for PG16, Node 24.
- Databases: `stratum` (dev), `stratum_test` (tests).

## Design decisions
- Modular monolith: FastAPI + SQLAlchemy 2 + Alembic + PostgreSQL/pgvector. String UUID PKs, JSONB for flexible attributes, NUMERIC(20,2) money.
- Background jobs: PostgreSQL-backed queue (`background_jobs`, `FOR UPDATE SKIP LOCKED`) with an in-process worker thread — no Redis/Celery dependency.
