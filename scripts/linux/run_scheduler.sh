#!/usr/bin/env bash
# Start the collection scheduler in the foreground (one instance at a time, guarded by
# <data>/scheduler.lock). Log: <data>/logs/scheduler.log. Schedule: ORECHAIN_SCHED_* in .env.
#
#   scripts/linux/run_scheduler.sh                 long-running loop
#   scripts/linux/run_scheduler.sh --status        last run and next slot per job; runs nothing
#   scripts/linux/run_scheduler.sh --job fx        run one job (fx, ime, codal, map) now and exit
#   scripts/linux/run_scheduler.sh --once          run every enabled job once and exit
#
# --job and --once take the same lock as the loop: stop the service first
# (sudo systemctl stop orechain-scheduler) before running a job by hand.
set -euo pipefail
# shellcheck source=scripts/linux/common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

cmd=(-m orechain scheduler)
while [[ $# -gt 0 ]]; do
    case "$1" in
        --once) cmd+=(--once) ;;
        --status) cmd+=(--status) ;;
        --job)
            [[ $# -ge 2 ]] || die "--job needs a value: fx, ime, codal or map"
            case "$2" in fx|ime|codal|map) ;; *) die "unknown job: $2 (fx, ime, codal, map)" ;; esac
            cmd+=(--job "$2"); shift ;;
        --job=*)
            j="${1#*=}"
            case "$j" in fx|ime|codal|map) ;; *) die "unknown job: $j (fx, ime, codal, map)" ;; esac
            cmd+=(--job "$j") ;;
        -h|--help) usage; exit 0 ;;
        *) die "unknown option: $1 (see --help)" ;;
    esac
    shift
done

require_venv
cd "$BACKEND"
exec "$VENV_PY" "${cmd[@]}"
