"""Seed loader: ``seeds/*.yaml`` → reference tables.

``load_seeds(session, seeds_dir, force=False)`` inserts missing rows (keyed by
code / ticker / natural key) and never changes existing ones, so edits made in
the app survive. With ``force=True`` existing rows are overwritten from YAML.

Files: products.yaml, companies.yaml, chain_links.yaml, energy_tariffs.yaml,
official_ratios.yaml and every mapping_*.yaml (shape documented in
seeds/mapping_example.yaml). A top-level ``defaults`` mapping is merged into
every item of a file (item values win).
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from orechain.core.jalali import parse_ym
from orechain.mapping.rules import compose_pattern, validate_pattern
from orechain.models import (ChainLink, ChainLinkInput, Company, EnergyTariff, MappingRule,
                             OfficialRatio, Product)


class SeedError(ValueError):
    pass


def _read(path: Path, key: str) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    defaults = doc.get("defaults") or {}
    items = doc.get(key) or []
    if not isinstance(items, list):
        raise SeedError(f"{path.name}: '{key}' must be a list")
    return [{**defaults, **item} for item in items]


def _set(obj, values: dict[str, Any]) -> None:
    for k, v in values.items():
        setattr(obj, k, v)


class _Loader:
    def __init__(self, session: Session, seeds_dir: Path, force: bool):
        self.s, self.dir, self.force = session, seeds_dir, force
        self.stats: dict[str, Counter] = {}

    def _count(self, table: str, what: str) -> None:
        self.stats.setdefault(table, Counter())[what] += 1

    def _upsert(self, table: str, existing, make, values: dict[str, Any]):
        if existing is None:
            obj = make()
            _set(obj, values)
            self.s.add(obj)
            self._count(table, "inserted")
            return obj, True
        if self.force:
            _set(existing, values)
            self._count(table, "updated")
        else:
            self._count(table, "kept")
        return existing, False

    def product_id(self, code: str) -> int:
        pid = self.s.scalar(select(Product.id).where(Product.code == code))
        if pid is None:
            raise SeedError(f"unknown product code: {code!r}")
        return pid

    def company_id(self, ticker: str | None) -> int | None:
        if not ticker:
            return None
        cid = self.s.scalar(select(Company.id).where(Company.ticker == ticker))
        if cid is None:
            raise SeedError(f"unknown company ticker: {ticker!r}")
        return cid

    # --- files ---------------------------------------------------------

    def products(self) -> None:
        for it in _read(self.dir / "products.yaml", "products"):
            values = {k: it.get(k) for k in ("code", "name_fa", "stage", "sort_order",
                                             "benchmark_spec")}
            values["unit"] = it.get("unit") or "ton"
            existing = self.s.scalar(select(Product).where(Product.code == it["code"]))
            self._upsert("product", existing, Product, values)
        self.s.flush()

    def companies(self) -> None:
        for it in _read(self.dir / "companies.yaml", "companies"):
            values = {
                "ticker": it["ticker"], "name_fa": it["name_fa"],
                "profile": it.get("profile", "integrated"),
                "fiscal_year_end_month": int(it.get("fiscal_year_end_month", 12)),
                "tracked": bool(it.get("tracked", True)),
                "main_link_code": it.get("main_link_code"), "note": it.get("note"),
            }
            existing = self.s.scalar(select(Company).where(Company.ticker == it["ticker"]))
            self._upsert("company", existing, Company, values)
        self.s.flush()

    def links(self) -> None:
        for it in _read(self.dir / "chain_links.yaml", "links"):
            values = {
                "code": it["code"], "name_fa": it["name_fa"],
                "output_product_id": self.product_id(it["output"]),
                "gas_m3": float(it.get("gas_m3") or 0), "elec_kwh": float(it.get("elec_kwh") or 0),
                "sort_order": int(it.get("sort_order", 0)), "note": it.get("note"),
            }
            existing = self.s.scalar(select(ChainLink).where(ChainLink.code == it["code"]))
            link, created = self._upsert("chain_link", existing, ChainLink, values)
            if created or self.force:
                if not created:  # delete old inputs first: (link_id, product_id) is unique
                    link.inputs.clear()
                    self.s.flush()
                link.inputs = [ChainLinkInput(product_id=self.product_id(i["product"]),
                                              tons_per_ton=float(i["tons_per_ton"]))
                               for i in it.get("inputs") or []]
                self.s.flush()
        self.s.flush()

    def tariffs(self) -> None:
        for it in _read(self.dir / "energy_tariffs.yaml", "tariffs"):
            y, m = parse_ym(it["from"])
            values = {"carrier": it["carrier"], "jyear": y, "jmonth": m,
                      "rial_per_unit": float(it["rial_per_unit"]), "note": it.get("note")}
            existing = self.s.scalar(select(EnergyTariff).where(
                EnergyTariff.carrier == it["carrier"], EnergyTariff.jyear == y,
                EnergyTariff.jmonth == m))
            self._upsert("energy_tariff", existing, EnergyTariff, values)
        self.s.flush()

    def ratios(self) -> None:
        for it in _read(self.dir / "official_ratios.yaml", "ratios"):
            fy, fm = parse_ym(it["from"])
            ty, tm = parse_ym(it["to"]) if it.get("to") else (None, None)
            pid, rid = self.product_id(it["product"]), self.product_id(it["ref_product"])
            values = {"product_id": pid, "ref_product_id": rid,
                      "min_pct": it.get("min_pct"), "max_pct": it.get("max_pct"),
                      "from_jyear": fy, "from_jmonth": fm, "to_jyear": ty, "to_jmonth": tm,
                      "note": it.get("note")}
            existing = self.s.scalar(select(OfficialRatio).where(
                OfficialRatio.product_id == pid, OfficialRatio.ref_product_id == rid,
                OfficialRatio.from_jyear == fy, OfficialRatio.from_jmonth == fm))
            self._upsert("official_ratio", existing, OfficialRatio, values)
        self.s.flush()

    def mapping_items(self, source: str | None = None
                      ) -> Iterator[tuple[str, dict[str, Any], dict[str, Any]]]:
        """``(file name, natural key, values)`` for every rule in ``mapping_*.yaml``.

        A rule's ``producer`` / ``contract`` / ``talar`` keys are folded into the stored
        pattern (``orechain.mapping.rules.compose_pattern``), so they are part of its key.
        """
        for path in sorted(self.dir.glob("mapping_*.yaml")):
            doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            file_source = doc.get("source")
            for it in doc.get("rules") or []:
                src = it.get("source") or file_source
                if src not in ("ime", "codal", "bazaar"):
                    raise SeedError(f"{path.name}: rule needs source ime|codal|bazaar: {it}")
                if source is not None and src != source:
                    continue
                pattern = compose_pattern(it.get("pattern"), it.get("producer"),
                                          it.get("contract"), it.get("talar"))
                try:
                    validate_pattern(pattern)
                except (re.error, ValueError) as e:
                    raise SeedError(f"{path.name}: bad pattern {pattern!r}: {e}") from e
                key = {
                    "source": src,
                    "category": str(it["category"]) if it.get("category") is not None else None,
                    "pattern": pattern,
                    "company_id": self.company_id(it.get("company")),
                    "product_id": self.product_id(it["product"]),
                    "market": it.get("market"),
                }
                values = {**key, "is_benchmark": bool(it.get("is_benchmark", False)),
                          "priority": int(it.get("priority", 0)), "note": it.get("note")}
                yield path.name, key, values

    def mappings(self) -> None:
        for _name, key, values in self.mapping_items():
            existing = self.s.scalar(select(MappingRule).where(
                *[getattr(MappingRule, k).is_(None) if v is None
                  else getattr(MappingRule, k) == v for k, v in key.items()]))
            self._upsert("mapping_rule", existing, MappingRule, values)
        self.s.flush()


def load_seeds(session: Session, seeds_dir: Path | None = None, force: bool = False
               ) -> dict[str, dict[str, int]]:
    """Load all seed files; returns ``{table: {"inserted": n, "kept": n, "updated": n}}``.

    Does not commit; the caller's session scope does.
    """
    if seeds_dir is None:
        from orechain.core.config import get_settings
        seeds_dir = get_settings().seeds_dir
    loader = _Loader(session, Path(seeds_dir), force)
    loader.products()
    loader.companies()
    loader.links()
    loader.tariffs()
    loader.ratios()
    loader.mappings()
    return {table: dict(c) for table, c in loader.stats.items()}
