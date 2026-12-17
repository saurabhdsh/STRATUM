# STRATUM AI — Architecture

## Style

STRATUM is a **modular monolith**: one FastAPI process with clear domain packages, one PostgreSQL database, and an in-process background worker backed by a durable DB queue. There are no microservices, and Docker, Neo4j and any specific LLM vendor are all optional. Components sit behind typed contracts, so each can be replaced: the LLM providers, embedding provider, object store, knowledge-fabric adapters and CRM adapters.

```
┌──────────────────────── frontend/ (React 19, Vite, TS, Tailwind, TanStack Query, ECharts, React Flow) ───────────────────────┐
│ 11 screens + ASK panel + Evidence Inspector. API paths type-checked against the backend OpenAPI schema (src/api/schema.d.ts) │
└───────────────────────────────────────────────▲──────────────────────────────────────────────────────────────────────────────┘
                                                │ /api/v1 (JSON, JWT bearer, SSE for agent progress)
┌───────────────────────────────────────────────┴────────────── backend/app ───────────────────────────────────────────────────┐
│ api/v1/*            HTTP layer: validation, authz (require_account / require_permission / require_financial), rate limits     │
│ ingestion/          L1 data ingestion: safe readers, profiler, header detection, semantic column mapping, transform, commit  │
│ knowledge/          L2 context fabric: documents/passages, hybrid retrieval, evidence registry, typed graph, context envelope │
│ services/           L3 account intelligence: deterministic pipeline/presence/financial queries, reports, audit, worker      │
│ agents/ + llm/      L4 agentic intelligence: 12 typed agents, DAG orchestrator, provider-neutral gateway, budgets, traces     │
│ commercial/         L4/L5: whitespace discovery, capability matching, scoring, validation, lifecycle, 30-45-60 planning      │
│ ask/                ASK STRATUM: entity resolution, planner (LLM or deterministic), typed read-only tools, grounded synthesis│
│ models/             SQLAlchemy canonical model (60 tables) + Alembic migrations                                              │
└───────────────────────────────────────────────┬──────────────────────────────────────────────────────────────────────────────┘
                                                │
                       PostgreSQL 16 (+ pgvector, pg_trgm) · local object store (var/storage, pluggable)
```

## The six layers (CLAUDE.md §7) and where they live

| Layer | Package(s) | Notes |
|---|---|---|
| 1. Data & intelligence ingestion | `app/ingestion`, `app/knowledge/documents.py`, `app/knowledge/fetch.py` | Variable-structure workbooks/CRM exports, documents (PDF/DOCX/PPTX/TXT/JSON), SSRF-hardened URL fetch |
| 2. Knowledge & context fabric | `app/knowledge` | Evidence registry, passages + hybrid retrieval (FTS + vector, RRF), PostgreSQL-backed typed graph, ontology, context envelope |
| 3. Account intelligence engine | `app/services/pipeline.py`, `presence.py`, `reports.py` | Deterministic Decimal aggregation, distinct-opportunity semantics, snapshots/as-of, movement, reconciliation |
| 4. Agentic opportunity intelligence | `app/agents`, `app/llm`, `app/commercial/{whitespace,matching,scoring,validation}.py` | Agents propose; domain services validate and persist |
| 5. Pursuit & revenue conversion | `app/commercial/{lifecycle,planning}.py`, `api/v1/pursuits.py` | Gated lifecycle, leadership validation, CRM linkage (no CRM writes), plans/actions |
| 6. Application experience | `frontend/`, `app/ask` | Screens consume real APIs only |

Cross-cutting concerns:
- **Authz:** `app/services/authz.py` (RBAC and account grants)
- **Audit:** `app/services/audit.py`, append-only
- **Errors and correlation IDs:** `app/core/errors.py`
- **Settings:** `app/core/config.py`
- **Evaluation:** `backend/tests`, `backend/evals`

## Key flows

**CRM import**
1. `POST /ingestion/uploads` stores the file and profiles it (sheets, header rows, column classification with confidence).
2. The user corrects the mapping if needed.
3. `preview` runs the transform without writing and reports validation issues and a quarantine.
4. `commit` writes atomically, as one transaction:
   - canonical opportunities, keyed by account, source and CRM ID;
   - per-snapshot rows and practice mappings;
   - issues and the review queue.
5. Re-committing an identical file with an identical mapping is an idempotent replay. `rollback` removes the job's rows while keeping the history.

**Whitespace and pursuit**
1. `whitespace.discover` combines demand (priorities, problems and signals with evidence), presence (engagements and revenue), CRM coverage and approved capabilities into **candidates**. Each candidate has a class and a coverage state.
2. Deduplicated candidates become **hypotheses** (`HYP-#####`).
3. `scoring` computes explainable factor scores and evidence confidence separately.
4. `validation` flags unsupported claims and other problems.
5. Humans move a hypothesis through the gated **lifecycle**, run **leadership validation**, generate a **30-45-60 plan**, and link an existing **CRM** record. Qualification is read from CRM and is never set by STRATUM.

**Agent workflow**
1. `POST /agents/runs` creates an `agent_runs` row with pending steps and enqueues a `background_jobs` row.
2. The worker claims the job (`SKIP LOCKED`) and executes the DAG:
   - steps run in parallel where dependencies allow, each with its own DB session;
   - retries are bounded and apply to retryable errors only;
   - each step has a timeout, and cancellation is cooperative.
3. Every step records:
   - its structured output and validation result;
   - the observable trace (tool calls and sources, never hidden reasoning);
   - tokens and cost, with every model call logged in `model_usage`.
4. The run ends in `awaiting_review`. `resume` re-runs only unfinished steps.

**ASK STRATUM**
1. The engine resolves the account, BU and practice mentioned in the question, then plans which typed tools to call. Planning uses either a validated LLM plan or a deterministic retrieval-based plan.
2. Each tool is a permission-scoped, read-only query with limits. No model-generated SQL is ever run.
3. The engine synthesizes an answer. A synthesis whose numbers do not appear in the tool results is discarded in favour of the deterministic summary.
4. The response carries tables, charts, sources, assumptions, limitations and next actions.

## Key design decisions

- **Graph in PostgreSQL.** `graph_nodes`/`graph_edges` carry typed, ontology-validated edges with provenance, effective dates and access scope. No graph database is required. A Weave 2.0 adapter is a declared integration point and is unconfigured.
- **Hashing embeddings by default.** A deterministic, local, lexical embedding keeps the system self-contained, and the UI labels it as lexical. OpenAI embeddings are configurable. Retrieval always fuses keyword FTS with vector similarity using reciprocal-rank fusion.
- **The DB queue is the durable source of truth.** The in-process worker can be disabled (`STRATUM_RUN_WORKER=false`) and run as a separate process for scale-out (see DEPLOYMENT_GUIDE).
- **LLMs are never used for arithmetic.** All financial figures come from `services/pipeline.py` and `presence.py`, using Decimal arithmetic, explicit currency and snapshot scope.
- **Agent output is untrusted.** Schema validation, grounding checks and domain-service invariants run before anything is persisted.

Spec deviations are recorded in [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md).
