"""The catalog in memory: instruments by symbol (and alias), spec versions, series.

``Catalog.match(symbol, provider, bate, calc_type)`` resolves one row of a file to one
instrument, or says why not: ``unknown_symbol`` (never stored, reported), ``unknown_bate``
or ``ambiguous``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from orechain.models import MktInstrument, MktSeries, MktSpecVersion

# Platts: 7 characters, letters and digits (IODBZ00, TS01011, SB01035).
# Fastmarkets / Metal Bulletin: MB-IRO-0008, MB-STE-0144, MB-FE-0005, AM-, FM-, FP-.
PLATTS_CODE = re.compile(r"\b[A-Z]{2}[A-Z0-9]{3}\d{2}\b")
FM_CODE = re.compile(r"\b(?:MB|AM|FM|FP|IM)-[A-Z]{2,4}-\d{4}\b")

BATE_EQUIV = {
    "c": ("c", "close", "closing"),
    "h": ("h", "high"),
    "l": ("l", "low"),
    "high": ("high", "h"),
    "low": ("low", "l"),
    "mid": ("mid", "middle", "m", "midpoint", "average", "avg"),
    "settle": ("settle", "settlement", "settlementprice", "close"),
    "value": ("value", "price", "obsvalue", "index"),
}
PROVIDER_NAMES = {
    "platts": "platts", "s&p": "platts", "spglobal": "platts", "s&pglobal": "platts",
    "spgci": "platts", "fastmarkets": "fastmarkets", "mb": "fastmarkets",
    "metalbulletin": "fastmarkets", "fm": "fastmarkets", "metalexpert": "metal_expert",
    "metal_expert": "metal_expert", "argus": "argus", "mysteel": "mysteel",
    "kallanish": "kallanish", "bigmint": "bigmint", "steelorbis": "steelorbis",
    "worldbank": "world_bank", "world_bank": "world_bank", "wb": "world_bank", "imf": "imf",
    "fred": "fred", "ecb": "ecb", "exchange": "exchange", "manual": "manual",
}


def norm_symbol(text) -> str:
    s = re.sub(r"\s+", " ", str(text or "")).strip().upper()
    return s


def norm_label(text) -> str:
    """Header text for alias matching: upper case, trailing ``(...)`` unit dropped."""
    s = norm_symbol(text)
    s = re.sub(r"\s*\([^)]*\)\s*$", "", s)
    return s.strip(" ,;:")


def norm_provider(text) -> str | None:
    key = re.sub(r"[\s\-.]", "", str(text or "")).lower()
    return PROVIDER_NAMES.get(key)


def norm_bate(text) -> str | None:
    key = re.sub(r"[\s_\-().]", "", str(text or "")).lower()
    if not key:
        return None
    for canon, names in BATE_EQUIV.items():
        if key == canon or key in names:
            return canon
    return key


def bate_matches(inst_bate: str, given: str) -> bool:
    if inst_bate == given:
        return True
    return given in BATE_EQUIV.get(inst_bate, ()) or inst_bate in BATE_EQUIV.get(given, ())


def code_tokens(text) -> list[str]:
    s = norm_symbol(text)
    return FM_CODE.findall(s) + [t for t in PLATTS_CODE.findall(s) if not FM_CODE.search(t)]


@dataclass
class Match:
    inst: MktInstrument | None
    error: str | None = None  # unknown_symbol | unknown_bate | ambiguous | other_provider
    detail: str | None = None


@dataclass
class Catalog:
    instruments: dict[int, MktInstrument] = field(default_factory=dict)
    series: dict[int, MktSeries] = field(default_factory=dict)
    specs: dict[int, list[MktSpecVersion]] = field(default_factory=dict)
    by_symbol: dict[str, list[MktInstrument]] = field(default_factory=dict)
    by_alias: dict[str, list[MktInstrument]] = field(default_factory=dict)

    @classmethod
    def load(cls, session: Session) -> Catalog:
        c = cls()
        for s in session.scalars(select(MktSeries)):
            c.series[s.id] = s
        for i in session.scalars(select(MktInstrument).order_by(MktInstrument.series_id,
                                                                 MktInstrument.sort_order)):
            c.instruments[i.id] = i
            c.by_symbol.setdefault(norm_symbol(i.symbol), []).append(i)
            for a in (i.aliases or "").split("|"):
                if a.strip():
                    c.by_alias.setdefault(norm_label(a), []).append(i)
        for sp in session.scalars(select(MktSpecVersion)):
            c.specs.setdefault(sp.instrument_id, []).append(sp)
        for lst in c.specs.values():
            lst.sort(key=lambda sp: (sp.effective_from is not None, sp.effective_from, sp.id))
        return c

    def series_of(self, inst: MktInstrument) -> MktSeries:
        return self.series[inst.series_id]

    def known(self, symbol) -> bool:
        return norm_symbol(symbol) in self.by_symbol

    def alias_hits(self, label) -> list[MktInstrument]:
        return self.by_alias.get(norm_label(label), [])

    def candidates(self, symbol) -> list[MktInstrument]:
        key = norm_symbol(symbol)
        hits = list(self.by_symbol.get(key, []))
        for i in self.by_alias.get(norm_label(symbol), []):
            if i not in hits:
                hits.append(i)
        return hits

    def match(self, symbol, provider: str | None = None, bate: str | None = None,
              calc_type: str | None = None, pool: list[MktInstrument] | None = None) -> Match:
        hits = pool if pool is not None else self.candidates(symbol)
        if not hits:
            return Match(None, "unknown_symbol")
        if provider:
            mine = [i for i in hits if i.provider == provider]
            if not mine:
                return Match(None, "other_provider", hits[0].provider)
            hits = mine
        if calc_type:
            hits = [i for i in hits if i.calc_type == calc_type]
            if not hits:
                return Match(None, "unknown_bate", f"calc_type {calc_type}")
        elif len({i.calc_type for i in hits}) > 1:
            assess = [i for i in hits if i.calc_type == "assessment"]
            hits = assess or hits
        if bate:
            hits = [i for i in hits if bate_matches(i.bate, bate)]
            if not hits:
                return Match(None, "unknown_bate", bate)
        elif len(hits) > 1:
            shown = [i for i in hits if i.is_primary] or \
                [i for b in ("c", "mid", "value", "settle") for i in hits if i.bate == b][:1]
            hits = shown or hits
        if len(hits) > 1:
            return Match(None, "ambiguous", ", ".join(f"{i.provider}:{i.bate}" for i in hits))
        return Match(hits[0])

    def spec_on(self, inst: MktInstrument, day) -> MktSpecVersion | None:
        current = None
        for sp in self.specs.get(inst.id, []):
            if sp.effective_from is None or sp.effective_from <= day:
                current = sp
        return current

    def current_spec(self, inst: MktInstrument) -> MktSpecVersion | None:
        lst = self.specs.get(inst.id, [])
        return lst[-1] if lst else None

    def breaks(self, inst: MktInstrument) -> list[tuple[MktSpecVersion, MktSpecVersion]]:
        lst = self.specs.get(inst.id, [])
        return [(a, b) for a, b in zip(lst, lst[1:]) if b.effective_from is not None]
