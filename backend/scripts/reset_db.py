"""Drop and recreate a NON-PRODUCTION STRATUM database, then migrate to head.

Destructive. Guards:
  * refuses when STRATUM_ENVIRONMENT=production
  * the target database name must end with _dev, _e2e, _test or _demo (or be passed with --allow-name)
  * requires --yes

Usage: uv run python scripts/reset_db.py --database-url postgresql+psycopg://localhost:5432/stratum_e2e --yes
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

import psycopg
from sqlalchemy.engine import make_url

BACKEND = Path(__file__).resolve().parents[1]
SAFE_SUFFIXES = ("_dev", "_e2e", "_test", "_demo")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--database-url", required=True)
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--allow-name", help="explicitly allow this database name even without a safe suffix")
    a = ap.parse_args()
    if os.environ.get("STRATUM_ENVIRONMENT", "development") == "production":
        print("Refusing: STRATUM_ENVIRONMENT=production", file=sys.stderr)
        return 2
    url = make_url(a.database_url)
    name = url.database or ""
    if not (name.endswith(SAFE_SUFFIXES) or name == a.allow_name):
        print(f"Refusing to reset '{name}': name must end with one of {SAFE_SUFFIXES} or be passed via --allow-name", file=sys.stderr)
        return 2
    if not a.yes:
        print(f"This will DROP database '{name}'. Re-run with --yes.", file=sys.stderr)
        return 2
    admin = url.set(drivername="postgresql", database="postgres").render_as_string(hide_password=False)
    with psycopg.connect(admin, autocommit=True) as conn:
        conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        conn.execute(f'CREATE DATABASE "{name}"')
    env = {**os.environ, "STRATUM_ALEMBIC_URL": a.database_url}
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, env=env, check=True)
    print(f"Reset and migrated {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
