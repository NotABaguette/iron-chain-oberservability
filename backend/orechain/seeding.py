"""Seed loader: ``seeds/*.yaml`` → reference tables.

``load_seeds(session, seeds_dir, force=False)`` inserts missing rows (keyed by
code / ticker / natural key) and never changes existing ones, so edits made in
the app survive. With ``force=True`` existing rows are overwritten from YAML.

Files: products.yaml, companies.yaml, chain_links.yaml, energy_tariffs.yaml,
official_ratios.yaml, every mapping_*.yaml (shape documented in
seeds/mapping_example.yaml) and global_series.yaml (the global market series catalog;
shape documented in the file). A top-level ``defaults`` mapping is merged into
every item of a file (item values win).
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from orechain.core.jalali import parse_ym
from orechain.mapping.rules import compose_pattern, validate_pattern
from orechain.models import (ChainLink, ChainLinkInput, Company, EnergyTariff, MappingRule,
                             MktInstrument, MktSeries, MktSpecVersion, OfficialRatio, Product)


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


def _date(value) -> date | None:
    if value is None or isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def _joined(value, sep: str = ",") -> str | None:
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        return sep.join(str(v) for v in value) or None
    return str(value)


def _display_bate(bates: list[str]) -> str:
    """The bate shown for a multi-bate entry: Platts close, Fastmarkets mid, else the first."""
    for b in ("c", "mid", "value", "settle"):
        if b in bates:
            return b
    return bates[0]


def settlement_of(item: dict[str, Any]) -> str:
    """A products.yaml item's headline IME settlement group (``cash`` when not given)."""
    from orechain.core.settlement import DEFAULT_HEADLINE, HEADLINE_GROUPS
    value = item.get("ime_settlement") or DEFAULT_HEADLINE
    if value not in HEADLINE_GROUPS:
        raise ValueError(f"products.yaml {item.get('code')}: ime_settlement must be one of "
                         f"{', '.join(HEADLINE_GROUPS)}, not {value!r}")
    return value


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
            values["ime_settlement"] = settlement_of(it)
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

    def global_series(self) -> None:
        path = self.dir / "global_series.yaml"
        if not path.is_file():
            return
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        providers = doc.get("providers") or {}
        chain_products: dict[int, str] = {}
        seen: set[tuple] = set()
        for order, it in enumerate(doc.get("series") or []):
            code = it["code"]
            pid = self.product_id(it["product"]) if it.get("product") else None
            chain = bool(it.get("chain", False))
            if chain:
                if pid is None:
                    raise SeedError(f"{path.name}: chain series {code!r} needs a product")
                if pid in chain_products:
                    raise SeedError(f"{path.name}: two chain series for one product: "
                                    f"{chain_products[pid]!r}, {code!r}")
                chain_products[pid] = code
            values = {"code": code, "name_fa": it["name_fa"], "name_en": it["name_en"],
                      "product_id": pid, "chain": chain, "rank": int(it.get("rank", 0)),
                      "p1": bool(it.get("p1", False)), "sort_order": order,
                      "note": it.get("note")}
            existing = self.s.scalar(select(MktSeries).where(MktSeries.code == code))
            series, _ = self._upsert("mkt_series", existing, MktSeries, values)
            self.s.flush()
            rows = []
            for n, raw in enumerate(it.get("instruments") or []):
                prov = raw.get("provider")
                if not prov:
                    raise SeedError(f"{path.name}: instrument without provider in {code!r}")
                entry = {**(providers.get(prov) or {}), **raw}
                bates = ([entry["bate"]] if entry.get("bate")
                         else list(entry.get("bates") or ["value"]))
                shown = _display_bate(bates)
                for b in bates:
                    rows.append((n, entry, b, bool(entry.get("primary")) and b == shown))
            primaries = [r for r in rows if r[3]]
            if len(primaries) != 1:
                raise SeedError(f"{path.name}: series {code!r} needs exactly one primary "
                                f"instrument, found {len(primaries)}")
            if chain and primaries[0][1]["currency"] not in ("USD", "IRR"):
                raise SeedError(f"{path.name}: chain series {code!r}: primary must be USD or IRR")
            for k, (n, entry, bate, primary) in enumerate(rows):
                calc = entry.get("calc_type") or "assessment"
                key = (entry["provider"], str(entry["symbol"]), bate, calc)
                if key in seen:
                    raise SeedError(f"{path.name}: duplicate instrument {key}")
                seen.add(key)
                values = {
                    "series_id": series.id, "provider": key[0], "symbol": key[1], "bate": bate,
                    "calc_type": calc, "currency": entry["currency"], "uom": entry.get("uom"),
                    "unit_text": entry.get("unit_text"), "basis": entry.get("basis"),
                    "frequency": entry.get("frequency"),
                    "publish_weekday": entry.get("publish_weekday"),
                    "description": entry.get("description"),
                    "attribution": entry.get("attribution"), "is_primary": primary,
                    "status": entry.get("status") or "active",
                    "launched": _date(entry.get("launched")),
                    "discontinued": _date(entry.get("discontinued")),
                    "replaces": entry.get("replaces"), "aliases": _joined(entry.get("aliases"), "|"),
                    "allow_negative": bool(entry.get("allow_negative", False)),
                    "code_public": bool(entry.get("code_public", True)),
                    "verify": bool(entry.get("verify", False)),
                    "verify_note": entry.get("verify_note") or None,
                    "source_refs": _joined(entry.get("source_refs")), "sort_order": k,
                }
                existing = self.s.scalar(select(MktInstrument).where(
                    MktInstrument.provider == key[0], MktInstrument.symbol == key[1],
                    MktInstrument.bate == bate, MktInstrument.calc_type == calc))
                inst, _ = self._upsert("mkt_instrument", existing, MktInstrument, values)
                self.s.flush()
                for sp in entry.get("specs") or []:
                    eff = _date(sp.get("effective_from"))
                    svalues = {"instrument_id": inst.id, "effective_from": eff,
                               "text": sp["text"], "fe_pct": sp.get("fe_pct"),
                               "moisture_pct": sp.get("moisture_pct"),
                               "notice_url": sp.get("notice_url"), "note": sp.get("note")}
                    cond = (MktSpecVersion.effective_from.is_(None) if eff is None
                            else MktSpecVersion.effective_from == eff)
                    existing = self.s.scalar(select(MktSpecVersion).where(
                        MktSpecVersion.instrument_id == inst.id, cond))
                    self._upsert("mkt_spec_version", existing, MktSpecVersion, svalues)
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
    loader.global_series()
    return {table: dict(c) for table, c in loader.stats.items()}
