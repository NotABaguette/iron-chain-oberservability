#!/usr/bin/env bash
# Build one self-contained tarball for a Linux x86_64 server without internet:
#   <output>/orechain-<version>-py<XY>-linux-x86_64.tar.gz  (+ .sha256)
# where py<XY> is the server Python the wheels were built for (build_wheels.sh --python-version).
#
#   scripts/linux/make_bundle.sh [--version V] [--output DIR] [--with-data [--data-dir DIR]]
#
#   --version V     version in the file name (default: backend/pyproject.toml version,
#                   plus -g<commit> when run inside a git checkout)
#   --output DIR    where the tarball goes (default <root>/bundle)
#   --with-data     also pack app.db, raw/ and the scheduler/Codal state files as data/.
#                   The database must be consistent: stop the web server and scheduler
#                   first, or (better) pack a backup made by backup.sh/backup.ps1:
#   --data-dir DIR  folder holding app.db and raw/ (default <root>/data). A backup folder
#                   (backups/<stamp>) has the same layout and is always consistent.
#
# Contents (top folder orechain-<version>/): backend/ (code, alembic, tests, requirements),
# seeds/, frontend/dist/, scripts/, deploy/, docs/, README.md, HANDOFF.md, .env.example,
# wheels-linux/ (run build_wheels.sh first). Never included: .git, .env, data/ (unless
# --with-data), virtualenvs, node_modules, frontend sources, the Windows wheels/, backups/,
# caches. secret.key is never included.
set -euo pipefail
# shellcheck source=scripts/linux/common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

VERSION=""
OUTPUT="$ROOT/bundle"
WITH_DATA=0
DATA_DIR="$ROOT/data"
while [[ $# -gt 0 ]]; do
    case "$1" in
        --version) [[ $# -ge 2 ]] || die "--version needs a value"; VERSION="$2"; shift ;;
        --version=*) VERSION="${1#*=}" ;;
        --output) [[ $# -ge 2 ]] || die "--output needs a value"; OUTPUT="$2"; shift ;;
        --output=*) OUTPUT="${1#*=}" ;;
        --with-data) WITH_DATA=1 ;;
        --data-dir) [[ $# -ge 2 ]] || die "--data-dir needs a value"; DATA_DIR="$2"; shift ;;
        --data-dir=*) DATA_DIR="${1#*=}" ;;
        -h|--help) usage; exit 0 ;;
        *) die "unknown option: $1 (see --help)" ;;
    esac
    shift
done

command -v tar >/dev/null 2>&1 || die "tar not found"
tar --version 2>/dev/null | grep -q 'GNU tar' || die "GNU tar is required (--transform)"

# --- checks ------------------------------------------------------------------
[[ -f "$ROOT/frontend/dist/index.html" ]] \
    || die "frontend/dist/index.html missing - build the frontend first (cd frontend && npm ci && npm run build)"
compgen -G "$ROOT/wheels-linux/*.whl" >/dev/null \
    || die "wheels-linux/ is empty - run scripts/linux/build_wheels.sh first"
[[ -f "$BACKEND/requirements.lock.linux.txt" ]] || die "backend/requirements.lock.linux.txt missing"
[[ -f "$ROOT/wheels-linux/PYTHON_VERSION" ]] \
    || die "wheels-linux/PYTHON_VERSION missing - rebuild the wheels with scripts/linux/build_wheels.sh --python-version X.Y"
PYVER="$(tr -d '[:space:]' <"$ROOT/wheels-linux/PYTHON_VERSION")"
[[ "$PYVER" =~ ^3\.[0-9]+$ ]] || die "wheels-linux/PYTHON_VERSION is not a Python version: $PYVER"
if [[ -f "$ROOT/wheels-linux/SHA256SUMS" ]]; then
    (cd "$ROOT/wheels-linux" && sha256sum --quiet -c SHA256SUMS) \
        || die "wheels-linux/ does not match its SHA256SUMS - rebuild it"
fi

if [[ -z "$VERSION" ]]; then
    VERSION="$(sed -n 's/^version *= *"\(.*\)"/\1/p' "$BACKEND/pyproject.toml" | head -n 1)"
    [[ -n "$VERSION" ]] || die "could not read the version from backend/pyproject.toml; pass --version"
    if command -v git >/dev/null 2>&1 && git -C "$ROOT" rev-parse --git-dir >/dev/null 2>&1; then
        VERSION="$VERSION-g$(git -C "$ROOT" rev-parse --short HEAD)"
    fi
fi
[[ "$VERSION" =~ ^[A-Za-z0-9._+-]+$ ]] || die "invalid --version: $VERSION"

