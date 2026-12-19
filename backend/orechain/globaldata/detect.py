"""Presets and column auto-detection: sheets → candidate observations.

Two layouts are recognised, on any sheet (a preset's own sheet first):

- **long**: a header row (within the first 40 rows) with a date column, a symbol/code column
  and at least one value column (``value``/``price``, ``close``/``c``, ``low``/``l``,
  ``mid``, ``high``/``h``, ``settle``); optional ``bate``, ``currency``, ``unit``/``uom``,
  ``correction``/``iscorrected``, ``preliminary``, ``revision``, ``provider``,
  ``calc_type``, ``description``. One row gives one observation per filled value column.
  Platts API/Excel exports (Symbol, Bate, Assess Date, Value, isCorrected), Fastmarkets
  Excel add-in exports (Symbol, AssessmentDate, Low, Mid, High, Currency, UnitOfMeasure,
  Correction, PreliminaryPrice), the generic template and ECB ``csvdata`` (KEY,
  TIME_PERIOD, OBS_VALUE) are long.
- **wide**: a date column and one column per instrument. The header block above the first
  dated row names each column: a label row (``Symbol``, ``Description``, ``Bate``,
  ``Currency``, ``UOM``), a provider code inside a header cell (``MB-IRO-0008 Mid``,
  ``IODBZ00``), an exact catalog symbol (FRED ``PIORECRUSDM``) or a catalog alias (World
  Bank ``Iron ore, cfr spot``, ECB ``CNY``). The World Bank and ECB presets ignore other
  columns (other commodities and currencies); other presets report them.

A code-shaped header or symbol that is not in the catalog is an unknown symbol (reported,
never stored). No recognisable layout → ``GlobalImportError`` 422 listing the columns found.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from orechain.core.textnorm import normalize_fa
from orechain.globaldata import GlobalImportError
from orechain.globaldata.catalog import (Catalog, code_tokens, norm_bate, norm_provider,
                                         norm_symbol)
from orechain.globaldata.dates import looks_like_date
from orechain.globaldata.reader import Sheet

PRESET_INFO: dict[str, dict] = {
    "platts_excel": {"provider": "platts", "name_fa": "خروجی اکسل/API پلاتس"},
    "fastmarkets_excel": {"provider": "fastmarkets", "name_fa": "خروجی اکسل فست‌مارکتس"},
    "generic": {"provider": None, "name_fa": "قالب عمومی"},
    "world_bank_pink_sheet": {"provider": "world_bank", "sheet": "Monthly Prices",
                              "ignore_unmatched": True, "name_fa": "برگهٔ صورتی بانک جهانی"},
    "fred_csv": {"provider": "fred", "symbol_headers": True, "name_fa": "csv فِرِد"},
    "ecb_csv": {"provider": "ecb", "ignore_unmatched": True, "name_fa": "csv بانک مرکزی اروپا"},
}

FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "symbol": ("symbol", "code", "symbolcode", "pricecode", "pricesymbol", "assessmentcode",
               "instrumentcode", "instrument", "ticker", "key", "seriesid", "seriescode",
               "نماد", "کد"),
    "description": ("description", "desc", "name", "pricename", "assessmentname", "title",
                    "شرح", "عنوان"),
    "date": ("date", "assessdate", "assessmentdate", "observationdate", "timeperiod",
             "period", "pricedate", "tradedate", "تاریخ"),
    "bate": ("bate", "bates", "pricetype", "باته"),
    "value": ("value", "price", "obsvalue", "assessmentvalue", "مقدار", "قیمت"),
    "close": ("close", "c", "closing"),
    "low": ("low", "l"),
    "mid": ("mid", "middle", "midpoint"),
    "high": ("high", "h"),
    "settle": ("settle", "settlement", "settlementprice"),
    "currency": ("currency", "curr", "ccy", "ارز"),
    "unit": ("unit", "uom", "unitofmeasure", "units", "unitmeasure", "واحد"),
    "correction": ("correction", "iscorrected", "corrected", "revisiontype"),
    "preliminary": ("preliminary", "preliminaryprice", "ispreliminary"),
    "revision": ("revision", "rev"),
    "provider": ("provider", "publisher", "ارائهدهنده"),
    "calc_type": ("calctype", "calculationtype", "averagetype"),
    "basis": ("basis",),
    "note": ("note", "notes", "comment", "pricingrationale", "توضیح"),
}
HEADER_FIELD = {alias: f for f, aliases in FIELD_ALIASES.items() for alias in aliases}
VALUE_FIELDS = {"value": None, "close": "c", "low": "low", "mid": "mid", "high": "high",
                "settle": "settle"}
LABEL_FIELDS = ("symbol", "description", "bate", "currency", "unit", "provider", "calc_type")
MISSING = {"", ".", "..", "…", "n/a", "na", "-", "--", "#n/a", "nan", "null", "none"}
TRUE = {"true", "yes", "y", "1", "x", "correction", "corrected", "بله", "✓"}
BATE_WORDS = {"c", "h", "l", "low", "mid", "high", "close", "settle", "value"}


def norm_header(text) -> str:
    s = normalize_fa(str(text or "")).lower()
    return re.sub(r"[\s_\-./()%:#\[\]]", "", s)


def is_missing(value) -> bool:
    if value is None:
        return True
    return isinstance(value, str) and value.strip().lower() in MISSING


def truthy(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    s = str(value or "").strip().lower()
    return s in TRUE or "correct" in s


@dataclass
class Cand:
    row_ref: str
    symbol: str | None
    bate: str | None
    date_raw: Any
    value_raw: Any
    provider: str | None = None
    calc_type: str | None = None
    currency: str | None = None
    unit: str | None = None
    corrected: bool = False
    preliminary: bool = False
    revision: int | None = None
    pool: list | None = None  # instruments named by a wide header


@dataclass
class Detected:
    layout: str
    sheet: str
    header_row: int
    cands: list[Cand] = field(default_factory=list)
    unknown_symbols: set[str] = field(default_factory=set)
    problems: list[tuple[str, str]] = field(default_factory=list)


def _cell(row: list, j: int | None):
    if j is None or j >= len(row):
        return None
    return row[j]


def _text(value) -> str | None:
    if value is None:
        return None
    s = str(value).strip()
    return s or None


def _header_fields(row: list) -> dict[str, int]:
    out: dict[str, int] = {}
    for j, v in enumerate(row):
        if v is None or not isinstance(v, str):
            continue
        f = HEADER_FIELD.get(norm_header(v))
        if f and f not in out:
            out[f] = j
    return out


def _order(sheets: list[Sheet], preset: str) -> list[Sheet]:
    want = PRESET_INFO[preset].get("sheet")
    if not want:
        return sheets
    first = [s for s in sheets if s.name.strip().lower() == want.lower()]
    return first + [s for s in sheets if s not in first]


# --- long ------------------------------------------------------------------------------

def _long(sheet: Sheet, r: int, cols: dict[str, int], preset: str) -> Detected:
    det = Detected("long", sheet.name, r)
    prov_default = PRESET_INFO[preset]["provider"]
    for i in range(r + 1, len(sheet.rows)):
        row = sheet.rows[i]
        if not any(v is not None for v in row):
            continue
        g = {f: _cell(row, j) for f, j in cols.items()}
        values = [(f, j) for f, j in cols.items() if f in VALUE_FIELDS
                  and not is_missing(_cell(row, j))]
        if not values:
            continue
        sym = _text(g.get("symbol"))
        if not sym:
            det.problems.append((sheet.ref(i, cols["symbol"]), "نماد (symbol) خالی است."))
            continue
        bate_col = norm_bate(g.get("bate")) if not is_missing(g.get("bate")) else None
        rev = g.get("revision")
        try:
            rev = int(float(rev)) if not is_missing(rev) else None
        except (TypeError, ValueError):
            rev = None
        provider = prov_default
        if not provider and not is_missing(g.get("provider")):
            provider = norm_provider(g.get("provider"))
        calc = _text(g.get("calc_type"))
        for f, j in values:
            bate = VALUE_FIELDS[f] if VALUE_FIELDS[f] else bate_col
            det.cands.append(Cand(
                row_ref=sheet.ref(i, j), symbol=sym, bate=bate, date_raw=g.get("date"),
                value_raw=_cell(row, j), provider=provider,
                calc_type=calc.lower() if calc else None,
                currency=_text(g.get("currency")), unit=_text(g.get("unit")),
                corrected=truthy(g.get("correction")) if "correction" in cols else False,
                preliminary=truthy(g.get("preliminary")) if "preliminary" in cols else False,
                revision=rev))
    return det


# --- wide ------------------------------------------------------------------------------

def _date_start(sheet: Sheet) -> tuple[int, int] | None:
    rows = sheet.rows
    for i in range(min(80, len(rows))):
        row = rows[i]
        for c in range(min(4, len(row))):
            if not looks_like_date(row[c]):
                continue
            nxt = [rows[k][c] if c < len(rows[k]) else None
                   for k in range(i + 1, min(i + 6, len(rows)))]
            nxt = [v for v in nxt if v is not None]
            if nxt and sum(looks_like_date(v) for v in nxt) < max(1, len(nxt) // 2):
                continue
            others = [v for j, v in enumerate(row) if j != c and v is not None]
            if others:
                return i, c
    return None


def _bate_in(texts: list[str], code: str | None) -> str | None:
    for t in texts:
        b = norm_bate(t)
        if b in BATE_WORDS:
            return b
    if code:
        for t in texts:
            s = norm_symbol(t)
            if code in s:
                rest = s.replace(code, " ").strip(" -_,;:()[]")
                b = norm_bate(rest)
                if rest and b in BATE_WORDS:
                    return b
    return None


def _wide(sheet: Sheet, catalog: Catalog, preset: str) -> Detected | None:
    found = _date_start(sheet)
    if found is None:
        return None
    start, dc = found
    info = PRESET_INFO[preset]
    rows = sheet.rows
    labels: dict[int, str] = {}
    for r in range(start):
        for lc in (dc, 0):
            f = HEADER_FIELD.get(norm_header(_cell(rows[r], lc)))
            if f in LABEL_FIELDS:
                labels[r] = f
                break
    width = max((len(rows[k]) for k in range(start, min(len(rows), start + 50))), default=0)
    width = max([width] + [len(rows[r]) for r in range(start)])
    det = Detected("wide", sheet.name, start)
    columns: list[tuple[int, dict]] = []
    ignored: list[str] = []
    for j in range(width):
        if j == dc:
            continue
        cells = [(r, _cell(rows[r], j)) for r in range(start)]
        cells = [(r, v) for r, v in cells if v is not None]
        if not cells:
            continue
        lab = {labels[r]: _text(v) for r, v in cells if r in labels}
        texts = [str(v) for r, v in cells if r not in labels]
        sym, pool = lab.get("symbol"), None
        if sym:
            pool = catalog.candidates(sym)
            if not pool:
                det.unknown_symbols.add(sym)
                continue
        else:
            codes = [t for x in texts for t in code_tokens(x)]
            known = [c for c in codes if catalog.known(c)]
            if known:
                sym = known[0]
                pool = catalog.candidates(sym)
            else:
                exact = [x for x in texts if catalog.known(x)]
                alias = [h for x in texts for h in catalog.alias_hits(x)]
                if exact:
                    sym = norm_symbol(exact[0])
                    pool = catalog.candidates(sym)
                elif alias:
                    sym, pool = alias[0].symbol, alias
                elif codes:
                    det.unknown_symbols.update(codes)
                    continue
                elif info.get("symbol_headers") and texts:
                    det.unknown_symbols.add(norm_symbol(texts[-1]))
                    continue
                else:
                    ignored.append(" / ".join(texts)[:60] or sheet.ref(0, j))
                    continue
        bate = norm_bate(lab["bate"]) if lab.get("bate") else _bate_in(texts, norm_symbol(sym))
        columns.append((j, {"symbol": sym, "pool": pool, "bate": bate,
                            "currency": lab.get("currency"), "unit": lab.get("unit")}))
    if not columns and not det.unknown_symbols:
        return None
    if ignored and not info.get("ignore_unmatched"):
        more = f" و {len(ignored) - 10} ستون دیگر" if len(ignored) > 10 else ""
        det.problems.append((sheet.name, "این ستون‌ها نماد شناخته‌شده‌ای ندارند و خوانده نشدند: "
                             + "، ".join(ignored[:10]) + more))
    for i in range(start, len(rows)):
        row = rows[i]
        d = _cell(row, dc)
        for j, col in columns:
            v = _cell(row, j)
            if is_missing(v):
                continue
            det.cands.append(Cand(row_ref=sheet.ref(i, j), symbol=col["symbol"], bate=col["bate"],
                                  date_raw=d, value_raw=v, provider=info["provider"],
                                  currency=col["currency"], unit=col["unit"], pool=col["pool"]))
    return det


def _columns_found(sheets: list[Sheet]) -> list[str]:
    for s in sheets:
        for row in s.rows[:40]:
            cells = [str(v).strip() for v in row if v is not None and str(v).strip()]
            if len(cells) >= 2:
                return cells[:30]
    return []


def detect(sheets: list[Sheet], preset: str, catalog: Catalog) -> Detected:
    ordered = _order(sheets, preset)
    for sheet in ordered:
        for r in range(min(40, len(sheet.rows))):
            cols = _header_fields(sheet.rows[r])
            if "date" in cols and "symbol" in cols and any(f in cols for f in VALUE_FIELDS):
                return _long(sheet, r, cols, preset)
    for sheet in ordered:
        det = _wide(sheet, catalog, preset)
        if det is not None:
            return det
    cols = _columns_found(ordered)
    listed = "، ".join(f"«{c}»" for c in cols) if cols else "هیچ ستونی"
    raise GlobalImportError(
        f"ساختار فایل برای «{PRESET_INFO[preset]['name_fa']}» شناخته نشد. ستون‌های یافت‌شده: "
        f"{listed}. فایل باید یا ستون‌های نماد، تاریخ و مقدار (یا Low/Mid/High/Close) داشته "
        f"باشد، یا یک ستون تاریخ و برای هر نماد یک ستون.", 422, "layout")
