#!/usr/bin/env bash
# Start STRATUM on the Azure VM. UI binds 0.0.0.0 so the public IP can reach it.
# Defaults avoid SEAL's port 3000: frontend 3010, backend 8010 (API stays on localhost; Vite proxies /api).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export PATH="${HOME}/.local/bin:${PATH}"
export STRATUM_BACKEND_HOST="${STRATUM_BACKEND_HOST:-127.0.0.1}"
export STRATUM_BACKEND_PORT="${STRATUM_BACKEND_PORT:-8010}"
export STRATUM_FRONTEND_HOST="${STRATUM_FRONTEND_HOST:-0.0.0.0}"
export STRATUM_FRONTEND_PORT="${STRATUM_FRONTEND_PORT:-3010}"

mkdir -p "$ROOT/backend/var"
"$ROOT/scripts/start_backend.sh" >>"$ROOT/backend/var/azure-backend.log" 2>&1 &
echo $! > "$ROOT/backend/var/azure-backend.pid"
(cd "$ROOT/frontend" && npm run dev) >>"$ROOT/backend/var/azure-frontend.log" 2>&1 &
echo $! > "$ROOT/backend/var/azure-frontend.pid"

echo "Backend  http://127.0.0.1:${STRATUM_BACKEND_PORT}/api/v1/health"
echo "Frontend http://0.0.0.0:${STRATUM_FRONTEND_PORT}"
echo "Open     http://${AZURE_PUBLIC_IP:-20.127.186.132}:${STRATUM_FRONTEND_PORT}"
echo "Logs:    backend/var/azure-backend.log  backend/var/azure-frontend.log"
echo "Stop:    kill \$(cat backend/var/azure-backend.pid) \$(cat backend/var/azure-frontend.pid)"
wait
