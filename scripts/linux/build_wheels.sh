#!/usr/bin/env bash
# Download the wheels of backend/requirements.lock.linux.txt into wheels-linux/, for an
# offline install on a Linux x86_64 server with CPython 3.12, 3.13 or 3.14 (one version per
# run). Needs internet (PyPI) on the machine that runs it; that machine may be any OS/Python
# with pip >= 22.
#
#   scripts/linux/build_wheels.sh [--python-version 3.14] [--glibc 2.17] [--dest DIR] [--python PY]
#
#   --python-version X.Y  Python of the server (default 3.12; check with "python3 --version"
#                 there). Written to wheels-linux/PYTHON_VERSION; setup.sh and make_bundle.sh
#                 read it from there.
#
#   --glibc X.Y   oldest glibc the server may have (default 2.28). pip picks, per
#                 package, the wheel for the newest manylinux tag that is <= X.Y; the
#                 script fails if a package has no such wheel. The glibc the downloaded
#                 set really needs is printed at the end and written to wheels-linux/TARGET.txt.
#   --dest DIR    output folder (default <root>/wheels-linux); its old *.whl are replaced
#   --python PY   interpreter whose pip is used for downloading (default python3)
#
# Binary wheels only (--only-binary=:all:): nothing is compiled on the server.
# The folder is not committed (see .gitignore); ship it inside the bundle (make_bundle.sh).
set -euo pipefail
# shellcheck source=scripts/linux/common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

GLIBC="2.28"
PYVER="3.12"
DEST="$ROOT/wheels-linux"
PY="${PYTHON:-}"
while [[ $# -gt 0 ]]; do
    case "$1" in
        --python-version) [[ $# -ge 2 ]] || die "--python-version needs a value"; PYVER="$2"; shift ;;
        --python-version=*) PYVER="${1#*=}" ;;
        --glibc) [[ $# -ge 2 ]] || die "--glibc needs a value"; GLIBC="$2"; shift ;;
        --glibc=*) GLIBC="${1#*=}" ;;
        --dest) [[ $# -ge 2 ]] || die "--dest needs a value"; DEST="$2"; shift ;;
        --dest=*) DEST="${1#*=}" ;;
        --python) [[ $# -ge 2 ]] || die "--python needs a value"; PY="$2"; shift ;;
        --python=*) PY="${1#*=}" ;;
        -h|--help) usage; exit 0 ;;
        *) die "unknown option: $1 (see --help)" ;;
    esac
    shift
done
[[ "$GLIBC" =~ ^2\.[0-9]+$ && "${GLIBC#2.}" -ge 17 ]] || die "--glibc must look like 2.28 (2.17 or newer), got: $GLIBC"
case "$PYVER" in
    3.12|3.13|3.14) ;;
    *) die "--python-version must be 3.12, 3.13 or 3.14, got: $PYVER" ;;
esac
CPTAG="cp${PYVER/./}"
PY="${PY:-python3}"
command -v "$PY" >/dev/null 2>&1 || die "Python not found: $PY"
"$PY" -m pip --version >/dev/null 2>&1 || die "$PY has no pip"

LOCK="$BACKEND/requirements.lock.linux.txt"
[[ -f "$LOCK" ]] || die "$LOCK not found"

# pip does not widen --platform to older manylinux tags, so list every tag the server
# accepts, newest first (manylinux_2_<minor> down to 2_17, plus the legacy aliases).
minor="${GLIBC#2.}"
plat_args=()
for ((v = minor; v >= 17; v--)); do plat_args+=(--platform "manylinux_2_${v}_x86_64"); done
plat_args+=(--platform manylinux2014_x86_64 --platform manylinux2010_x86_64 --platform manylinux1_x86_64)
tmp="$(mktemp -d "${TMPDIR:-/tmp}/orechain-wheels.XXXXXX")"
trap 'rm -rf "$tmp"' EXIT

info "downloading wheels for manylinux glibc <= $GLIBC, x86_64, $CPTAG (Python $PYVER) from $(basename "$LOCK")"
PIP_DISABLE_PIP_VERSION_CHECK=1 "$PY" -m pip download \
    --only-binary=:all: \
    "${plat_args[@]}" \
    --python-version "$PYVER" --implementation cp --abi "$CPTAG" \
    --dest "$tmp" -r "$LOCK" \
    || die "pip download failed: no internet, or a locked package has no wheel for Python $PYVER and glibc <= $GLIBC (raise --glibc, or pin another version in requirements.txt and regenerate the lock)"

# Every pinned requirement must have exactly its wheel.
missing=0
while IFS= read -r line; do
    line="${line%%#*}"
    line="${line// /}"
    [[ -z "$line" ]] && continue
    name="${line%%==*}"
    version="${line#*==}"
    norm="$(printf '%s' "$name" | tr 'A-Z.-' 'a-z__')"
    found=0
    for w in "$tmp"/*.whl; do
        wn="$(basename "$w" | cut -d- -f1-2 | tr 'A-Z.-' 'a-z__')"
        if [[ "$wn" == "${norm}_${version//[.-]/_}" ]]; then found=1; break; fi
    done
    if [[ $found -eq 0 ]]; then printf 'missing wheel: %s==%s\n' "$name" "$version" >&2; missing=1; fi
done <"$LOCK"
[[ $missing -eq 0 ]] || die "some locked packages have no wheel in the download"

# The glibc the chosen wheels really need (manylinux1=2.5, 2010=2.12, 2014=2.17).
need="$(for w in "$tmp"/*.whl; do
    b="$(basename "$w" .whl)"
    tags="${b##*-}"
    IFS=. read -r -a plats <<<"$tags"
    best=""
    for p in "${plats[@]}"; do
        case "$p" in
            manylinux1_*) v=5 ;;
            manylinux2010_*) v=12 ;;
            manylinux2014_*) v=17 ;;
            manylinux_2_*) v="${p#manylinux_2_}"; v="${v%%_*}" ;;
            *) continue ;;
        esac
        if [[ -z "$best" || "$v" -lt "$best" ]]; then best="$v"; fi
    done
    if [[ -n "$best" ]]; then echo "$best"; fi
done | sort -n | tail -n 1)"
need="${need:-5}"

mkdir -p "$DEST"
find "$DEST" -maxdepth 1 -type f -name '*.whl' -delete
mv "$tmp"/*.whl "$DEST"/
(cd "$DEST" && sha256sum -- *.whl >SHA256SUMS)
printf '%s\n' "$PYVER" >"$DEST/PYTHON_VERSION"
cat >"$DEST/TARGET.txt" <<EOF
Wheels for Linux x86_64, CPython $PYVER ($CPTAG), glibc >= 2.$need.
Lock: backend/requirements.lock.linux.txt
Built: $(date -u +%Y-%m-%dT%H:%M:%SZ) with --glibc $GLIBC
Check after copying: (cd wheels-linux && sha256sum -c SHA256SUMS)
EOF
count="$(find "$DEST" -maxdepth 1 -name '*.whl' | wc -l)"
info "wheels: $count files in $DEST ($(du -sh "$DEST" | cut -f1))"
info "server needs: Python $PYVER, glibc 2.$need or newer"
