#!/usr/bin/env bash
# Install the systemd units in deploy/systemd/ for this installation (run as root).
#
#   sudo deploy/install-systemd.sh [options]
#
#   --prefix DIR       installation folder (default: the folder this script belongs to)
#   --user NAME        service user (default orechain); group = the user's primary group
#   --create-user      create the user as a system account (no login shell) if missing
#   --data-dir DIR     data folder (default: ORECHAIN_DATA_DIR from .env, else <prefix>/data)
#   --backup-dir DIR   backup folder (default <prefix>/backups)
#   --unit-dir DIR     where unit files go (default /etc/systemd/system)
#   --no-enable        only install the files; do not enable/start anything
#   --dry-run          print the rendered units and change nothing (no root needed)
#
# Units: orechain-web.service, orechain-scheduler.service, orechain-backup.service,
# orechain-backup.timer. They are written for /opt/orechain and the user "orechain";
# this script substitutes the real paths and user. Run scripts/linux/setup.sh (as the
# service user) before this, so backend/.venv and .env exist.
set -euo pipefail

die() { printf 'error: %s\n' "$*" >&2; exit 1; }
info() { printf '%s\n' "$*"; }

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
SRC="$HERE/systemd"
PREFIX="$(cd "$HERE/.." && pwd -P)"
SVC_USER="orechain"
CREATE_USER=0
DATA_DIR=""
BACKUP_DIR=""
UNIT_DIR="/etc/systemd/system"
ENABLE=1
DRY_RUN=0
while [[ $# -gt 0 ]]; do
    case "$1" in
        --prefix) [[ $# -ge 2 ]] || die "--prefix needs a value"; PREFIX="$2"; shift ;;
        --user) [[ $# -ge 2 ]] || die "--user needs a value"; SVC_USER="$2"; shift ;;
        --create-user) CREATE_USER=1 ;;
        --data-dir) [[ $# -ge 2 ]] || die "--data-dir needs a value"; DATA_DIR="$2"; shift ;;
        --backup-dir) [[ $# -ge 2 ]] || die "--backup-dir needs a value"; BACKUP_DIR="$2"; shift ;;
        --unit-dir) [[ $# -ge 2 ]] || die "--unit-dir needs a value"; UNIT_DIR="$2"; shift ;;
        --no-enable) ENABLE=0 ;;
        --dry-run) DRY_RUN=1 ;;
        -h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;;
        *) die "unknown option: $1 (see --help)" ;;
    esac
    shift
done

if [[ -z "$DATA_DIR" && -f "$PREFIX/.env" ]]; then
    DATA_DIR="$(sed -n 's/^[[:space:]]*\(export[[:space:]]\+\)\{0,1\}ORECHAIN_DATA_DIR[[:space:]]*=[[:space:]]*//p' "$PREFIX/.env" \
        | tail -n 1 | sed "s/^[\"']//; s/[\"'][[:space:]]*\$//; s/[[:space:]]*\$//")"
fi
DATA_DIR="${DATA_DIR:-$PREFIX/data}"
BACKUP_DIR="${BACKUP_DIR:-$PREFIX/backups}"

for p in "$PREFIX" "$DATA_DIR" "$BACKUP_DIR" "$UNIT_DIR"; do
    [[ "$p" == /* ]] || die "path must be absolute: $p"
    [[ "$p" =~ ^[A-Za-z0-9_./@:+-]+$ ]] || die "path contains spaces or special characters (not supported in the units): $p"
done
[[ "$SVC_USER" =~ ^[a-z_][a-z0-9_-]*$ ]] || die "invalid user name: $SVC_USER"
for u in orechain-web.service orechain-scheduler.service orechain-backup.service orechain-backup.timer; do
    [[ -f "$SRC/$u" ]] || die "missing $SRC/$u"
done

if [[ $DRY_RUN -eq 0 ]]; then
    [[ $EUID -eq 0 ]] || die "run as root (sudo), or use --dry-run"
    command -v systemctl >/dev/null 2>&1 || die "systemctl not found - this system does not use systemd"
    [[ -x "$PREFIX/backend/.venv/bin/python" ]] \
        || die "$PREFIX/backend/.venv is missing - run scripts/linux/setup.sh first (as $SVC_USER)"
    [[ -f "$PREFIX/.env" ]] || die "$PREFIX/.env is missing - run scripts/linux/setup.sh first"
fi

if id -u "$SVC_USER" >/dev/null 2>&1; then
    SVC_GROUP="$(id -gn "$SVC_USER")"
elif [[ $CREATE_USER -eq 1 && $DRY_RUN -eq 0 ]]; then
    nologin="$(command -v nologin || echo /usr/sbin/nologin)"
    useradd --system --user-group --home-dir "$PREFIX" --no-create-home --shell "$nologin" "$SVC_USER" \
        || die "could not create user $SVC_USER"
    info "created system user $SVC_USER"
    SVC_GROUP="$(id -gn "$SVC_USER")"
elif [[ $DRY_RUN -eq 1 ]]; then
    SVC_GROUP="$SVC_USER"
else
    die "user $SVC_USER does not exist - create it (useradd --system --user-group --shell /usr/sbin/nologin $SVC_USER) or pass --create-user"
fi

# ProtectHome=yes hides /home, /root and /run/user; relax it if the install lives there.
protect_home="yes"
for p in "$PREFIX" "$DATA_DIR" "$BACKUP_DIR"; do
    case "$p/" in /home/*|/root/*|/run/user/*) protect_home="read-only" ;; esac
done

render() {
    sed -e "s|/opt/orechain/data|@DATA@|g" \
        -e "s|/opt/orechain/backups|@BACKUPS@|g" \
        -e "s|/opt/orechain|@PREFIX@|g" \
        -e "s|@DATA@|$DATA_DIR|g" \
        -e "s|@BACKUPS@|$BACKUP_DIR|g" \
        -e "s|@PREFIX@|$PREFIX|g" \
        -e "s|^User=orechain\$|User=$SVC_USER|" \
        -e "s|^Group=orechain\$|Group=$SVC_GROUP|" \
        -e "s|^ProtectHome=yes\$|ProtectHome=$protect_home|" \
        "$1"
}

units=(orechain-web.service orechain-scheduler.service orechain-backup.service orechain-backup.timer)
if [[ $DRY_RUN -eq 1 ]]; then
    for u in "${units[@]}"; do
        printf '### %s/%s\n' "$UNIT_DIR" "$u"
        render "$SRC/$u"
        echo
    done
    exit 0
fi

# Writable folders for the service user.
for d in "$DATA_DIR" "$BACKUP_DIR"; do
    install -d -m 0750 -o "$SVC_USER" -g "$SVC_GROUP" "$d"
done
if ! runuser -u "$SVC_USER" -- test -r "$PREFIX/.env"; then
    printf 'warning: %s cannot read %s/.env (chown %s %s/.env)\n' "$SVC_USER" "$PREFIX" "$SVC_USER" "$PREFIX" >&2
fi
if [[ -f "$DATA_DIR/app.db" ]] && ! runuser -u "$SVC_USER" -- test -w "$DATA_DIR/app.db"; then
    printf 'warning: %s cannot write %s/app.db (chown -R %s:%s %s)\n' \
        "$SVC_USER" "$DATA_DIR" "$SVC_USER" "$SVC_GROUP" "$DATA_DIR" >&2
fi

install -d -m 0755 "$UNIT_DIR"
for u in "${units[@]}"; do
    render "$SRC/$u" >"$UNIT_DIR/$u.tmp"
    chmod 0644 "$UNIT_DIR/$u.tmp"
    mv -f "$UNIT_DIR/$u.tmp" "$UNIT_DIR/$u"
    info "installed $UNIT_DIR/$u"
done
if command -v systemd-analyze >/dev/null 2>&1; then
    systemd-analyze verify "${units[@]/#/$UNIT_DIR/}" || printf 'warning: systemd-analyze verify reported problems (see above)\n' >&2
fi
systemctl daemon-reload

if [[ $ENABLE -eq 1 ]]; then
    systemctl enable --now orechain-web.service orechain-scheduler.service orechain-backup.timer
    info ""
    systemctl --no-pager --lines=0 status orechain-web.service orechain-scheduler.service || true
else
    info "not enabled. Start with: systemctl enable --now orechain-web.service orechain-scheduler.service orechain-backup.timer"
fi
cat <<EOF

Logs:    journalctl -u orechain-web -u orechain-scheduler -f   (scheduler also: $DATA_DIR/logs/scheduler.log)
Status:  systemctl status orechain-web orechain-scheduler orechain-backup.timer
Backup:  systemctl start orechain-backup.service    (daily via orechain-backup.timer -> $BACKUP_DIR)
EOF
