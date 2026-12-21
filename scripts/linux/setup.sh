#!/usr/bin/env bash
# First-time setup on Linux (counterpart of scripts/setup.ps1). Safe to run again.
#
#   scripts/linux/setup.sh [--online] [--python /path/to/python3.X]
#
# - Creates backend/.venv if it is missing, with the Python the bundle was built for
#   (wheels-linux/PYTHON_VERSION: 3.12, 3.13 or 3.14), found as python3.X or python3.
# - Installs backend/requirements.lock.linux.txt from wheels-linux/ without internet
#   (pip --no-index) when that folder holds wheels; otherwise from PyPI (any of 3.12-3.14).
#   --online forces PyPI.
# - Copies .env.example to .env if there is no .env yet (mode 600).
# - Runs "db init" (migrations) and "db seed" (inserts missing reference rows only), then
#   "orechain.mapping.sync --source ime": the IME mapping rules, product spec labels and
#   headline settlement groups follow the seeds (stale seed rules removed, rules added in the
#   app kept), and trades are mapped again; then "orechain.collectors.ime_settlement" fills
#   the IME settlement of stored trades from the raw store (no network).
#   Changes nothing on a fresh install or when nothing changed.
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

SUPPORTED="3.12 3.13 3.14"
# The Python the offline wheels were built for (bundles made before this file existed: 3.12).
WANT=""
if [[ $offline -eq 1 ]]; then
    WANT="3.12"
    if [[ -f "$WHEELS/PYTHON_VERSION" ]]; then WANT="$(tr -d '[:space:]' <"$WHEELS/PYTHON_VERSION")"; fi
fi

pyver() { "$1" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null; }
supported() { [[ " $SUPPORTED " == *" $1 "* ]]; }
wrong_bundle() {
    die "this bundle is for Python $WANT, but $1 is Python $2. Use the bundle built for Python $2 (file name ...-py${2/./}-linux-x86_64.tar.gz), or install python$WANT and pass --python <path to python$WANT>."
}

# 1. venv
if [[ ! -x "$VENV_PY" ]]; then
    if [[ -z "$PYTHON" ]]; then
        if [[ -n "$WANT" ]]; then
            candidates=("python$WANT" python3)
        else
            candidates=(python3 python3.14 python3.13 python3.12)
        fi
        for c in "${candidates[@]}"; do
            command -v "$c" >/dev/null 2>&1 || continue
            v="$(pyver "$c")"
            if [[ -n "$WANT" && "$v" != "$WANT" ]]; then continue; fi
            if [[ -z "$WANT" ]] && ! supported "$v"; then continue; fi
            PYTHON="$c"; break
        done
        if [[ -z "$PYTHON" ]]; then
            if [[ -n "$WANT" ]] && command -v python3 >/dev/null 2>&1; then wrong_bundle python3 "$(pyver python3)"; fi
            die "no Python ${WANT:-3.12, 3.13 or 3.14} found. Install it (Ubuntu/Debian: apt install python3 python3-venv) or pass --python <path>."
        fi
    fi
    command -v "$PYTHON" >/dev/null 2>&1 || die "Python not found: $PYTHON"
    ver="$(pyver "$PYTHON")"
    [[ -n "$ver" ]] || die "$PYTHON does not run"
    if [[ -n "$WANT" && "$ver" != "$WANT" ]]; then wrong_bundle "$PYTHON" "$ver"; fi
    if ! supported "$ver"; then
        printf 'warning: %s is Python %s; the project is tested on %s.\n' "$PYTHON" "$ver" "$SUPPORTED" >&2
    fi
    info "creating virtual environment in $VENV ($PYTHON, Python $ver)"
    if ! "$PYTHON" -m venv "$VENV"; then
        rm -rf "$VENV"
        die "venv creation failed. On Debian/Ubuntu install the venv module: apt install python3-venv (or python$ver-venv)"
    fi
else
    info "virtual environment exists: $VENV"
fi
ver="$(pyver "$VENV_PY")"
if [[ -n "$WANT" && "$ver" != "$WANT" ]]; then
    die "backend/.venv uses Python $ver; this bundle's wheels need $WANT. Delete backend/.venv and run again (or use the bundle built for Python $ver)."
fi
if ! supported "$ver"; then
    printf 'warning: venv Python is %s; the project is tested on %s.\n' "$ver" "$SUPPORTED" >&2
fi

# 2. dependencies
export PIP_DISABLE_PIP_VERSION_CHECK=1
if [[ $offline -eq 1 ]]; then
    info "installing offline from $WHEELS ($(basename "$LOCK"))"
    "$VENV_PY" -m pip install --no-index --find-links "$WHEELS" -r "$LOCK" \
        || die "offline install failed. wheels-linux/ must match $(basename "$LOCK") and Python $ver (rebuild it with scripts/linux/build_wheels.sh --python-version $ver on a machine with internet), or run with --online."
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
"$VENV_PY" -m orechain.mapping.sync --source ime || die "mapping sync failed"
"$VENV_PY" -m orechain.collectors.ime_settlement || die "IME settlement backfill failed"

cat <<EOF

Setup done. Next steps:
  1. Create a user:   cd "$BACKEND" && .venv/bin/python -m orechain user add <name> --role editor
  2. Frontend:        frontend/dist must exist (it ships in the bundle)
  3. Web server:      scripts/linux/run_web.sh            (or the systemd units in deploy/)
  4. Scheduler:       scripts/linux/run_scheduler.sh
  5. Services:        sudo deploy/install-systemd.sh       (see README.md, "Linux server")
EOF
