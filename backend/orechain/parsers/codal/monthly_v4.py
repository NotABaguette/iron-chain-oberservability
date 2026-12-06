"""Parser for the embedded-JSON monthly activity report of producers
(«گزارش فعالیت ماهانه تولیدی», datasource title «… - V4» and kin).

It accepts only the structural signatures listed in ``ACCEPTS`` (see
``detect.py`` for the notation). Every labelled body cell of every table whose
columns were all classified is written as a long-format fact.
"""
from __future__ import annotations

from orechain.core.textnorm import normalize_fa, to_number
from orechain.parsers.codal.detect import GROUP_NAMES, MEASURE_NAMES, Layout, TableLayout

NAME = "monthly_v4"

# Signatures whose structure has been inspected by hand and is understood.
ACCEPTS: dict[str, str] = {
    # Khuzestan Steel 1405/08 (tracing 1643680): one-month group, amendments, last year,
    # energy with forecast and note columns, currency sources/uses.
    "PAS[P:pqra|A:pqa|CMYL:pqra|S];BRM[PACMYL:qra];ENE[PACMYL:qra|F:q|N];SUC[PACMYLF:fra];DSC":
        "V4 producer report, 2-row headers, one-month group present",
    # Khuzestan Steel 1402/04–1403/05 («… - V3»): same production/sales layout; no
    # raw-material or currency tables; last-year energy group has quantity and amount only.
    "PAS[P:pqra|A:pqa|CMYL:pqra|S];ENE[PACMY:qra|L:qa|F:q|N];DSC":
        "V3 producer report without purchases/currency tables",
    # Khuzestan Steel 1399/01–1401/06 («… - V2»): production/sales table only.
    "PAS[P:pqra|A:pqa|CMYL:pqra|S];DSC":
        "V2 producer report, production/sales only",
    # Khuzestan Steel 1397/03–1398/12 («… - V1»): table «Products», no last-year group,
    # no market sections — the market is the name suffix («داخلی» / «صادراتی»).
    "PRD[P:pqra|A:pqa|CMY:pqra];DSC":
        "V1 producer report, market in product name",
}

# At least one production/sales table must be present.
SALES_TABLES = ("ProductionAndSales", "Products")


def accepts(signature: str) -> bool:
    return signature in ACCEPTS


def _section(alias: str, label: str) -> str | None:
    t = normalize_fa(label)
    if alias == "ProductionAndSales":
        if "داخلی" in t:
            return "domestic"
        if "صادرات" in t:
            return "export"
        if "خدمات" in t:
            return "service"
        if "برگشت" in t:
            return "returns"
    elif alias == "BuyRawMaterial":
        if "وارداتی" in t:
            return "import"
        if "داخلی" in t:
            return "domestic"
    elif alias == "SourceUsesCurrency":
        if "مصارف" in t:
            return "uses"
        if "منابع" in t:
            return "sources"
    return t[:32] or None


def _split_market_suffix(name: str) -> tuple[str, str | None]:
    """V1 rows carry the market in the name: «بلوم و بیلت صادراتی» → («بلوم و بیلت», export).
    Rows without a suffix get market None (the resolver treats them as domestic, noted)."""
    for suffix, market in (("صادراتی", "export"), ("داخلی", "domestic")):
        if name.endswith(suffix) and len(name) > len(suffix):
            return name[: -len(suffix)].strip(" -،,"), market
    return name, None


def _initial_section(alias: str) -> str | None:
    return "sources" if alias == "SourceUsesCurrency" else None


def _unit_for(measure: str, row_unit: str) -> str | None:
    if measure in ("p", "q", "f"):
        return row_unit[:64] or None
    if measure == "r":
        return f"rial/{row_unit}"[:64] if row_unit else "rial"
    if measure == "a":
        return "million_rial"
    return None


def table_facts(lay: TableLayout) -> tuple[list[dict], list[str]]:
    """Long-format facts of one table plus notes about skipped content."""
    facts: list[dict] = []
    notes: list[str] = []
    if not lay.columns or lay.problems:
        return facts, notes
    name_col = lay.label_cols.get("name")
    unit_col = lay.label_cols.get("unit")
    data_cols = sorted(c for c, col in lay.columns.items() if col.measure)
    section = _initial_section(lay.alias)
    for r in sorted(lay.rows):
        cells = lay.rows[r]
        name = normalize_fa((cells.get(name_col) or {}).get("value")) if name_col else ""
        raw_vals = {c: normalize_fa((cells.get(c) or {}).get("value")) for c in data_cols}
        if not name:
            nonzero = [v for v in raw_vals.values() if v not in ("", "0")]
            if nonzero:
                notes.append(f"{lay.alias} row {r}: values without a label skipped")
            continue
        row_type = (cells.get(name_col) or {}).get("rowTypeName") or ""
        if (row_type == "FixedRow" and all(v == "" for v in raw_vals.values())
                and not name.startswith("جمع")):
            section = _section(lay.alias, name.rstrip(":").strip())
            continue
        unit = normalize_fa((cells.get(unit_col) or {}).get("value")) if unit_col else ""
        market = section
        if lay.alias in SALES_TABLES and not name.startswith("جمع"):
            base, suffix_market = _split_market_suffix(name)
            if suffix_market is not None and market in (None, suffix_market):
                name, market = base, suffix_market
        if lay.aux_cols:  # energy: industry / classification
            aux = " / ".join(normalize_fa((cells.get(c) or {}).get("value")) for c in lay.aux_cols)
            market = aux.strip(" /")[:32] or None
        for c in data_cols:
            col = lay.columns[c]
            try:
                value = to_number(raw_vals[c])
            except ValueError:
                notes.append(f"{lay.alias} row {r} col {c}: not a number {raw_vals[c]!r}")
                value = None
            facts.append({
                "table_alias": lay.alias, "row_label": name, "market": market,
                "col_group": GROUP_NAMES[col.group], "measure": MEASURE_NAMES[col.measure],
                "value": value, "unit": _unit_for(col.measure, unit), "row_seq": r,
            })
    return facts, notes


def parse(layout: Layout) -> tuple[list[dict], list[str]]:
    """Facts for every table of an accepted layout, plus notes."""
    facts: list[dict] = []
    notes: list[str] = []
    if not any(a in layout.tables for a in SALES_TABLES):
        raise ValueError("no production/sales table")
    for lay in layout.tables.values():
        f, n = table_facts(lay)
        facts.extend(f)
        notes.extend(n)
    # metadata facts: the letter's own period end and fiscal year end
    for measure, text in (("period_end", layout.period_end), ("year_end", layout.year_end)):
        if text and len(text) >= 7 and text[:4].isdigit():
            facts.append({"table_alias": "META", "row_label": text, "market": None,
                          "col_group": None, "measure": f"{measure}_month",
                          "value": float(int(text[5:7])), "unit": None, "row_seq": 0})
    return facts, notes
