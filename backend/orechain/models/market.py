"""Global market series: the fixed catalog (series, instruments, spec versions), imports
(one per stored file) and observations (never overwritten; revisions are kept).

- ``mkt_series``: one defined benchmark (``code``), the chain product it informs and whether
  it is that product's ``chain`` series (used by the ``global`` price source).
- ``mkt_instrument``: one provider assessment = (provider, symbol, bate, calc_type), with its
  currency, unit, basis, frequency; ``is_primary`` marks the series' display instrument.
- ``mkt_spec_version``: grade/spec in force from ``effective_from`` (NULL = since launch).
- ``mkt_import``: one imported file (upload, collector download or a manual entry record),
  stored in the raw store; ``sha256`` is unique, so an exact re-upload is refused.
- ``mkt_obs``: one value of an instrument on ``assess_date`` (``revision`` 0, 1, ...).
  ``status``: current (shown), pending (a changed value waiting for an editor), superseded
  (an older current value), rejected (a pending value an editor turned down).
"""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (Boolean, Date, DateTime, Float, ForeignKey, Index, Integer, String, Text,
                        UniqueConstraint)
from sqlalchemy.orm import Mapped, mapped_column

from orechain.models.base import Base, one_of

PROVIDERS = ("platts", "fastmarkets", "metal_expert", "argus", "mysteel", "kallanish", "bigmint",
             "steelorbis", "world_bank", "imf", "fred", "ecb", "exchange", "manual")
BATES = ("c", "h", "l", "mid", "low", "high", "settle", "value")
CALC_TYPES = ("assessment", "weekly_avg", "monthly_avg")
UOMS = ("t", "dmt", "wmt", "dmtu", "mt")
MKT_CURRENCIES = ("USD", "EUR", "CNY", "TRY", "AED", "SAR", "INR", "IRR", "rate")
FREQUENCIES = ("daily", "twice_weekly", "weekly", "fortnightly", "dekad", "monthly",
               "quarterly")
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
INSTRUMENT_STATUSES = ("active", "discontinued")
OBS_STATUSES = ("current", "superseded", "pending", "rejected")
IMPORT_KINDS = ("file", "manual", "collector")
IMPORT_STATUSES = ("ok", "problems")


class MktSeries(Base):
    __tablename__ = "mkt_series"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True)
    name_fa: Mapped[str] = mapped_column(String(200))
    name_en: Mapped[str] = mapped_column(String(200))
    product_id: Mapped[int | None] = mapped_column(ForeignKey("product.id"))
    chain: Mapped[bool] = mapped_column(Boolean, default=False)
    rank: Mapped[int] = mapped_column(Integer, default=0)
    p1: Mapped[bool] = mapped_column(Boolean, default=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    note: Mapped[str | None] = mapped_column(Text)


class MktInstrument(Base):
    __tablename__ = "mkt_instrument"
    __table_args__ = (
        one_of("provider", PROVIDERS),
        one_of("bate", BATES),
        one_of("calc_type", CALC_TYPES),
        one_of("currency", MKT_CURRENCIES),
        one_of("uom", UOMS, nullable=True),
        one_of("frequency", FREQUENCIES, nullable=True),
        one_of("publish_weekday", WEEKDAYS, nullable=True),
        one_of("status", INSTRUMENT_STATUSES),
        UniqueConstraint("provider", "symbol", "bate", "calc_type"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    series_id: Mapped[int] = mapped_column(ForeignKey("mkt_series.id"), index=True)
    provider: Mapped[str] = mapped_column(String(16))
    symbol: Mapped[str] = mapped_column(String(64))
    bate: Mapped[str] = mapped_column(String(8))
    calc_type: Mapped[str] = mapped_column(String(16), default="assessment")
    currency: Mapped[str] = mapped_column(String(8))
    uom: Mapped[str | None] = mapped_column(String(8))
    unit_text: Mapped[str | None] = mapped_column(String(64))
    basis: Mapped[str | None] = mapped_column(String(128))
    frequency: Mapped[str | None] = mapped_column(String(16))
    publish_weekday: Mapped[str | None] = mapped_column(String(3))
    description: Mapped[str | None] = mapped_column(Text)
    attribution: Mapped[str | None] = mapped_column(Text)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(16), default="active")
    launched: Mapped[date | None] = mapped_column(Date)
    discontinued: Mapped[date | None] = mapped_column(Date)
    replaces: Mapped[str | None] = mapped_column(String(64))
    aliases: Mapped[str | None] = mapped_column(Text)  # separated by "|"
    allow_negative: Mapped[bool] = mapped_column(Boolean, default=False)
    code_public: Mapped[bool] = mapped_column(Boolean, default=True)
    verify: Mapped[bool] = mapped_column(Boolean, default=False)
    verify_note: Mapped[str | None] = mapped_column(Text)
    source_refs: Mapped[str | None] = mapped_column(Text)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)


class MktSpecVersion(Base):
    __tablename__ = "mkt_spec_version"

    id: Mapped[int] = mapped_column(primary_key=True)
    instrument_id: Mapped[int] = mapped_column(
        ForeignKey("mkt_instrument.id", ondelete="CASCADE"), index=True)
    effective_from: Mapped[date | None] = mapped_column(Date)  # NULL: since launch
    text: Mapped[str] = mapped_column(Text)
    fe_pct: Mapped[float | None] = mapped_column(Float)
    moisture_pct: Mapped[float | None] = mapped_column(Float)
    notice_url: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)


