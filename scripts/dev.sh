#!/usr/bin/env bash
# Unified local dev runner: backend (FastAPI + worker) and frontend (Vite) together. Ctrl+C stops both.
# Ports: STRATUM_BACKEND_PORT (default 8000), STRATUM_FRONTEND_PORT (default 3000).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export STRATUM_BACKEND_PORT="${STRATUM_BACKEND_PORT:-8000}" STRATUM_FRONTEND_PORT="${STRATUM_FRONTEND_PORT:-3000}"
"$ROOT/scripts/start_backend.sh" & BE=$!
(cd "$ROOT/frontend" && npm run dev) & FE=$!
trap 'trap - INT TERM EXIT; kill 0 2>/dev/null' INT TERM EXIT
echo "Backend  http://localhost:$STRATUM_BACKEND_PORT/api/v1/docs"
echo "Frontend http://localhost:$STRATUM_FRONTEND_PORT"
wait
