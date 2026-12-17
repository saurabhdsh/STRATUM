# Locate psql/createdb without Homebrew. Prefers PATH, then Postgres.app / EDB installers.
# shellcheck shell=bash

stratum_find_pg_bin() {
  if command -v psql >/dev/null 2>&1 && command -v createdb >/dev/null 2>&1; then
    return 0
  fi
  local candidates=(
    "/Applications/Postgres.app/Contents/Versions/latest/bin"
    "/Applications/Postgres.app/Contents/Versions/16/bin"
    "/Applications/Postgres.app/Contents/Versions/17/bin"
    "/Applications/Postgres.app/Contents/Versions/15/bin"
    "/Library/PostgreSQL/16/bin"
    "/Library/PostgreSQL/17/bin"
    "/usr/local/pgsql/bin"
  )
  local d
  for d in "${candidates[@]}"; do
    if [ -x "$d/psql" ] && [ -x "$d/createdb" ]; then
      export PATH="$d:$PATH"
      echo "Using PostgreSQL tools from $d"
      return 0
    fi
  done
  return 1
}

stratum_require_psql() {
  if stratum_find_pg_bin; then
    return 0
  fi
  cat >&2 <<'EOF'
psql not found — PostgreSQL client tools are required.

Install WITHOUT Homebrew (pick one):
  1) Postgres.app (easiest on Mac):
       https://postgresapp.com/
       Open the app once, then click "Initialize".
       Optional: Postgres.app → Settings → "Install Command Line Tools"
       Or add to ~/.zshrc:
         export PATH="/Applications/Postgres.app/Contents/Versions/latest/bin:$PATH"

  2) EnterpriseDB installer:
       https://www.enterprisedb.com/downloads/postgres-postgresql-downloads

After install, open a NEW terminal and re-run: scripts/setup.sh

You also need the pgvector extension in each database (stratum, stratum_test):
  psql -d stratum -c "CREATE EXTENSION IF NOT EXISTS vector;"
EOF
  return 1
}

stratum_ensure_databases() {
  local db_url="$1"
  local db_name="${db_url##*/}"; db_name="${db_name%%\?*}"
  local db
  for db in "$db_name" stratum_test; do
    if psql -lqt 2>/dev/null | cut -d '|' -f1 | grep -qw "$db"; then
      echo "  database $db exists"
    else
      echo "  creating database $db"
      createdb "$db"
    fi
    # pgvector is required; ignore error if the extension package is not installed yet
    if psql -d "$db" -v ON_ERROR_STOP=1 -c "CREATE EXTENSION IF NOT EXISTS vector;" >/dev/null 2>&1; then
      echo "  pgvector ready on $db"
    else
      echo "  WARNING: could not CREATE EXTENSION vector on $db — install pgvector, then run:" >&2
      echo "    psql -d $db -c 'CREATE EXTENSION IF NOT EXISTS vector;'" >&2
    fi
  done
}
