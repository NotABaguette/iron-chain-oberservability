"""Own-file imports of collected sources (IME trade reports, dollar rates, Codal months).

One row per accepted file. The file itself is in the raw store (``raw_document_id``,
source ``import_<source>``); each stored fact row keeps ``import_id`` and ``row_ref``
(``<sheet>!<row>``, or the row number of a CSV) so provenance can name its file and row.
The same file (same SHA-256) is accepted once per source.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from orechain.models.base import Base, one_of

IMPORT_SOURCES = ("ime", "fx", "codal")


class DataImport(Base):
    __tablename__ = "data_import"
    __table_args__ = (
        one_of("source", IMPORT_SOURCES),
        UniqueConstraint("source", "sha256"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(16))
    file_name: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64))
    raw_document_id: Mapped[int] = mapped_column(ForeignKey("raw_document.id"))
    layout: Mapped[str] = mapped_column(String(32))
    imported_by: Mapped[str] = mapped_column(String(64))
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    rows: Mapped[int] = mapped_column(Integer, default=0)
    inserted: Mapped[int] = mapped_column(Integer, default=0)
    updated: Mapped[int] = mapped_column(Integer, default=0)
    unchanged: Mapped[int] = mapped_column(Integer, default=0)
    skipped: Mapped[int] = mapped_column(Integer, default=0)
    note: Mapped[str | None] = mapped_column(Text)
