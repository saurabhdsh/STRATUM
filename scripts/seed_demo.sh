#!/usr/bin/env bash
# Create the clearly labeled SYNTHETIC demo account (refuses in production; requires explicit confirmation).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck source=_python.sh
source "$ROOT/scripts/_python.sh"
read -r -p "Create SYNTHETIC demo data in ${STRATUM_DATABASE_URL:-the configured database}? [y/N] " a
[ "$a" = "y" ] || [ "$a" = "Y" ] || { echo "Aborted."; exit 1; }
stratum_run --exec python scripts/seed_demo.py --yes "$@"
