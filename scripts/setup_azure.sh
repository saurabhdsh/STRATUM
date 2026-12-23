#!/usr/bin/env bash
# First-boot helper for STRATUM AI on the same Azure VM as SEAL (rapid-build-dev-server).
# Does not print or commit API keys. Paste OPENAI_API_KEY into .env yourself — the same key SEAL uses.
# Local STRATUM development stays Docker-free. This Azure path also runs without Docker so it can share the VM with SEAL.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

AZURE_IP="${AZURE_PUBLIC_IP:-20.127.186.132}"
APP_PORT="${STRATUM_FRONTEND_PORT:-3010}"
API_PORT="${STRATUM_BACKEND_PORT:-8010}"
COGNITIVE_BASE="${OPENAI_BASE_URL:-https://exxondemofdr.cognitiveservices.azure.com/openai/v1}"
COGNITIVE_MODEL="${OPENAI_MODEL:-gpt-5-mini}"

echo "=== STRATUM AI — Azure setup ==="
echo "Target UI: http://${AZURE_IP}:${APP_PORT}"
echo "SEAL already uses port 3000 on this VM; STRATUM defaults to ${APP_PORT} / API ${API_PORT}."

export PATH="${HOME}/.local/bin:${PATH}"

if command -v apt-get >/dev/null 2>&1; then
  missing=()
  command -v python3.12 >/dev/null 2>&1 || missing+=(python3.12)
  # Ubuntu ships python3.12 separately from venv/ensurepip; install these even when python3.12 already exists.
  missing+=(python3.12-venv python3-pip python3-venv)
  command -v psql >/dev/null 2>&1 || missing+=(postgresql postgresql-contrib)
  command -v npm >/dev/null 2>&1 || missing+=(nodejs npm)
  command -v curl >/dev/null 2>&1 || missing+=(curl ca-certificates)
  echo "Installing: ${missing[*]}"
  sudo apt-get update -y
  sudo DEBIAN_FRONTEND=noninteractive apt-get install -y "${missing[@]}" openssl curl ca-certificates
  if ! sudo -u postgres psql -tAc "SELECT 1 FROM pg_available_extensions WHERE name='vector'" 2>/dev/null | grep -q 1; then
    echo "Installing pgvector..."
    sudo DEBIAN_FRONTEND=noninteractive apt-get install -y postgresql-16-pgvector || \
      sudo DEBIAN_FRONTEND=noninteractive apt-get install -y postgresql-pgvector || true
  fi
fi

# shellcheck source=_python.sh
source "$ROOT/scripts/_python.sh"
# shellcheck source=_postgres.sh
source "$ROOT/scripts/_postgres.sh"

stratum_ensure_uv || echo "uv install failed — setup will use the pip + venv fallback"

if ! command -v psql >/dev/null 2>&1; then
  echo "PostgreSQL client tools are required. On Ubuntu: sudo apt-get install -y postgresql postgresql-contrib postgresql-16-pgvector" >&2
  exit 1
fi

echo "STRATUM revision: $(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || echo unknown)"

EXISTING_DB_URL=""
if [ -f "$ROOT/.env" ]; then
  EXISTING_DB_URL="$(grep -E '^STRATUM_DATABASE_URL=' "$ROOT/.env" | head -1 | cut -d= -f2- || true)"
