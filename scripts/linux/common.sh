# shellcheck shell=bash
# Shared helpers for scripts/linux/*.sh. Sourced, not executed.
# Sets: ROOT (project root), BACKEND, VENV, VENV_PY.

die() {
    printf 'error: %s\n' "$*" >&2
    exit 1
}

info() {
    printf '%s\n' "$*"
}

# scripts/linux/<this file> -> project root is two levels up.
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd -P)"
BACKEND="$ROOT/backend"
VENV="$BACKEND/.venv"
VENV_PY="$VENV/bin/python"
export ROOT BACKEND VENV VENV_PY

require_venv() {
    [[ -x "$VENV_PY" ]] || die "Python venv not found at $VENV_PY - run scripts/linux/setup.sh first."
}

# Ask the application where its data lives (honours .env and ORECHAIN_* variables).
app_setting() {
    (cd "$BACKEND" && "$VENV_PY" -c \
        "from orechain.core.config import get_settings as g; print(getattr(g(), '$1'))")
}

# Print the header comment of the calling script (its --help text).
usage() {
    awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"
}
