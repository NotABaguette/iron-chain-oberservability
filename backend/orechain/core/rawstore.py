"""Raw response store: gzip files under ``<raw_dir>/<source>/<sha[:2]>/<sha>.gz``,
indexed in ``raw_document``.

``RawDocument.path`` is relative to the raw dir (POSIX separators), so the
``data/`` folder can be moved between machines.
"""
from __future__ import annotations

import gzip
import hashlib
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from orechain.core.config import get_settings
from orechain.models import RawDocument


def _raw_dir() -> Path:
    return get_settings().raw_dir


def save_raw(session: Session, source: str, natural_key: str, content: bytes) -> RawDocument:
    """Store ``content`` and return its index row (flushed, not committed).

    Idempotent on (source, natural_key, sha256): saving identical bytes again
    returns the existing row. Different bytes for the same key add a new row.
    """
    if isinstance(content, str):
        raise TypeError("content must be bytes; encode text as UTF-8 first")
    sha = hashlib.sha256(content).hexdigest()
    existing = session.scalar(select(RawDocument).where(
        RawDocument.source == source,
        RawDocument.natural_key == natural_key,
        RawDocument.sha256 == sha,
    ))
    if existing is not None:
        return existing

    rel = f"{source}/{sha[:2]}/{sha}.gz"
    target = _raw_dir() / rel
    if not target.is_file():
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".tmp")
        tmp.write_bytes(gzip.compress(content))
        tmp.replace(target)

    doc = RawDocument(source=source, natural_key=natural_key, sha256=sha, path=rel,
                      size=len(content), fetched_at=datetime.now(UTC))
    session.add(doc)
    session.flush()
    return doc


def load_raw(doc: RawDocument) -> bytes:
    """Return the original (uncompressed) bytes of a stored document."""
    return gzip.decompress((_raw_dir() / doc.path).read_bytes())


def latest_raw(session: Session, source: str, natural_key: str) -> RawDocument | None:
    """Most recently fetched document for (source, natural_key), or None."""
    return session.scalar(
        select(RawDocument)
        .where(RawDocument.source == source, RawDocument.natural_key == natural_key)
        .order_by(RawDocument.fetched_at.desc(), RawDocument.id.desc())
        .limit(1)
    )