class MktImport(Base):
    __tablename__ = "mkt_import"
    __table_args__ = (one_of("kind", IMPORT_KINDS), one_of("status", IMPORT_STATUSES))

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(16))
    file_name: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64), unique=True)
    size: Mapped[int] = mapped_column(Integer)
    raw_document_id: Mapped[int] = mapped_column(ForeignKey("raw_document.id"))
    preset: Mapped[str] = mapped_column(String(32))
    provider: Mapped[str | None] = mapped_column(String(16))
    source_url: Mapped[str | None] = mapped_column(Text)
    imported_by: Mapped[str] = mapped_column(String(64))
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    rows: Mapped[int] = mapped_column(Integer, default=0)
    inserted: Mapped[int] = mapped_column(Integer, default=0)
    unchanged: Mapped[int] = mapped_column(Integer, default=0)
    revised: Mapped[int] = mapped_column(Integer, default=0)
    rejected: Mapped[int] = mapped_column(Integer, default=0)
    skipped: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(16), default="ok")
    evidence_name: Mapped[str | None] = mapped_column(String(255))
    evidence_sha256: Mapped[str | None] = mapped_column(String(64))
    evidence_raw_document_id: Mapped[int | None] = mapped_column(ForeignKey("raw_document.id"))
    note: Mapped[str | None] = mapped_column(Text)
    parser_version: Mapped[str] = mapped_column(String(16))


class MktObs(Base):
    __tablename__ = "mkt_obs"
    __table_args__ = (
        one_of("status", OBS_STATUSES),
        UniqueConstraint("instrument_id", "assess_date", "revision"),
        Index("ix_mkt_obs_instrument_status_date", "instrument_id", "status", "assess_date"),
        Index("ix_mkt_obs_status", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("mkt_instrument.id"))
    import_id: Mapped[int] = mapped_column(ForeignKey("mkt_import.id"), index=True)
    assess_date: Mapped[date] = mapped_column(Date)
    jdate: Mapped[str] = mapped_column(String(10))
    jyear: Mapped[int] = mapped_column(Integer)
    jmonth: Mapped[int] = mapped_column(Integer)
    value: Mapped[float] = mapped_column(Float)
    revision: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(16))
    corrected: Mapped[bool] = mapped_column(Boolean, default=False)
    preliminary: Mapped[bool] = mapped_column(Boolean, default=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    row_ref: Mapped[str] = mapped_column(String(64))
    decided_by: Mapped[str | None] = mapped_column(String(64))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
