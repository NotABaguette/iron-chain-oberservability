"""Facts at native grain: IME trades, Codal letters/facts and resolved monthly rows,
price observations, FX rates and national statistics.

Money units: IME prices are rial per TON; Codal ``amount`` columns are million rial;
``rate`` columns are rial per unit.

``import_id`` / ``row_ref`` (ime_trade, fx_rate, company_month): set on rows that came from an
owner's own file (``data_import``; no FK constraint, so the migration only adds columns);
NULL on collected rows.
"""
from __future__ import annotations

from datetime import date

from sqlalchemy import (BigInteger, Boolean, Date, Float, ForeignKey, Index, Integer, String, Text,
                        UniqueConstraint)
from sqlalchemy.orm import Mapped, mapped_column

from orechain.models.base import Base, one_of

PARSE_STATUSES = ("pending", "parsed", "needs_review", "failed", "deferred")
MARKETS = ("domestic", "export", "other")
DERIVATIONS = ("month_column", "ytd_diff")
ENERGY_CARRIERS = ("gas", "elec", "water", "other")
ORIGINS = ("domestic", "import")
PRICE_SOURCES = ("bazaar", "global")
PRICE_BASES = ("ex_vat", "inc_vat")
CURRENCIES = ("IRR", "USD")
FX_KINDS = ("free", "nima")
NATIONAL_MEASURES = ("production", "import", "export", "consumption")
STAT_STATUSES = ("draft", "approved")