fi
DB_PASS="${STRATUM_DB_PASSWORD:-}"
if [ -z "$DB_PASS" ] && [[ "$EXISTING_DB_URL" =~ postgresql\+psycopg://stratum:([^@]+)@ ]]; then
  DB_PASS="${BASH_REMATCH[1]}"
fi
if [ -z "$DB_PASS" ]; then
  DB_PASS="$(openssl rand -hex 16)"
fi

PGPORT_DETECTED="${STRATUM_PGPORT:-5432}"
if command -v sudo >/dev/null 2>&1 && id postgres >/dev/null 2>&1; then
  sudo systemctl enable --now postgresql >/dev/null 2>&1 || sudo service postgresql start >/dev/null 2>&1 || true
  if command -v pg_lsclusters >/dev/null 2>&1; then
    online_port="$(pg_lsclusters -h 2>/dev/null | awk '$4 == "online" { print $3; exit }')"
    if [ -n "${online_port}" ]; then
      PGPORT_DETECTED="$online_port"
    fi
  fi
  echo "Using host PostgreSQL on port ${PGPORT_DETECTED}"
  # Always reset the role password so a re-run recovers from a mismatched .env / Postgres pair.
  sudo -u postgres psql -p "$PGPORT_DETECTED" -v ON_ERROR_STOP=1 <<SQL
DO \$\$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'stratum') THEN
    CREATE ROLE stratum LOGIN PASSWORD '${DB_PASS}';
  ELSE
    ALTER ROLE stratum LOGIN PASSWORD '${DB_PASS}';
  END IF;
END
\$\$;
SELECT 'CREATE DATABASE stratum OWNER stratum' WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'stratum')\gexec
SELECT 'CREATE DATABASE stratum_test OWNER stratum' WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'stratum_test')\gexec
ALTER DATABASE stratum OWNER TO stratum;
ALTER DATABASE stratum_test OWNER TO stratum;
SQL
  sudo -u postgres psql -p "$PGPORT_DETECTED" -d stratum -c "CREATE EXTENSION IF NOT EXISTS vector;"
  sudo -u postgres psql -p "$PGPORT_DETECTED" -d stratum_test -c "CREATE EXTENSION IF NOT EXISTS vector;"
  DB_URL="postgresql+psycopg://stratum:${DB_PASS}@127.0.0.1:${PGPORT_DETECTED}/stratum"
  if ! PGPASSWORD="$DB_PASS" psql -h 127.0.0.1 -p "$PGPORT_DETECTED" -U stratum -d stratum -c "SELECT 1" >/dev/null; then
    echo "TCP login as stratum failed on 127.0.0.1:${PGPORT_DETECTED}." >&2
    echo "Listener on that port and local clusters:" >&2
    sudo ss -lntp 2>/dev/null | grep -E ":${PGPORT_DETECTED}\\b" || true
    pg_lsclusters || true
    echo "Fix the listener or set STRATUM_PGPORT to the host cluster port, then re-run bash scripts/setup_azure.sh" >&2
    exit 1
  fi
  echo "Postgres login as stratum succeeded"
else
  stratum_require_psql
  DB_URL="${STRATUM_DATABASE_URL:-postgresql+psycopg://localhost:5432/stratum}"
  stratum_ensure_databases "$DB_URL"
fi

if [ ! -f "$ROOT/.env" ]; then
  cp "$ROOT/.env.example" "$ROOT/.env"
fi

JWT_SECRET="$(grep -E '^STRATUM_JWT_SECRET=' "$ROOT/.env" | head -1 | cut -d= -f2- || true)"
if [ -z "$JWT_SECRET" ]; then
  JWT_SECRET="$(openssl rand -hex 32)"
fi
ADMIN_EMAIL="${STRATUM_BOOTSTRAP_ADMIN_EMAIL:-$(grep -E '^STRATUM_BOOTSTRAP_ADMIN_EMAIL=' "$ROOT/.env" | head -1 | cut -d= -f2- || true)}"
ADMIN_EMAIL="${ADMIN_EMAIL:-admin@stratum.local}"
ADMIN_PASS="${STRATUM_BOOTSTRAP_ADMIN_PASSWORD:-$(grep -E '^STRATUM_BOOTSTRAP_ADMIN_PASSWORD=' "$ROOT/.env" | head -1 | cut -d= -f2- || true)}"
if [ -z "$ADMIN_PASS" ]; then
  ADMIN_PASS="Stratum-$(openssl rand -hex 8)"
