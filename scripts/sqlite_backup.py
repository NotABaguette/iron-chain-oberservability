"""Consistent SQLite backup, used by backup.ps1.

    python sqlite_backup.py <target dir>            back up the configured database
    python sqlite_backup.py --check <file.db>       integrity check of a copy

Uses SQLite's online backup API (safe while the web server and scheduler are writing
in WAL mode), then runs ``PRAGMA integrity_check`` on the copy and writes
``manifest.json`` (row counts, including the raw-store index ``raw_document``).
Exit codes: 0 ok, 1 integrity failure, 3 database is not SQLite.
"""
from __future__ import annotations

import json
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))


def check(path: Path) -> str:
    con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        return con.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        con.close()


def backup(target: Path) -> int:
    from sqlalchemy.engine import make_url

    from orechain.core.config import get_settings
    settings = get_settings()
    url = make_url(settings.database_url)
    if url.get_backend_name() != "sqlite" or not url.database:
        print(f"database is {url.get_backend_name()}, not a SQLite file; "
              "use the database's own tool (e.g. pg_dump).", file=sys.stderr)
        return 3
    src_path = Path(url.database)
    target.mkdir(parents=True, exist_ok=True)
    dst_path = target / "app.db"
    src = sqlite3.connect(str(src_path), timeout=60)
    dst = sqlite3.connect(str(dst_path))
    try:
        src.execute("PRAGMA busy_timeout=60000")
        src.backup(dst, pages=4096)
        # The copy inherits WAL mode; switch it to a self-contained single file.
        dst.execute("PRAGMA journal_mode=DELETE")
    finally:
        dst.close()
        src.close()
    result = check(dst_path)
    con = sqlite3.connect(f"file:{dst_path.as_posix()}?mode=ro", uri=True)
    try:
        tables = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        counts = {t: con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tables}
        version = None
        if "alembic_version" in tables:
            row = con.execute("SELECT version_num FROM alembic_version").fetchone()
            version = row[0] if row else None
    finally:
        con.close()
    manifest = {
        "created_utc": datetime.now(UTC).isoformat(),
        "source_db": str(src_path),
        "raw_dir": str(settings.raw_dir),
        "db_bytes": dst_path.stat().st_size,
        "integrity_check": result,
        "alembic_version": version,
        "row_counts": counts,
    }
    (target / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2),
                                          encoding="utf-8")
    print(f"database: {src_path} -> {dst_path} ({manifest['db_bytes']:,} bytes)")
    print(f"integrity_check: {result}; raw_document rows: {counts.get('raw_document', 0)}")
    print(f"RAW_DIR={settings.raw_dir}")
    return 0 if result == "ok" else 1


def main(argv: list[str]) -> int:
    if len(argv) == 2 and argv[0] == "--check":
        result = check(Path(argv[1]))
        print(f"integrity_check: {result}")
        return 0 if result == "ok" else 1
    if len(argv) == 1:
        return backup(Path(argv[0]))
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