class ImeTrade(Base):
    __tablename__ = "ime_trade"
    __table_args__ = (
        Index("ix_ime_trade_product_gdate", "product_id", "gdate"),
        Index("ix_ime_trade_category_gdate", "category", "gdate"),
        Index("ix_ime_trade_jyear_jmonth", "jyear", "jmonth"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    report_pk: Mapped[int] = mapped_column(BigInteger, unique=True)
    gdate: Mapped[date] = mapped_column(Date, index=True)
    jdate: Mapped[str] = mapped_column(String(10))
    jyear: Mapped[int] = mapped_column(Integer)
    jmonth: Mapped[int] = mapped_column(Integer)
    goods_name: Mapped[str] = mapped_column(String(500))
    symbol: Mapped[str | None] = mapped_column(String(64))
    producer: Mapped[str | None] = mapped_column(String(255))
    supplier: Mapped[str | None] = mapped_column(String(255))
    contract_type: Mapped[str | None] = mapped_column(String(64))
    category: Mapped[str | None] = mapped_column(String(64))
    price_min: Mapped[float | None] = mapped_column(Float)
    price_avg: Mapped[float | None] = mapped_column(Float)
    price_max: Mapped[float | None] = mapped_column(Float)
    base_price: Mapped[float | None] = mapped_column(Float)
    offered: Mapped[float | None] = mapped_column(Float)
    demand: Mapped[float | None] = mapped_column(Float)
    qty: Mapped[float | None] = mapped_column(Float)
    value_rial: Mapped[float | None] = mapped_column(Float)
    currency: Mapped[str | None] = mapped_column(String(16))
    unit: Mapped[str | None] = mapped_column(String(32))
    talar: Mapped[str | None] = mapped_column(String(64))
    delivery_date: Mapped[str | None] = mapped_column(String(32))
    # IME «نوع تسویه» as published (نقدی / نقدی / اعتباری / اعتباری); None = empty at IME
    settlement: Mapped[str | None] = mapped_column(String(32))
    product_id: Mapped[int | None] = mapped_column(ForeignKey("product.id"))
    is_benchmark: Mapped[bool] = mapped_column(Boolean, default=False)
    raw_document_id: Mapped[int | None] = mapped_column(ForeignKey("raw_document.id"))
    import_id: Mapped[int | None] = mapped_column(Integer, index=True)
    row_ref: Mapped[str | None] = mapped_column(String(64))


class CodalLetter(Base):
    __tablename__ = "codal_letter"
    __table_args__ = (
        one_of("parse_status", PARSE_STATUSES),
        Index("ix_codal_letter_company_period", "company_id", "jyear", "jmonth"),
        Index("ix_codal_letter_parse_status", "parse_status"),
    )

    tracing_no: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    company_id: Mapped[int] = mapped_column(ForeignKey("company.id"))
    title: Mapped[str] = mapped_column(Text)
    period_end: Mapped[str | None] = mapped_column(String(10))
    jyear: Mapped[int | None] = mapped_column(Integer)
    jmonth: Mapped[int | None] = mapped_column(Integer)
    period_months: Mapped[int | None] = mapped_column(Integer)
    publish_dt: Mapped[str | None] = mapped_column(String(19))
    is_amendment: Mapped[bool] = mapped_column(Boolean, default=False)
    superseded_by: Mapped[int | None] = mapped_column(ForeignKey("codal_letter.tracing_no"))
    url: Mapped[str | None] = mapped_column(Text)
    excel_url: Mapped[str | None] = mapped_column(Text)
    format_sig: Mapped[str | None] = mapped_column(String(128))
    parse_status: Mapped[str] = mapped_column(String(16), default="pending")
    parse_note: Mapped[str | None] = mapped_column(Text)
    raw_document_id: Mapped[int | None] = mapped_column(ForeignKey("raw_document.id"))


class CodalFact(Base):
    """Everything parsed from a Codal letter, long format."""
    __tablename__ = "codal_fact"

    id: Mapped[int] = mapped_column(primary_key=True)
    letter_id: Mapped[int] = mapped_column(
        ForeignKey("codal_letter.tracing_no", ondelete="CASCADE"), index=True)
    table_alias: Mapped[str] = mapped_column(String(64))
    row_label: Mapped[str] = mapped_column(Text)
    market: Mapped[str | None] = mapped_column(String(32))
    col_group: Mapped[str | None] = mapped_column(String(128))
    measure: Mapped[str] = mapped_column(String(128))
    value: Mapped[float | None] = mapped_column(Float)
    unit: Mapped[str | None] = mapped_column(String(64))
    row_seq: Mapped[int] = mapped_column(Integer, default=0)


class CompanyMonth(Base):
    """Resolved monthly production/sales per company product row."""
    __tablename__ = "company_month"
    __table_args__ = (
        one_of("market", MARKETS),
        one_of("derivation", DERIVATIONS, nullable=True),
        UniqueConstraint("company_id", "raw_name", "market", "jyear", "jmonth"),
        Index("ix_company_month_product_period", "product_id", "jyear", "jmonth"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("company.id"))
    product_id: Mapped[int | None] = mapped_column(ForeignKey("product.id"))
    raw_name: Mapped[str] = mapped_column(String(255))
    market: Mapped[str] = mapped_column(String(16))
    jyear: Mapped[int] = mapped_column(Integer)
    jmonth: Mapped[int] = mapped_column(Integer)
    prod_qty: Mapped[float | None] = mapped_column(Float)
    sales_qty: Mapped[float | None] = mapped_column(Float)
    sales_amount: Mapped[float | None] = mapped_column(Float)  # million rial
    rate: Mapped[float | None] = mapped_column(Float)  # rial per unit
    derivation: Mapped[str | None] = mapped_column(String(16))
    check_note: Mapped[str | None] = mapped_column(Text)
    letter_id: Mapped[int | None] = mapped_column(ForeignKey("codal_letter.tracing_no"))
    import_id: Mapped[int | None] = mapped_column(Integer, index=True)
    row_ref: Mapped[str | None] = mapped_column(String(64))


class CompanyEnergyMonth(Base):
    __tablename__ = "company_energy_month"
    __table_args__ = (
        one_of("carrier", ENERGY_CARRIERS),
        UniqueConstraint("company_id", "raw_name", "jyear", "jmonth"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("company.id"))
    carrier: Mapped[str] = mapped_column(String(8))
    raw_name: Mapped[str] = mapped_column(String(255))
    unit: Mapped[str | None] = mapped_column(String(64))
    jyear: Mapped[int] = mapped_column(Integer)
    jmonth: Mapped[int] = mapped_column(Integer)
    qty: Mapped[float | None] = mapped_column(Float)
    rate: Mapped[float | None] = mapped_column(Float)
    amount: Mapped[float | None] = mapped_column(Float)  # million rial
    letter_id: Mapped[int | None] = mapped_column(ForeignKey("codal_letter.tracing_no"))


class CompanyInputMonth(Base):
    __tablename__ = "company_input_month"
    __table_args__ = (
        one_of("origin", ORIGINS),
        UniqueConstraint("company_id", "raw_name", "origin", "jyear", "jmonth"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("company.id"))
    raw_name: Mapped[str] = mapped_column(String(255))
    product_id: Mapped[int | None] = mapped_column(ForeignKey("product.id"))
    origin: Mapped[str] = mapped_column(String(16))
    unit: Mapped[str | None] = mapped_column(String(64))
    jyear: Mapped[int] = mapped_column(Integer)
    jmonth: Mapped[int] = mapped_column(Integer)
    qty: Mapped[float | None] = mapped_column(Float)
    rate: Mapped[float | None] = mapped_column(Float)
    amount: Mapped[float | None] = mapped_column(Float)  # million rial
    letter_id: Mapped[int | None] = mapped_column(ForeignKey("codal_letter.tracing_no"))


class PriceObs(Base):
    """Bazaar / global price observation (per ton) with its basis and location."""
    __tablename__ = "price_obs"
    __table_args__ = (
        one_of("source", PRICE_SOURCES),
        one_of("basis", PRICE_BASES),
        one_of("currency", CURRENCIES),
        UniqueConstraint("product_id", "source", "location", "gdate"),
        Index("ix_price_obs_product_period", "product_id", "jyear", "jmonth"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("product.id"))
    source: Mapped[str] = mapped_column(String(16))
    basis: Mapped[str] = mapped_column(String(8), default="ex_vat")
    location: Mapped[str] = mapped_column(String(128), default="")
    gdate: Mapped[date] = mapped_column(Date)
    jyear: Mapped[int] = mapped_column(Integer)
    jmonth: Mapped[int] = mapped_column(Integer)
    price: Mapped[float] = mapped_column(Float)
    currency: Mapped[str] = mapped_column(String(3), default="IRR")
    weight_qty: Mapped[float | None] = mapped_column(Float)
    note: Mapped[str | None] = mapped_column(Text)


class FxRate(Base):
    __tablename__ = "fx_rate"
    __table_args__ = (
        one_of("kind", FX_KINDS),
        UniqueConstraint("gdate", "kind"),
        Index("ix_fx_rate_kind_period", "kind", "jyear", "jmonth"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    gdate: Mapped[date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(8))
    jdate: Mapped[str] = mapped_column(String(10))
    jyear: Mapped[int] = mapped_column(Integer)
    jmonth: Mapped[int] = mapped_column(Integer)
    open: Mapped[float | None] = mapped_column(Float)
    high: Mapped[float | None] = mapped_column(Float)
    low: Mapped[float | None] = mapped_column(Float)
    close: Mapped[float | None] = mapped_column(Float)
    import_id: Mapped[int | None] = mapped_column(Integer, index=True)
    row_ref: Mapped[str | None] = mapped_column(String(64))


class NationalStat(Base):
    """National cumulative (from start of Jalali year) statistic, entered by an editor."""
    __tablename__ = "national_stat"
    __table_args__ = (
        one_of("measure", NATIONAL_MEASURES),
        one_of("status", STAT_STATUSES),
        UniqueConstraint("product_id", "jyear", "jmonth", "measure"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("product.id"))
    jyear: Mapped[int] = mapped_column(Integer)
    jmonth: Mapped[int] = mapped_column(Integer)
    measure: Mapped[str] = mapped_column(String(16))
    cumulative_value: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(16), default="draft")
    source_note: Mapped[str | None] = mapped_column(Text)
    entered_by: Mapped[str | None] = mapped_column(String(64))
    upload_id: Mapped[int | None] = mapped_column(Integer)