fi

upsert_env() {
  local key="$1" val="$2"
  if grep -qE "^${key}=" "$ROOT/.env"; then
    # Keep an existing non-empty secret; always refresh non-secret Azure wiring when empty.
    local current
    current="$(grep -E "^${key}=" "$ROOT/.env" | head -1 | cut -d= -f2-)"
    if [ -n "$current" ] && [ "$key" != "OPENAI_BASE_URL" ] && [ "$key" != "OPENAI_MODEL" ] && [ "$key" != "STRATUM_LLM_DEFAULT_PROVIDER" ] && [ "$key" != "STRATUM_DATABASE_URL" ] && [ "$key" != "STRATUM_CORS_ORIGINS" ] && [ "$key" != "STRATUM_ENVIRONMENT" ]; then
      return
    fi
  fi
  if grep -qE "^# ${key}=" "$ROOT/.env" || grep -qE "^${key}=" "$ROOT/.env"; then
    sed -i.bak "s|^# \\{0,1\\}${key}=.*|${key}=${val}|" "$ROOT/.env"
    rm -f "$ROOT/.env.bak"
  else
    printf '\n%s=%s\n' "$key" "$val" >> "$ROOT/.env"
  fi
}

upsert_env STRATUM_ENVIRONMENT development
upsert_env STRATUM_DATABASE_URL "$DB_URL"
upsert_env STRATUM_JWT_SECRET "$JWT_SECRET"
upsert_env STRATUM_BOOTSTRAP_ADMIN_EMAIL "$ADMIN_EMAIL"
upsert_env STRATUM_BOOTSTRAP_ADMIN_PASSWORD "$ADMIN_PASS"
upsert_env STRATUM_CORS_ORIGINS "[\"http://${AZURE_IP}:${APP_PORT}\",\"http://localhost:${APP_PORT}\",\"http://127.0.0.1:${APP_PORT}\"]"
upsert_env STRATUM_LLM_DEFAULT_PROVIDER openai_compatible
upsert_env OPENAI_BASE_URL "$COGNITIVE_BASE"
upsert_env OPENAI_MODEL "$COGNITIVE_MODEL"
upsert_env STRATUM_LLM_ECONOMICAL_MODEL "$COGNITIVE_MODEL"
upsert_env STRATUM_LLM_STRONG_MODEL "$COGNITIVE_MODEL"
upsert_env STRATUM_LLM_ALLOW_CONFIDENTIAL false
if ! grep -qE '^OPENAI_API_KEY=' "$ROOT/.env"; then
  printf '\n# Same Azure Cognitive Services key as SEAL. Never commit it.\nOPENAI_API_KEY=\n' >> "$ROOT/.env"
fi
chmod 600 "$ROOT/.env"

echo "== backend dependencies"
stratum_install_backend
echo "== migrations"
STRATUM_ALEMBIC_URL="$DB_URL" STRATUM_DATABASE_URL="$DB_URL" stratum_run alembic upgrade head
echo "== frontend dependencies"
(cd "$ROOT/frontend" && npm ci)

echo ""
echo "============================================"
echo "  STRATUM AI on Azure"
echo "  URL:      http://${AZURE_IP}:${APP_PORT}"
echo "  Login:    ${ADMIN_EMAIL}"
echo "  Password: ${ADMIN_PASS}"
echo "  NSG:      open inbound TCP ${APP_PORT} on rapid-build-dev-server-nsg"
echo "  Paste the same Cognitive Services key SEAL uses:"
echo "    nano .env    # OPENAI_API_KEY="
echo "  Then prove the key: bash scripts/test_azure_llm.sh"
echo "  Confidential account data stays blocked until STRATUM_LLM_ALLOW_CONFIDENTIAL=true"
echo "============================================"
echo ""
echo "Starting STRATUM now..."
bash "$ROOT/scripts/start_azure.sh"
