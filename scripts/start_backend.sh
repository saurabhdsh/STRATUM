#!/usr/bin/env bash
# Start the API (and in-process background worker unless STRATUM_RUN_WORKER=false). Applies pending migrations first.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck source=_python.sh
source "$ROOT/scripts/_python.sh"

# Load the passworded DATABASE_URL written by setup_azure.sh. Do not source the whole .env:
# CORS values are JSON and must not be interpreted by bash.
if [ -z "${STRATUM_DATABASE_URL:-}" ] && [ -f "$ROOT/.env" ]; then
  STRATUM_DATABASE_URL="$(grep -E '^STRATUM_DATABASE_URL=' "$ROOT/.env" | head -1 | cut -d= -f2- || true)"
  export STRATUM_DATABASE_URL
fi
if [ -n "${STRATUM_DATABASE_URL:-}" ]; then
  export STRATUM_ALEMBIC_URL="${STRATUM_ALEMBIC_URL:-$STRATUM_DATABASE_URL}"
  echo "Using database $(printf '%s' "$STRATUM_DATABASE_URL" | sed -E 's#://([^:/]+):[^@]*@#://\1:***@#')"
fi

stratum_run alembic upgrade head
stratum_run --exec uvicorn app.main:app --host "${STRATUM_BACKEND_HOST:-127.0.0.1}" --port "${STRATUM_BACKEND_PORT:-8000}" ${STRATUM_UVICORN_ARGS:-}
