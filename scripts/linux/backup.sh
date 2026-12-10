#!/usr/bin/env bash
# Back up the database (consistent online copy) and the raw store into
# <destination>/<yyyymmdd-HHMMSS>/ (counterpart of scripts/backup.ps1).
#
#   scripts/linux/backup.sh [--keep N] [--destination DIR] [--no-raw]
#
#   --keep N            keep the newest N backups in DIR (default 14; 0 = keep all)
#   --destination DIR   where backups go (default <root>/backups)
#   --no-raw            skip the raw store (data/raw)
#
# Uses SQLite's online backup API via scripts/sqlite_backup.py, so it is safe while the
# web server and scheduler run. The copy is checked with PRAGMA integrity_check and
# described in manifest.json. Raw files are content-addressed and never change, so they
# are hard-linked to the previous backup when rsync is available (saves disk space).
# scheduler_state.json and codal_state.json are included; secret.key is not.
# A failed backup is left as <stamp>-FAILED and does not count towards --keep.
set -euo pipefail
# shellcheck source=scripts/linux/common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

KEEP=14
DEST=""
NO_RAW=0
while [[ $# -gt 0 ]]; do
    case "$1" in
        --keep) [[ $# -ge 2 ]] || die "--keep needs a value"; KEEP="$2"; shift ;;
        --keep=*) KEEP="${1#*=}" ;;
        --destination) [[ $# -ge 2 ]] || die "--destination needs a value"; DEST="$2"; shift ;;
        --destination=*) DEST="${1#*=}" ;;
        --no-raw) NO_RAW=1 ;;
        -h|--help) usage; exit 0 ;;
        *) die "unknown option: $1 (see --help)" ;;
    esac
    shift
done
[[ "$KEEP" =~ ^[0-9]+$ ]] || die "--keep must be a number, got: $KEEP"
DEST="${DEST:-$ROOT/backups}"

require_venv
umask 027
mkdir -p "$DEST" || die "cannot create $DEST"
DEST="$(cd "$DEST" && pwd -P)"

# Previous successful backup (for hard-linking unchanged raw files).
prev="$(find "$DEST" -mindepth 1 -maxdepth 1 -type d -regextype posix-extended \
    -regex '.*/[0-9]{8}-[0-9]{6}' -printf '%f\n' | sort -r | head -n 1 || true)"

stamp="$(date +%Y%m%d-%H%M%S)"
target="$DEST/$stamp"
[[ ! -e "$target" ]] || die "$target already exists"
mkdir -p "$target"

fail() {
    mv -f "$target" "$target-FAILED" 2>/dev/null || true
    die "$* (partial backup left in $target-FAILED)"
}

# 1. database
out="$(cd "$BACKEND" && "$VENV_PY" "$ROOT/scripts/sqlite_backup.py" "$target" 2>&1)" && rc=0 || rc=$?
printf '%s\n' "$out"
[[ $rc -eq 0 ]] || fail "database backup failed (exit $rc)"

raw_dir="$(printf '%s\n' "$out" | sed -n 's/^RAW_DIR=//p' | head -n 1)"
[[ -n "$raw_dir" ]] || raw_dir="$(app_setting raw_dir)"
data_dir="$(app_setting data_dir)" || fail "could not read data_dir from the settings"

# 2. raw store
if [[ $NO_RAW -eq 0 ]]; then
    if [[ -d "$raw_dir" ]]; then
        if command -v rsync >/dev/null 2>&1; then
            link=()
            if [[ -n "$prev" && -d "$DEST/$prev/raw" ]]; then link=(--link-dest "$DEST/$prev/raw"); fi
            rsync -a "${link[@]}" "$raw_dir/" "$target/raw/" || fail "copying the raw store failed"
        else
            cp -a "$raw_dir" "$target/raw" || fail "copying the raw store failed"
        fi
        n="$(find "$target/raw" -type f | wc -l)"
        info "raw store: $n files from $raw_dir"
    else
        info "raw store: $raw_dir not found, skipped"
    fi
fi

# 3. small state files
for f in scheduler_state.json codal_state.json; do
    if [[ -f "$data_dir/$f" ]]; then cp -p "$data_dir/$f" "$target/" || fail "copying $f failed"; fi
done

# 4. retention: keep the newest $KEEP folders named yyyymmdd-HHMMSS
if [[ "$KEEP" -gt 0 ]]; then
    find "$DEST" -mindepth 1 -maxdepth 1 -type d -regextype posix-extended \
        -regex '.*/[0-9]{8}-[0-9]{6}' -printf '%f\n' | sort -r | tail -n +"$((KEEP + 1))" |
        while IFS= read -r old; do
            info "removing old backup $old"
            rm -rf -- "${DEST:?}/$old"
        done
fi
info "backup complete: $target"
