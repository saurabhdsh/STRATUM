# STRATUM AI — Account Growth & Revenue Intelligence Platform

*From Customer Intelligence to Revenue Acceleration.*

STRATUM AI turns customer data into qualified pipeline:

**Customer Data → Business Knowledge → Strategic Intelligence → Evidence-Based Whitespace → Prioritized Opportunities → Commercial Pursuits → Qualified Pipeline**

It is a modular monolith with three parts:
- **Backend:** FastAPI, SQLAlchemy and PostgreSQL with pgvector.
- **Frontend:** React, TypeScript and Vite.
- **Agents:** a provider-neutral LLM gateway with a persistent agent orchestrator.

The authoritative product and engineering specification is [`CLAUDE.md`](CLAUDE.md). Current progress, verified results and remaining work are in [`IMPLEMENTATION_STATUS.md`](IMPLEMENTATION_STATUS.md) and [`TEST_REPORT.md`](TEST_REPORT.md).

> **Data honesty.** Several rules hold everywhere:
> - Missing revenue is *unknown*, never zero.
> - AI hypotheses are never CRM pipeline.
> - A blank matrix cell is never whitespace.
> - Every financial figure comes from deterministic backend queries.
> - The demo account and the seeded capability catalog are **synthetic / illustrative** and labeled as such in the UI.

## Quick start (macOS / Linux, no Docker)

Prerequisites (Homebrew not required):
- PostgreSQL 16+ with [pgvector](https://github.com/pgvector/pgvector) — easiest on Mac: [Postgres.app](https://postgresapp.com/) (open it once → Initialize; optionally install command-line tools from its Settings)
- Python 3.12 — [python.org](https://www.python.org/downloads/)
- Node.js 20+ — [nodejs.org](https://nodejs.org/)
- Optional: [uv](https://docs.astral.sh/uv/). If `uv` is missing, `setup.sh` uses a local `backend/.venv` + pip automatically.

```bash
scripts/setup.sh            # creates .env from .env.example, installs deps, creates DBs, runs migrations
# edit .env: set STRATUM_BOOTSTRAP_ADMIN_EMAIL / STRATUM_BOOTSTRAP_ADMIN_PASSWORD (first admin is created on startup)
scripts/dev.sh              # backend :8000 (+ worker) and frontend :3000 together
```

Open http://localhost:3000 and sign in with the bootstrap admin. API docs are at http://localhost:8000/api/v1/docs.

Optional synthetic demo data (a fictional account; refuses to run in production):

```bash
scripts/seed_demo.sh
```

Windows: use WSL2 and follow the Linux steps. Native Windows works if you run the same commands from the scripts manually (`uv sync`, `uv run alembic upgrade head`, `uv run uvicorn app.main:app`, `npm ci && npm run dev`), but that path has not been verified.

Ports and other overrides: `STRATUM_BACKEND_PORT`, `STRATUM_FRONTEND_PORT`, `STRATUM_DATABASE_URL`. See [`.env.example`](.env.example).

## Configuring AI providers (optional)

STRATUM runs without any LLM. LLM-dependent steps (such as customer research) are then **recorded as skipped and never simulated**. To enable a provider, set these in `.env`:

```
STRATUM_LLM_DEFAULT_PROVIDER=anthropic      # or openai | azure_openai | gemini | bedrock | openai_compatible
ANTHROPIC_API_KEY=...                       # the provider's credential (never commit it)
STRATUM_LLM_ALLOW_CONFIDENTIAL=false        # set true only if your data-handling policy approves sending account data
STRATUM_LLM_RUN_BUDGET_USD=2.0
```

Administration → Integrations shows each provider as not configured, credentials present or default, with masked credentials and a **Test** button.

### Azure VM (same host and Cognitive Services as SEAL)

STRATUM can be pulled onto `rapid-build-dev-server` the same way as SEAL. SEAL already publishes UI port **3000**, so STRATUM uses **3010**. Docker is not required.

```bash
git clone https://github.com/saurabhdsh/STRATUM.git
cd STRATUM
bash scripts/setup_azure.sh
# paste the same OPENAI_API_KEY SEAL uses into .env
bash scripts/test_azure_llm.sh
bash scripts/start_azure.sh
```

`setup_azure.sh` installs `uv` into `~/.local/bin` when the VM does not already have it. The setup script writes the SEAL Cognitive Services endpoint and deployment, without the key:

```
STRATUM_LLM_DEFAULT_PROVIDER=openai_compatible
OPENAI_BASE_URL=https://exxondemofdr.cognitiveservices.azure.com/openai/v1
OPENAI_MODEL=gpt-5-mini
OPENAI_API_KEY=
```

`OPENAI_MODEL` is the Azure **deployment name**. Open NSG inbound TCP **3010**. Account data is not sent to the model until `STRATUM_LLM_ALLOW_CONFIDENTIAL=true` after data-handling approval. See [DEPLOYMENT_GUIDE.md](DEPLOYMENT_GUIDE.md).

## Tests

```bash
cd backend && uv run pytest -q -rs                # backend: unit, API, DB integration, agents, regression, hardening
cd frontend && npm run build && npx playwright test   # type-check vs OpenAPI, build, end-to-end on a seeded synthetic DB
```

Live-provider smoke tests are opt-in (`STRATUM_LIVE_TESTS=1`) and are reported as skipped otherwise.

## Repository layout

```
backend/    FastAPI app (app/), Alembic migrations, tests, scripts (seed/reset/doc generation), evals
frontend/   React app (src/pages = the 11 screens), Playwright e2e (e2e/)
scripts/    setup.sh, setup_azure.sh, start_azure.sh, test_azure_llm.sh, dev.sh, start_backend.sh, start_frontend.sh, seed_demo.sh, e2e_backend.sh
*.md        architecture, data model, ontology, agents, ingestion, scoring, API, security, evaluation, deployment, limitations
```

## Documentation

[ARCHITECTURE](ARCHITECTURE.md) · [PRODUCT_REQUIREMENTS](PRODUCT_REQUIREMENTS.md) · [DATA_MODEL](DATA_MODEL.md) · [ONTOLOGY_DESIGN](ONTOLOGY_DESIGN.md) · [AGENT_ARCHITECTURE](AGENT_ARCHITECTURE.md) · [INGESTION_FRAMEWORK](INGESTION_FRAMEWORK.md) · [SCORING_ENGINE](SCORING_ENGINE.md) · [API_CONTRACTS](API_CONTRACTS.md) · [SECURITY_MODEL](SECURITY_MODEL.md) · [EVALUATION_FRAMEWORK](EVALUATION_FRAMEWORK.md) · [DEPLOYMENT_GUIDE](DEPLOYMENT_GUIDE.md) · [KNOWN_LIMITATIONS](KNOWN_LIMITATIONS.md) · [TEST_REPORT](TEST_REPORT.md) · [IMPLEMENTATION_STATUS](IMPLEMENTATION_STATUS.md)
