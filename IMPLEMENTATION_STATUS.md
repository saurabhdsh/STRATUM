# STRATUM AI — Implementation Status

Spec: `CLAUDE.md` (authoritative). This file is the persistent tracker; update after every phase.

## Resume here
Humana reference pilot (2026-12-23): `POST /api/v1/pilot/humana` seeds the Humana account with the 21-row payer taxonomy, labelled v0.7 research agendas, and illustrative spend. The Whitespace → Pipeline workspace (`/whitespace-pipeline`) computes the five-stage views from live records. CRM opportunity rows are not fabricated; the Nov-2026 baseline remains a labelled reconciliation fixture until the QP Dashboard is uploaded.

Data Studio (2026-12-23): clickable drop zone plus labelled SYNTHETIC sample files (`GET /api/v1/ingestion/samples`, download, one-click profile). Samples are not Humana CRM and are never auto-committed.

Azure VM (2026-12-23): pull/setup follows SEAL on `rapid-build-dev-server`. STRATUM reads the same Cognitive Services values SEAL uses (`OPENAI_BASE_URL=https://exxondemofdr.cognitiveservices.azure.com/openai/v1`, `OPENAI_MODEL=gpt-5-mini`). The key stays in `.env` and is never committed. UI port is 3010 so it does not collide with SEAL on 3000. `scripts/setup_azure.sh` installs `uv` into `~/.local/bin` when the VM reports that `uv` is missing, and still falls back to pip + `backend/.venv` if that install fails. It also resets the local `stratum` Postgres password and writes a matching `STRATUM_DATABASE_URL`, because the example localhost URL has no password and Ubuntu rejects TCP login for `azureuser`. The live Cognitive Services call is unverified until a key is pasted on the VM.

All nine phases are implemented and verified locally. The items that remain need **external input**:
- approved LLM/research credentials, to run the live smoke test and real customer research;
- an approved TCS capability catalog;
- real customer workbooks;
- SSO, malware-scanning and CRM integration contracts.

Engineering follow-ups are listed in KNOWN_LIMITATIONS.md. Next action after an interruption: pick an item from KNOWN_LIMITATIONS "Engineering limitations", or run the live smoke test once credentials are approved.

Verify everything:
- `cd backend && uv run pytest -q -rs`: 131 passed, 1 skipped (opt-in live test)
- `cd frontend && npm run build && npx playwright test`: 13 passed

All results are as of 2026-12-17.

## Phase checklist
| Phase | Status | Acceptance gate | Evidence |
|---|---|---|---|
| 1 Foundation | DONE | health/ready, migrations, auth, RBAC, account segregation, audit | `tests/test_phase1_foundation.py` 10 passed |
| 2 Data Intelligence | DONE | profile/mapping/preview/commit/rollback, idempotent imports, no double counting, snapshots/movement, baseline reconciliation | `tests/test_phase2_ingestion.py` 23 passed |
| 3 Knowledge & Context | DONE | evidence registry + conflicts, hybrid retrieval with permission scope, typed graph, context envelope, SSRF-safe fetch, presence states, catalog | `tests/test_phase3_knowledge.py` 23 passed |
| 4 Agentic Intelligence | DONE (live provider smoke not run) | provider-neutral gateway (Anthropic SDK, OpenAI, Azure, Gemini, OpenAI-compatible, Bedrock) with contract tests; data-handling policy; budgets; usage/cost; persistent DAG orchestrator (parallel, retries, cancel, resume, SSE); 11 agents + context enrichment; grounding check rejects unsupported LLM output | `tests/test_phase4_agents.py` 16 passed, 1 skipped (live, opt-in `STRATUM_LIVE_TESTS=1`) |
| 5 Commercial Intelligence | DONE | whitespace strategies with unknown-coverage routing, approved-catalog matching, explainable scoring (provisional/incomplete, separate confidence, reproducible, scenarios, policy approval), lifecycle gates, 10-question leadership validation, CRM linking, 30-45-60 plans, feedback/learning proposals | `tests/test_phase5_commercial.py` 14 passed |
| 6 Backend Validation | DONE (backend scope) | cross-account isolation across all routers, export permissions/labels, restricted-evidence redaction in briefs, KPIs with definitions, admin governance (masked credentials, truthful integration states), schedules using current grants, audit trail | `tests/test_phase6_regression.py` 9 passed; scenario map in TEST_REPORT.md |
| 7 Application Experience | DONE (verified) | React 19 + Vite 8 + TS + Tailwind 4 + TanStack Query + ECharts + React Flow in `frontend/`. All 11 screens (dashboard, business map, presence, heatmap, whitespace, opportunity workspace with briefs/lifecycle/leadership validation/feedback, 30-45-60 tracker, knowledge explorer, Data Studio, agent command center with SSE and polling fallback, administration), plus the ASK STRATUM panel and Evidence Inspector. API paths are type-checked against the generated OpenAPI schema. Guarded synthetic seed script `backend/scripts/seed_demo.py` and non-production DB reset `backend/scripts/reset_db.py` | `npm run build` clean; Playwright 13/13 passed against the real backend and seeded synthetic DB |
| 8 ASK STRATUM | DONE (deterministic planner lexical; LLM planner tested with scripted provider only) | typed read-only permission-scoped tools (12), LLM planner with validation + deterministic retrieval-based planner, entity/account resolution, follow-ups via persisted sessions, comparisons, grounded synthesis with number check, missing-data statements | `tests/test_phase8_ask.py` 27 passed; held-out routing 12/14 (`evals/ask_routing_holdout.py`); UI covered by the Playwright ASK test |
| 9 Production Hardening | DONE (local verification; no production deployment performed) | Production startup guard (JWT secret, CORS, DB TLS, bootstrap password); empty or short secrets rejected in every environment; API docs hidden in production; CSP/COOP/HSTS headers; per-user rate limits (agents, uploads, URL fetch, exports); generic 500s; no silent router skips; standalone worker (`python -m app.worker_main`); `scripts/setup.sh` / `dev.sh` / `start_*.sh` / `seed_demo.sh`; all §28 deliverable docs, with the data model, API reference and `.env.example` generated from code | `tests/test_phase9_hardening.py` 10 passed (incl. repository secret scan). Clean clone, then `scripts/setup.sh` on a fresh DB, then `scripts/dev.sh`, then login through the frontend proxy: verified. Standalone worker executed a queued run while the API worker was disabled: verified |

