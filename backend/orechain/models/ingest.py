"""Ingest bookkeeping: raw documents and collector runs."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from orechain.models.base import Base, one_of

RUN_STATUSES = ("ok", "failed", "empty", "running")


class RawDocument(Base):
    __tablename__ = "raw_document"
    __table_args__ = (
        UniqueConstraint("source", "natural_key", "sha256"),
        Index("ix_raw_document_source_key_fetched", "source", "natural_key", "fetched_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(32))
    natural_key: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64))
    path: Mapped[str] = mapped_column(String(255))  # relative to the raw dir
    size: Mapped[int] = mapped_column(Integer)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CollectorRun(Base):
    __tablename__ = "collector_run"
    __table_args__ = (
        one_of("status", RUN_STATUSES),
        Index("ix_collector_run_collector_started", "collector", "started_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    collector: Mapped[str] = mapped_column(String(32))
    window: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16))
    rows: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
