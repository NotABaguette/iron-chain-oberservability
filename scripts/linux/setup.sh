#!/usr/bin/env bash
# First-time setup on Linux (counterpart of scripts/setup.ps1). Safe to run again.
#
#   scripts/linux/setup.sh [--online] [--python /path/to/python3.12]
#
# - Creates backend/.venv with Python 3.12 if it is missing.
# - Installs backend/requirements.lock.linux.txt from wheels-linux/ without internet
#   (pip --no-index) when that folder holds wheels; otherwise from PyPI.
#   --online forces PyPI.
# - Copies .env.example to .env if there is no .env yet (mode 600).
# - Runs "db init" (migrations) and "db seed" (inserts missing reference rows only).
#
# Run it as the user that will run the service (e.g. sudo -u orechain ...), so that
# .env, backend/.venv and data/ are owned by that user.
set -euo pipefail
# shellcheck source=scripts/linux/common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

ONLINE=0
PYTHON="${PYTHON:-}"
while [[ $# -gt 0 ]]; do
    case "$1" in
        --online) ONLINE=1 ;;
        --python) [[ $# -ge 2 ]] || die "--python needs a value"; PYTHON="$2"; shift ;;
        --python=*) PYTHON="${1#*=}" ;;
        -h|--help) usage; exit 0 ;;
        *) die "unknown option: $1 (see --help)" ;;
    esac
    shift
done

WHEELS="$ROOT/wheels-linux"
LOCK="$BACKEND/requirements.lock.linux.txt"
[[ -f "$LOCK" ]] || LOCK="$BACKEND/requirements.txt"
[[ -f "$LOCK" ]] || die "no requirements file found in $BACKEND"

have_wheels=0
if [[ -d "$WHEELS" ]] && compgen -G "$WHEELS/*.whl" >/dev/null; then
    have_wheels=1
fi
offline=0
if [[ $have_wheels -eq 1 && $ONLINE -eq 0 ]]; then offline=1; fi

# 1. venv
if [[ ! -x "$VENV_PY" ]]; then
    if [[ -z "$PYTHON" ]]; then
        if command -v python3.12 >/dev/null 2>&1; then
            PYTHON=python3.12
        elif command -v python3 >/dev/null 2>&1; then
            PYTHON=python3
        else
            die "Python 3.12 not found. Install it (e.g. 'apt install python3.12 python3.12-venv' on Ubuntu 24.04, 'dnf install python3.12' on RHEL/Rocky/Alma 8-9) or pass --python <path>."
        fi
    fi
    command -v "$PYTHON" >/dev/null 2>&1 || die "Python not found: $PYTHON"
    ver="$("$PYTHON" -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
    if [[ "$ver" != "3.12" ]]; then
        if [[ $offline -eq 1 ]]; then
            die "$PYTHON is Python $ver; wheels-linux/ is built for CPython 3.12 only. Install python3.12 or pass --python <path to python3.12>."
        fi
        printf 'warning: %s is Python %s; the project is tested on 3.12.\n' "$PYTHON" "$ver" >&2
    fi
    info "creating virtual environment in $VENV ($PYTHON, Python $ver)"
    if ! "$PYTHON" -m venv "$VENV"; then
        rm -rf "$VENV"
        die "venv creation failed. On Debian/Ubuntu install the venv module: apt install python3.12-venv"
    fi
else
    info "virtual environment exists: $VENV"
fi
ver="$("$VENV_PY" -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
if [[ "$ver" != "3.12" ]]; then
    if [[ $offline -eq 1 ]]; then
        die "backend/.venv uses Python $ver; wheels-linux/ needs 3.12. Delete backend/.venv and run again with --python <python3.12>."
    fi
    printf 'warning: venv Python is %s; the project is tested on 3.12.\n' "$ver" >&2
fi

# 2. dependencies
export PIP_DISABLE_PIP_VERSION_CHECK=1
if [[ $offline -eq 1 ]]; then
    info "installing offline from $WHEELS ($(basename "$LOCK"))"
    "$VENV_PY" -m pip install --no-index --find-links "$WHEELS" -r "$LOCK" \
        || die "offline install failed. wheels-linux/ must match $(basename "$LOCK") (rebuild it with scripts/linux/build_wheels.sh on a machine with internet), or run with --online."
else
    if [[ $have_wheels -eq 0 ]]; then info "wheels-linux/ is missing or empty"; fi
    info "installing from PyPI ($(basename "$LOCK"))"
    "$VENV_PY" -m pip install -r "$LOCK" \
        || die "online install failed (no access to PyPI? copy a wheels-linux/ folder here and run again without --online)."
fi
# Pre-compile the application so the service never needs to write __pycache__.
"$VENV_PY" -m compileall -q "$BACKEND/orechain" "$BACKEND/alembic" >/dev/null || true

# 3. .env
if [[ ! -f "$ROOT/.env" ]]; then
    [[ -f "$ROOT/.env.example" ]] || die ".env.example missing in $ROOT"
    (umask 077 && cp "$ROOT/.env.example" "$ROOT/.env")
    info "created .env from .env.example - review it"
fi

# 4. database
cd "$BACKEND"
"$VENV_PY" -m orechain db init || die "db init failed"
"$VENV_PY" -m orechain db seed || die "db seed failed"

cat <<EOF

Setup done. Next steps:
  1. Create a user:   cd "$BACKEND" && .venv/bin/python -m orechain user add <name> --role editor
  2. Frontend:        frontend/dist must exist (it ships in the bundle)
  3. Web server:      scripts/linux/run_web.sh            (or the systemd units in deploy/)
  4. Scheduler:       scripts/linux/run_scheduler.sh
  5. Services:        sudo deploy/install-systemd.sh       (see README.md, "Linux server")
EOF
