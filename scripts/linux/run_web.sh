#!/usr/bin/env bash
# Start the web server (FastAPI + built frontend) in the foreground.
# Settings come from <root>/.env (ORECHAIN_HOST / ORECHAIN_PORT; defaults 127.0.0.1:8000).
#
#   scripts/linux/run_web.sh [--host H] [--port P] [--dev] [--log-to-file]
#
#   --host H        address to listen on (0.0.0.0 = all interfaces)
#   --port P        port
#   --dev           development only: no login (ORECHAIN_DEV_NO_AUTH=1); forces 127.0.0.1
#   --log-to-file   write output to <data>/logs/web.log and web.err.log (previous run -> *.1)
#
# Under systemd use deploy/systemd/orechain-web.service instead (logs go to the journal).
set -euo pipefail
# shellcheck source=scripts/linux/common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

HOST=""
PORT=""
DEV=0
LOG_TO_FILE=0
while [[ $# -gt 0 ]]; do
    case "$1" in
        --host) [[ $# -ge 2 ]] || die "--host needs a value"; HOST="$2"; shift ;;
        --host=*) HOST="${1#*=}" ;;
        --port) [[ $# -ge 2 ]] || die "--port needs a value"; PORT="$2"; shift ;;
        --port=*) PORT="${1#*=}" ;;
        --dev) DEV=1 ;;
        --log-to-file) LOG_TO_FILE=1 ;;
        -h|--help) usage; exit 0 ;;
        *) die "unknown option: $1 (see --help)" ;;
    esac
    shift
done
[[ -z "$PORT" || "$PORT" =~ ^[0-9]+$ ]] || die "--port must be a number, got: $PORT"

require_venv
if [[ ! -f "$ROOT/frontend/dist/index.html" ]]; then
    printf 'warning: frontend/dist/index.html is missing - only the API will be served.\n' >&2
fi

cmd=(-m orechain serve)
if [[ $DEV -eq 1 ]]; then
    case "$HOST" in
        ""|127.0.0.1|localhost|::1) ;;
        *) die "--dev (no login) is only allowed on 127.0.0.1; got --host $HOST" ;;
    esac
    HOST="${HOST:-127.0.0.1}"
    export ORECHAIN_DEV_NO_AUTH=1
fi
[[ -n "$HOST" ]] && cmd+=(--host "$HOST")
[[ -n "$PORT" ]] && cmd+=(--port "$PORT")

cd "$BACKEND"
if [[ $LOG_TO_FILE -eq 1 ]]; then
    log_dir="$(app_setting data_dir)/logs"
    mkdir -p "$log_dir"
    out="$log_dir/web.log"
    err="$log_dir/web.err.log"
    for f in "$out" "$err"; do
        if [[ -f "$f" ]]; then mv -f "$f" "$f.1"; fi
    done
    info "logging to $out and $err"
    exec "$VENV_PY" "${cmd[@]}" >"$out" 2>"$err"
fi
exec "$VENV_PY" "${cmd[@]}"
