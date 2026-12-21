"""Reference data: products, companies, mapping rules, chain links, tariffs, official ratios."""
from __future__ import annotations

from sqlalchemy import Boolean, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from orechain.models.base import Base, one_of

PRODUCT_STAGES = ("ore", "concentrate", "pellet", "dri", "scrap", "semi", "long", "flat", "pipe")
COMPANY_PROFILES = ("single_step", "integrated")
MAPPING_SOURCES = ("ime", "codal", "bazaar")
MARKETS = ("domestic", "export", "other")
CARRIERS = ("gas", "elec")


class Product(Base):
    __tablename__ = "product"
    __table_args__ = (one_of("stage", PRODUCT_STAGES),)

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name_fa: Mapped[str] = mapped_column(String(200))
    stage: Mapped[str] = mapped_column(String(16))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    benchmark_spec: Mapped[str | None] = mapped_column(Text)
    unit: Mapped[str] = mapped_column(String(16), default="ton", server_default="ton")
    # headline IME settlement group: "cash" | "credit" (seeds/products.yaml); None = no IME
    ime_settlement: Mapped[str | None] = mapped_column(String(8))


class Company(Base):
    __tablename__ = "company"
    __table_args__ = (one_of("profile", COMPANY_PROFILES),)

    id: Mapped[int] = mapped_column(primary_key=True)
    ticker: Mapped[str] = mapped_column(String(32), unique=True)
    name_fa: Mapped[str] = mapped_column(String(200))
    profile: Mapped[str] = mapped_column(String(16), default="integrated")
    fiscal_year_end_month: Mapped[int] = mapped_column(Integer, default=12)
    tracked: Mapped[bool] = mapped_column(Boolean, default=True)
    # For single-step producers: the chain link whose energy they represent.
    main_link_code: Mapped[str | None] = mapped_column(String(64))
    note: Mapped[str | None] = mapped_column(Text)


class MappingRule(Base):
    """Maps a source row (by category and/or name regex, optionally per company) to a product."""
    __tablename__ = "mapping_rule"
    __table_args__ = (
        one_of("source", MAPPING_SOURCES),
        one_of("market", MARKETS, nullable=True),
        Index("ix_mapping_rule_source_priority", "source", "priority"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(16))
    company_id: Mapped[int | None] = mapped_column(ForeignKey("company.id"))
    category: Mapped[str | None] = mapped_column(String(64))
    pattern: Mapped[str | None] = mapped_column(Text)
    product_id: Mapped[int] = mapped_column(ForeignKey("product.id"))
    market: Mapped[str | None] = mapped_column(String(16))
    is_benchmark: Mapped[bool] = mapped_column(Boolean, default=False)
    priority: Mapped[int] = mapped_column(Integer, default=0)
    note: Mapped[str | None] = mapped_column(Text)

    product: Mapped[Product] = relationship()
    company: Mapped[Company | None] = relationship()


class ChainLink(Base):
    __tablename__ = "chain_link"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True)
    name_fa: Mapped[str] = mapped_column(String(200))
    output_product_id: Mapped[int] = mapped_column(ForeignKey("product.id"))
    gas_m3: Mapped[float] = mapped_column(Float, default=0.0)
    elec_kwh: Mapped[float] = mapped_column(Float, default=0.0)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    note: Mapped[str | None] = mapped_column(Text)

    output_product: Mapped[Product] = relationship()
    inputs: Mapped[list[ChainLinkInput]] = relationship(
        back_populates="link", cascade="all, delete-orphan", order_by="ChainLinkInput.id")


class ChainLinkInput(Base):
    __tablename__ = "chain_link_input"
    __table_args__ = (UniqueConstraint("link_id", "product_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    link_id: Mapped[int] = mapped_column(ForeignKey("chain_link.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("product.id"))
    tons_per_ton: Mapped[float] = mapped_column(Float)

    link: Mapped[ChainLink] = relationship(back_populates="inputs")
    product: Mapped[Product] = relationship()


class EnergyTariff(Base):
    """Tariff in force from (jyear, jmonth) until the next row for the same carrier."""
    __tablename__ = "energy_tariff"
    __table_args__ = (one_of("carrier", CARRIERS), UniqueConstraint("carrier", "jyear", "jmonth"))

    id: Mapped[int] = mapped_column(primary_key=True)
    carrier: Mapped[str] = mapped_column(String(8))
    jyear: Mapped[int] = mapped_column(Integer)
    jmonth: Mapped[int] = mapped_column(Integer)
    rial_per_unit: Mapped[float] = mapped_column(Float)
    note: Mapped[str | None] = mapped_column(Text)


class OfficialRatio(Base):
    """Official price band: product price as % of ref_product price, for a period (to = open if null)."""
    __tablename__ = "official_ratio"
    __table_args__ = (UniqueConstraint("product_id", "ref_product_id", "from_jyear", "from_jmonth"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("product.id"))
    ref_product_id: Mapped[int] = mapped_column(ForeignKey("product.id"))
    min_pct: Mapped[float | None] = mapped_column(Float)
    max_pct: Mapped[float | None] = mapped_column(Float)
    from_jyear: Mapped[int] = mapped_column(Integer)
    from_jmonth: Mapped[int] = mapped_column(Integer)
    to_jyear: Mapped[int | None] = mapped_column(Integer)
    to_jmonth: Mapped[int | None] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(Text)

    product: Mapped[Product] = relationship(foreign_keys=[product_id])
    ref_product: Mapped[Product] = relationship(foreign_keys=[ref_product_id])