if [[ $WITH_DATA -eq 1 ]]; then
    [[ -f "$DATA_DIR/app.db" ]] || die "$DATA_DIR/app.db not found"
    if [[ -s "$DATA_DIR/app.db-wal" ]]; then
        die "$DATA_DIR/app.db-wal is not empty: the database is in use or was not checkpointed. Stop the web server and scheduler, or make a backup (scripts/linux/backup.sh) and pass --data-dir <that backup folder>."
    fi
fi

top="orechain-$VERSION"
name="$top-py${PYVER/./}-linux-x86_64.tar.gz"
mkdir -p "$OUTPUT"
OUTPUT="$(cd "$OUTPUT" && pwd -P)"
case "$OUTPUT/" in
    "$ROOT/backend/"*|"$ROOT/frontend/"*|"$ROOT/scripts/"*|"$ROOT/deploy/"*|"$ROOT/docs/"*|"$ROOT/seeds/"*)
        die "--output must not be inside a folder that is packed" ;;
esac
tmp="$(mktemp -d "${TMPDIR:-/tmp}/orechain-bundle.XXXXXX")"
trap 'rm -rf "$tmp"' EXIT

# --- bundle info ---------------------------------------------------------------
commit="unknown"
if command -v git >/dev/null 2>&1 && git -C "$ROOT" rev-parse --git-dir >/dev/null 2>&1; then
    commit="$(git -C "$ROOT" rev-parse HEAD)"
    if [[ -n "$(git -C "$ROOT" status --porcelain --untracked-files=no 2>/dev/null)" ]]; then
        commit="$commit (with uncommitted changes)"
    fi
fi
glibc_line="$(head -n 1 "$ROOT/wheels-linux/TARGET.txt" 2>/dev/null || echo "Wheels for Linux x86_64, CPython $PYVER.")"
mkdir -p "$tmp/info"
cat >"$tmp/info/BUNDLE_INFO.txt" <<EOF
orechain $VERSION - Linux x86_64 bundle for Python $PYVER
Built: $(date -u +%Y-%m-%dT%H:%M:%SZ)
Commit: $commit
$glibc_line
Data included: $([[ $WITH_DATA -eq 1 ]] && echo "yes (from $DATA_DIR)" || echo no)

Install: see README.md, section "Linux server" (Persian: docs/runbook-fa.md).
  tar -xzf $name && cd $top
  scripts/linux/setup.sh          # offline install from wheels-linux/
EOF

# --- pack ----------------------------------------------------------------------
excludes=(
    --exclude=.venv --exclude=venv --exclude=node_modules --exclude=__pycache__
    --exclude='*.pyc' --exclude=.pytest_cache --exclude=.mypy_cache --exclude=.ruff_cache
    --exclude=.env --exclude='*.db-wal' --exclude='*.db-shm' --exclude=secret.key
)
paths=(backend/orechain backend/alembic backend/alembic.ini backend/pyproject.toml
    backend/requirements.txt backend/requirements.lock.linux.txt backend/tests
    seeds frontend/dist scripts deploy docs README.md .env.example wheels-linux)
for opt in HANDOFF.md backend/requirements.lock.txt; do
    if [[ -e "$ROOT/$opt" ]]; then paths+=("$opt"); fi
done
for p in "${paths[@]}"; do
    [[ -e "$ROOT/$p" ]] || die "missing: $p"
done

archive="$tmp/$top.tar"
tar -C "$ROOT" --owner=0 --group=0 --numeric-owner "${excludes[@]}" \
    --transform "s,^,$top/," -cf "$archive" "${paths[@]}"
tar -C "$tmp/info" --owner=0 --group=0 --numeric-owner \
    --transform "s,^,$top/," -rf "$archive" BUNDLE_INFO.txt

if [[ $WITH_DATA -eq 1 ]]; then
    data_paths=(app.db)
    for opt in raw codal_state.json scheduler_state.json; do
        if [[ -e "$DATA_DIR/$opt" ]]; then data_paths+=("$opt"); fi
    done
    tar -C "$DATA_DIR" --owner=0 --group=0 --numeric-owner \
        --transform "s,^,$top/data/," -rf "$archive" "${data_paths[@]}"
    info "data: ${data_paths[*]} from $DATA_DIR"
fi

gzip -9 -n "$archive"
mv -f "$archive.gz" "$OUTPUT/$name"
(cd "$OUTPUT" && sha256sum "$name" >"$name.sha256")
info "bundle: $OUTPUT/$name ($(du -h "$OUTPUT/$name" | cut -f1))"
info "sha256: $(cut -d' ' -f1 "$OUTPUT/$name.sha256")"
