# Shared backend Python runner: prefers `uv`, falls back to a local venv + pip (no brew required).
# shellcheck shell=bash
STRATUM_BACKEND="$(cd "$(dirname "${BASH_SOURCE[0]}")/../backend" && pwd)"
STRATUM_VENV="${STRATUM_BACKEND}/.venv"

stratum_have_uv() {
  if command -v uv >/dev/null 2>&1; then
    return 0
  fi
  local candidate
  for candidate in "${HOME}/.local/bin/uv" "${HOME}/.cargo/bin/uv"; do
    if [ -x "$candidate" ]; then
      export PATH="$(dirname "$candidate"):$PATH"
      return 0
    fi
  done
  return 1
}

stratum_ensure_uv() {
  if stratum_have_uv; then
    return 0
  fi
  if ! command -v curl >/dev/null 2>&1; then
    echo "curl is required to install uv" >&2
    return 1
  fi
  echo "uv not found — installing it to ~/.local/bin"
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="${HOME}/.local/bin:${PATH}"
  stratum_have_uv || { echo "uv install finished but uv is still not on PATH" >&2; return 1; }
}

stratum_base_python() {
  for c in python3.12 python3; do
    if command -v "$c" >/dev/null 2>&1; then echo "$c"; return 0; fi
  done
  echo "python3 not found (need Python 3.12). Install from https://www.python.org/downloads/" >&2
  return 1
}

stratum_check_python_version() {
  local py="$1"
  "$py" - <<'PY'
import sys
maj, minor = sys.version_info[:2]
if (maj, minor) != (3, 12):
    raise SystemExit(f"Python 3.12 required (found {maj}.{minor}). Install 3.12 from https://www.python.org/downloads/")
PY
}

# Install backend deps: uv sync if available, else pip into backend/.venv
stratum_install_backend() {
  if stratum_have_uv; then
    (cd "$STRATUM_BACKEND" && uv sync --group dev)
    return
  fi
  local py
  py="$(stratum_base_python)" || return 1
  stratum_check_python_version "$py" || return 1
  echo "uv not found — using pip + venv at backend/.venv (no brew / uv required)"
  if [ ! -x "${STRATUM_VENV}/bin/python" ]; then
    "$py" -m venv "$STRATUM_VENV"
  fi
  "${STRATUM_VENV}/bin/python" -m pip install -U pip setuptools wheel
  (cd "$STRATUM_BACKEND" && "${STRATUM_VENV}/bin/python" - <<'PY'
from pathlib import Path
import re, subprocess, sys
raw = Path("pyproject.toml").read_text()
m = re.search(r"dependencies\s*=\s*\[(.*?)\]", raw, re.S)
if not m:
    sys.exit("Could not parse dependencies from pyproject.toml")
deps = re.findall(r'"([^"]+)"', m.group(1))
dev = []
m2 = re.search(r"\[dependency-groups\]\s*dev\s*=\s*\[(.*?)\]", raw, re.S)
if m2:
    dev = re.findall(r'"([^"]+)"', m2.group(1))
pkgs = deps + dev
print(f"Installing {len(pkgs)} packages via pip…")
subprocess.check_call([sys.executable, "-m", "pip", "install", *pkgs])
PY
)
}

# Run a backend command with the right env.
#   stratum_run alembic upgrade head
#   stratum_run python scripts/seed_demo.py --yes
#   stratum_run uvicorn app.main:app --host 127.0.0.1 --port 8000
# Pass --exec as first arg to replace the current process (for long-running servers).
stratum_run() {
  local do_exec=0
  if [ "${1:-}" = "--exec" ]; then do_exec=1; shift; fi
  if stratum_have_uv; then
    if [ "$do_exec" -eq 1 ]; then
      cd "$STRATUM_BACKEND" && exec uv run "$@"
    fi
    (cd "$STRATUM_BACKEND" && uv run "$@")
  else
    if [ ! -x "${STRATUM_VENV}/bin/python" ]; then
      echo "backend/.venv missing — run scripts/setup.sh first" >&2
      return 1
    fi
    if [ "$do_exec" -eq 1 ]; then
      cd "$STRATUM_BACKEND" && PATH="${STRATUM_VENV}/bin:$PATH" exec "$@"
    fi
    (cd "$STRATUM_BACKEND" && PATH="${STRATUM_VENV}/bin:$PATH" "$@")
  fi
}