## Environment (verified 2026-12-17)
- macOS, Python 3.12 (uv), PostgreSQL 16.13 (Homebrew), pgvector 0.8.0 built from source for PG16, Node 24.
- Databases: `stratum` (dev), `stratum_test` (pytest), `stratum_e2e` (Playwright; reset and seeded with synthetic data on every run).

## Design decisions
- Modular monolith: FastAPI + SQLAlchemy 2 + Alembic + PostgreSQL/pgvector. String UUID PKs, JSONB for flexible attributes, NUMERIC(20,2) money.
- Background jobs: PostgreSQL-backed queue (`background_jobs`, `FOR UPDATE SKIP LOCKED`) with an in-process worker thread — no Redis/Celery dependency.

## Phase 4-5 decisions (2026-12-17)
- LLM gateway: Anthropic path uses the official `anthropic` SDK (structured outputs via `output_config.format`); other providers use their REST contracts over httpx. Default Anthropic routing: economical `claude-haiku-5-5`, strong `claude-opus-5-5`; other providers require explicit model env vars (no guessed model ids).
- Sending account data to any provider requires `STRATUM_LLM_ALLOW_CONFIDENTIAL=true` (data-handling approval). Default false.
- Scripted test provider is refused outside `STRATUM_ENVIRONMENT=test`.
- Research output is accepted only if the cited passage was provided and the excerpt appears verbatim in it; financial values must appear in the excerpt.
- Market signal classification is rule-based (labeled), not LLM.
- Step timeouts are recorded but threads cannot be force-killed; engines are idempotent so late completion is safe (see KNOWN_LIMITATIONS).
- Agents can only perform Discovered -> Hypothesis Generated; all later lifecycle transitions are human, with lead-only gates.

- Deviation (documented): ASK STRATUM backend (Phase 8) is built before the frontend (Phase 7) so the UI wires to a real API from the start; the ASK UI is built within Phase 7.

## Phase 7-9 decisions (2026-12-17)
- Frontend talks only to `/api/v1` via the Vite proxy (dev) or the reverse proxy (prod). The JWT is held in `sessionStorage` and sent as a bearer header, so there is no cookie-based CSRF surface.
- The OpenAPI schema is regenerated into `frontend/src/api/schema.d.ts`, and every UI call uses a typed path key, so contract drift fails `tsc`.
- E2E uses an isolated `stratum_e2e` DB that is reset and seeded through the real API (`seed_demo.py`), with the LLM provider unset. No API mocking.
- Agent progress uses SSE with a polling fallback, because some proxies buffer SSE.
- Reference docs (tables, endpoints, env vars) are generated from code (`backend/scripts/gen_reference_docs.py`) to avoid documentation drift.
- Scoring-policy proposals are reachable for account leaders from Whitespace → Scoring policy, and approvals for admins. Drafts never activate without approval.
