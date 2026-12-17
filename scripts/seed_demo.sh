#!/usr/bin/env bash
# Create the clearly labeled SYNTHETIC demo account (refuses in production; requires explicit confirmation).
set -euo pipefail
cd "$(dirname "$0")/../backend"
read -r -p "Create SYNTHETIC demo data in ${STRATUM_DATABASE_URL:-the configured database}? [y/N] " a
[ "$a" = "y" ] || [ "$a" = "Y" ] || { echo "Aborted."; exit 1; }
exec uv run python scripts/seed_demo.py --yes "$@"
