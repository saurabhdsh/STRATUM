#!/usr/bin/env bash
# Start the API (and in-process background worker unless STRATUM_RUN_WORKER=false). Applies pending migrations first.
set -euo pipefail
cd "$(dirname "$0")/../backend"
uv run alembic upgrade head
exec uv run uvicorn app.main:app --host "${STRATUM_BACKEND_HOST:-127.0.0.1}" --port "${STRATUM_BACKEND_PORT:-8000}" ${STRATUM_UVICORN_ARGS:-}
