#!/usr/bin/env bash
# Start the API (and in-process background worker unless STRATUM_RUN_WORKER=false). Applies pending migrations first.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck source=_python.sh
source "$ROOT/scripts/_python.sh"
stratum_run alembic upgrade head
stratum_run --exec uvicorn app.main:app --host "${STRATUM_BACKEND_HOST:-127.0.0.1}" --port "${STRATUM_BACKEND_PORT:-8000}" ${STRATUM_UVICORN_ARGS:-}
