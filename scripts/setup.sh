#!/usr/bin/env bash
# One-time local setup (macOS/Linux, no Docker). Idempotent.
# Requires: PostgreSQL 16+ with the pgvector extension available, Python 3.12 + uv, Node 20+.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DB_URL="${STRATUM_DATABASE_URL:-postgresql+psycopg://localhost:5432/stratum}"
DB_NAME="${DB_URL##*/}"; DB_NAME="${DB_NAME%%\?*}"

command -v uv >/dev/null || { echo "uv not found: https://docs.astral.sh/uv/getting-started/installation/"; exit 1; }
command -v npm >/dev/null || { echo "Node.js/npm not found (need Node 20+)"; exit 1; }
command -v psql >/dev/null || { echo "psql not found: install PostgreSQL 16+ and pgvector"; exit 1; }

[ -f "$ROOT/.env" ] || { cp "$ROOT/.env.example" "$ROOT/.env"; echo "Created .env from .env.example. Review it (JWT secret, bootstrap admin)."; }

echo "== backend dependencies"; (cd "$ROOT/backend" && uv sync)
echo "== databases"
for db in "$DB_NAME" stratum_test; do
  psql -lqt | cut -d '|' -f1 | grep -qw "$db" || createdb "$db"
done
echo "== migrations"; (cd "$ROOT/backend" && STRATUM_ALEMBIC_URL="$DB_URL" uv run alembic upgrade head)
echo "== frontend dependencies"; (cd "$ROOT/frontend" && npm ci)
echo "Setup complete. Start everything with: scripts/dev.sh"
