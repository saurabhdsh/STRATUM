#!/usr/bin/env bash
# Starts an isolated backend for Playwright: resets the *_e2e database, seeds SYNTHETIC demo data, serves on $E2E_BACKEND_PORT.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck source=_python.sh
source "$ROOT/scripts/_python.sh"
export STRATUM_ENVIRONMENT=development
export STRATUM_DATABASE_URL="${STRATUM_E2E_DATABASE_URL:-postgresql+psycopg://localhost:5432/stratum_e2e}"
export STRATUM_BOOTSTRAP_ADMIN_EMAIL=admin@example.com
export STRATUM_BOOTSTRAP_ADMIN_PASSWORD='E2e-Synthetic-Passw0rd!'
export STRATUM_DEMO_USER_PASSWORD='E2e-Synthetic-Passw0rd!'
export STRATUM_LLM_DEFAULT_PROVIDER=""   # e2e never calls a live model
export STRATUM_RUN_WORKER=true
stratum_run python scripts/reset_db.py --database-url "$STRATUM_DATABASE_URL" --yes
stratum_run python scripts/seed_demo.py --yes --extra-user viewer@example.com:viewer:read:no >/dev/null
stratum_run --exec uvicorn app.main:app --host 127.0.0.1 --port "${E2E_BACKEND_PORT:-8010}" >>"${E2E_BACKEND_LOG:-/dev/null}" 2>&1
