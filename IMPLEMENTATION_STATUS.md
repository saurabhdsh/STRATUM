# STRATUM AI — Implementation Status

Spec: `CLAUDE.md` (authoritative). This file is the persistent tracker; update after every phase.

## Resume here
Next action: Phase 9 production hardening. That means the security review, remaining deliverable docs (README, ARCHITECTURE, PRODUCT_REQUIREMENTS, DATA_MODEL, ONTOLOGY_DESIGN, AGENT_ARCHITECTURE, INGESTION_FRAMEWORK, SCORING_ENGINE, API_CONTRACTS, SECURITY_MODEL, EVALUATION_FRAMEWORK, DEPLOYMENT_GUIDE, KNOWN_LIMITATIONS), `.env.example`, unified dev/start scripts, and a clean-setup verification.
Run tests: `cd backend && uv run pytest -q -p no:warnings -rs` (122 passed, 1 skipped live test as of 2026-12-17).

## Phase checklist
| Phase | Status | Acceptance gate | Evidence |
|---|---|---|---|
| 1 Foundation | DONE | health/ready, migrations, auth, RBAC, account segregation, audit | `tests/test_phase1_foundation.py` 10 passed |
| 2 Data Intelligence | DONE | profile/mapping/preview/commit/rollback, idempotent imports, no double counting, snapshots/movement, baseline reconciliation | `tests/test_phase2_ingestion.py` 23 passed |
| 3 Knowledge & Context | DONE | evidence registry + conflicts, hybrid retrieval with permission scope, typed graph, context envelope, SSRF-safe fetch, presence states, catalog | `tests/test_phase3_knowledge.py` 23 passed |
| 4 Agentic Intelligence | DONE (live provider smoke not run) | provider-neutral gateway (Anthropic SDK, OpenAI, Azure, Gemini, OpenAI-compatible, Bedrock) with contract tests; data-handling policy; budgets; usage/cost; persistent DAG orchestrator (parallel, retries, cancel, resume, SSE); 11 agents + context enrichment; grounding check rejects unsupported LLM output | `tests/test_phase4_agents.py` 16 passed, 1 skipped (live, opt-in `STRATUM_LIVE_TESTS=1`) |
| 5 Commercial Intelligence | DONE | whitespace strategies with unknown-coverage routing, approved-catalog matching, explainable scoring (provisional/incomplete, separate confidence, reproducible, scenarios, policy approval), lifecycle gates, 10-question leadership validation, CRM linking, 30-45-60 plans, feedback/learning proposals | `tests/test_phase5_commercial.py` 14 passed |
| 6 Backend Validation | DONE (backend scope) | cross-account isolation across all routers, export permissions/labels, restricted-evidence redaction in briefs, KPIs with definitions, admin governance (masked credentials, truthful integration states), schedules using current grants, audit trail | `tests/test_phase6_regression.py` 9 passed; scenario map in TEST_REPORT.md |
| 7 Application Experience | DONE (verified) | React 19 + Vite 8 + TS + Tailwind 4 + TanStack Query + ECharts + React Flow in `frontend/`. All 11 screens (dashboard, business map, presence, heatmap, whitespace, opportunity workspace with briefs/lifecycle/leadership validation/feedback, 30-45-60 tracker, knowledge explorer, Data Studio, agent command center with SSE and polling fallback, administration), plus the ASK STRATUM panel and Evidence Inspector. API paths are type-checked against the generated OpenAPI schema. Guarded synthetic seed script `backend/scripts/seed_demo.py` and non-production DB reset `backend/scripts/reset_db.py` | `npm run build` clean; Playwright 12/12 passed against the real backend and seeded synthetic DB |
| 8 ASK STRATUM | BACKEND DONE (UI pending in Phase 7) | typed read-only permission-scoped tools (12), LLM planner with validation + deterministic retrieval-based planner, entity/account resolution, follow-ups via persisted sessions, comparisons, grounded synthesis with number check, missing-data statements | `tests/test_phase8_ask.py` 27 passed; held-out routing 12/14 (`evals/ask_routing_holdout.py`) |
| 9 Production Hardening | TODO | | |

## Environment (verified 2026-12-17)
- macOS, Python 3.12 (uv), PostgreSQL 16.13 (Homebrew), pgvector 0.8.0 built from source for PG16, Node 24.
- Databases: `stratum` (dev), `stratum_test` (tests).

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
