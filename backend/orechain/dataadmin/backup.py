"""Full backup before a reset: the approach of ``scripts/sqlite_backup.py`` (used by
``scripts/linux/backup.sh``).

SQLite's online backup API copies ``app.db`` consistently while the web server and the
scheduler write (WAL), the copy is switched to a single file (journal_mode=DELETE) and
checked with ``PRAGMA integrity_check``; ``manifest.json`` lists the row counts. The small
state files (``codal_state.json``, ``scheduler_state.json``, ``settings.json``) are copied
too. Folder: ``<backups>/<yyyymmdd-HHMMSS>-reset-<source>/`` where ``<backups>`` is
``ORECHAIN_BACKUP_DIR`` or ``<root>/backups`` (the folder ``backup.sh`` uses). The raw files
of the reset source are moved into ``raw/`` of the same folder by the reset afterwards.

Anything that goes wrong raises ``BackupFailed``; the half-written folder is renamed
``...-FAILED`` and the reset deletes nothing.
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.engine import make_url

from orechain.core import clock
from orechain.core.config import get_settings

STATE_FILES = ("codal_state.json", "scheduler_state.json", "settings.json",
               "ime_symbol_category.yaml")


class BackupFailed(RuntimeError):
    pass


def backup_root() -> Path:
    s = get_settings()
    env = (os.environ.get("ORECHAIN_BACKUP_DIR") or "").strip()
    return Path(env).resolve() if env else s.root_dir / "backups"


def display_path(path: Path) -> str:
    """``backups/20261221-103000-reset-ime`` (relative to the project root when inside it)."""
    root = get_settings().root_dir
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _check(path: Path) -> str:
    con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        return con.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        con.close()


def make_backup(label: str) -> Path:
    """Back up the database and state files into a new folder; returns the folder."""
    settings = get_settings()
    url = make_url(settings.database_url)
    if url.get_backend_name() != "sqlite" or not url.database or url.database == ":memory:":
        raise BackupFailed(f"database is {url.get_backend_name()}, not a SQLite file; back it "
                           "up with the database's own tool first")
    src_path = Path(url.database)
    if not src_path.is_file():
        raise BackupFailed(f"database file not found: {src_path}")
    stamp = clock.tehran(clock.now()).strftime("%Y%m%d-%H%M%S")
    root = backup_root()
    target = root / f"{stamp}-reset-{label}"
    n = 1
    while target.exists():
        n += 1
        target = root / f"{stamp}-{n}-reset-{label}"
    try:
        target.mkdir(parents=True)
    except OSError as exc:
        raise BackupFailed(f"cannot create {target}: {exc}") from None
    try:
        dst_path = target / "app.db"
        src = sqlite3.connect(str(src_path), timeout=60)
        dst = sqlite3.connect(str(dst_path))
        try:
            src.execute("PRAGMA busy_timeout=60000")
            src.backup(dst, pages=4096)
            dst.execute("PRAGMA journal_mode=DELETE")
        finally:
            dst.close()
            src.close()
        result = _check(dst_path)
        if result != "ok":
            raise BackupFailed(f"integrity_check of the copy: {result}")
        con = sqlite3.connect(f"file:{dst_path.as_posix()}?mode=ro", uri=True)
        try:
            tables = [r[0] for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
            counts = {t: con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
                      for t in tables}
        finally:
            con.close()
        copied = []
        for name in STATE_FILES:
            f = settings.data_dir / name
            if f.is_file():
                shutil.copy2(f, target / name)
                copied.append(name)
        manifest = {"created_utc": datetime.now(UTC).isoformat(), "reason": f"reset {label}",
                    "source_db": str(src_path), "raw_dir": str(settings.raw_dir),
                    "db_bytes": dst_path.stat().st_size, "integrity_check": result,
                    "row_counts": counts, "state_files": copied}
        (target / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2),
                                              encoding="utf-8")
    except BackupFailed:
        _mark_failed(target)
        raise
    except Exception as exc:  # noqa: BLE001 - any failure means: delete nothing
        _mark_failed(target)
        raise BackupFailed(f"{type(exc).__name__}: {exc}") from None
    return target


def _mark_failed(target: Path) -> None:
    try:
        target.rename(target.with_name(target.name + "-FAILED"))
    except OSError:
        pass
