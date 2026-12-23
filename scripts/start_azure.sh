#!/usr/bin/env bash
# Start STRATUM on the Azure VM. UI binds 0.0.0.0 so the public IP can reach it.
# Defaults avoid SEAL's port 3000: frontend 3010, backend 8010 (API stays on localhost; Vite proxies /api).
# Processes are detached so closing the SSH session does not stop the app.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export PATH="${HOME}/.local/bin:${PATH}"
export STRATUM_BACKEND_HOST="${STRATUM_BACKEND_HOST:-127.0.0.1}"
export STRATUM_BACKEND_PORT="${STRATUM_BACKEND_PORT:-8010}"
export STRATUM_FRONTEND_HOST="${STRATUM_FRONTEND_HOST:-0.0.0.0}"
export STRATUM_FRONTEND_PORT="${STRATUM_FRONTEND_PORT:-3010}"

mkdir -p "$ROOT/backend/var"
echo "=== Starting STRATUM AI on Azure ==="
echo "Revision: $(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || echo unknown)"
echo "Backend port ${STRATUM_BACKEND_PORT}, frontend port ${STRATUM_FRONTEND_PORT}"

stop_pidfile() {
  local file="$1"
  if [ -f "$file" ]; then
    local pid
    pid="$(cat "$file" || true)"
    if [ -n "${pid}" ] && kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null || true
      sleep 1
      kill -9 "$pid" 2>/dev/null || true
    fi
    rm -f "$file"
  fi
}

stop_pidfile "$ROOT/backend/var/azure-backend.pid"
stop_pidfile "$ROOT/backend/var/azure-frontend.pid"

if [ -f "$ROOT/.env" ]; then
  db_url="$(grep -E '^STRATUM_DATABASE_URL=' "$ROOT/.env" | head -1 | cut -d= -f2- || true)"
  if [ -n "$db_url" ]; then
    export STRATUM_DATABASE_URL="$db_url"
    export STRATUM_ALEMBIC_URL="$db_url"
    echo "Database $(printf '%s' "$db_url" | sed -E 's#://([^:/]+):[^@]*@#://\1:***@#')"
  else
    echo "STRATUM_DATABASE_URL is missing from .env — re-run bash scripts/setup_azure.sh" >&2
    exit 1
  fi
fi

echo "Starting backend..."
nohup "$ROOT/scripts/start_backend.sh" >>"$ROOT/backend/var/azure-backend.log" 2>&1 &
echo $! > "$ROOT/backend/var/azure-backend.pid"
echo "Starting frontend..."
nohup bash -c "cd \"$ROOT/frontend\" && npm run dev -- --host \"$STRATUM_FRONTEND_HOST\" --port \"$STRATUM_FRONTEND_PORT\" --strictPort" \
  >>"$ROOT/backend/var/azure-frontend.log" 2>&1 &
echo $! > "$ROOT/backend/var/azure-frontend.pid"

ok_backend=0
ok_frontend=0
for i in $(seq 1 30); do
  if curl -fsS --max-time 2 "http://127.0.0.1:${STRATUM_BACKEND_PORT}/api/v1/health" >/dev/null 2>&1; then
    ok_backend=1
  fi
  if curl -fsS --max-time 2 "http://127.0.0.1:${STRATUM_FRONTEND_PORT}" >/dev/null 2>&1; then
    ok_frontend=1
  fi
  echo "  wait ${i}/30  backend=$([ "$ok_backend" -eq 1 ] && echo up || echo down)  frontend=$([ "$ok_frontend" -eq 1 ] && echo up || echo down)"
  if [ "$ok_backend" -eq 1 ] && [ "$ok_frontend" -eq 1 ]; then
    break
  fi
  sleep 1
done

echo "Backend  http://127.0.0.1:${STRATUM_BACKEND_PORT}/api/v1/health  ($([ "$ok_backend" -eq 1 ] && echo up || echo DOWN))"
echo "Frontend http://0.0.0.0:${STRATUM_FRONTEND_PORT}  ($([ "$ok_frontend" -eq 1 ] && echo up || echo DOWN))"
echo "Open     http://${AZURE_PUBLIC_IP:-20.127.186.132}:${STRATUM_FRONTEND_PORT}"
echo "Logs:    backend/var/azure-backend.log  backend/var/azure-frontend.log"
echo "Stop:    kill \$(cat backend/var/azure-backend.pid) \$(cat backend/var/azure-frontend.pid)"

if [ "$ok_backend" -ne 1 ] || [ "$ok_frontend" -ne 1 ]; then
  echo "STRATUM did not become ready. Last log lines:" >&2
  echo "----- backend -----" >&2
  tail -n 40 "$ROOT/backend/var/azure-backend.log" >&2 || true
  echo "----- frontend -----" >&2
  tail -n 40 "$ROOT/backend/var/azure-frontend.log" >&2 || true
  exit 1
fi
