"""Extract the embedded ``var datasource = {…};`` JSON from a Codal report page and
describe its structure.

Columns are located by **header text**, never by position: in each table the
header rows are read, group headers (with ``colSpan``) are tied to the measure
headers beneath them through ``columnSequence``, and every data column gets a
``(group, measure)`` pair.

Group keys (letter used in the signature):
    P ytd_prev   year-to-date up to the previous month (as first reported)
    A amend      corrections to that year-to-date («اصلاحات»)
    C ytd_corr   year-to-date up to the previous month, corrected («اصلاح شده»)
    M month      the one-month period («دوره یک ماهه»)
    Y ytd        year-to-date up to this period end
    L last       same year-to-date one year earlier
    F forecast   remaining forecast to fiscal year end
    S status     product status column (text)
    N note       free-text explanation column
Measure keys (letter): p prod_qty, q qty (sales quantity / purchased or consumed
quantity), r rate, a amount, f fx_amount. Unknown headers become ``?`` so the
signature is never accepted by accident.

Signature: tables in their ``sequence`` order, each ``ABBR[groups:measures|…]`` with
consecutive groups of identical measures run together, e.g.
``PAS[P:pqra|A:pqa|CMYL:pqra|S];BRM[PACMYL:qra];ENE[PACMYL:qra|F:q|N];SUC[PACMYLF:fra];DSC``.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from dataclasses import dataclass, field

from orechain.core.textnorm import normalize_fa

SIG_MAX = 128  # codal_letter.format_sig is String(128)

TABLE_ABBR = {
    "ProductionAndSales": "PAS",
    "Products": "PRD",            # V1 (1397-1398): production & sales, market in the name
    "BuyRawMaterial": "BRM",
    "Energy": "ENE",
    "SourceUsesCurrency": "SUC",
    "ProductMonthlyActivityDesc1": "DSC",
}
GROUP_NAMES = {"P": "ytd_prev", "A": "amend", "C": "ytd_corr", "M": "month", "Y": "ytd",
               "L": "last", "F": "forecast", "S": "status", "N": "note", "?": "unknown"}
MEASURE_NAMES = {"p": "prod_qty", "q": "qty", "r": "rate", "a": "amount", "f": "fx_amount",
                 "?": "unknown"}

_DATE_RE = re.compile(r"(\d{4})/(\d{1,2})/(\d{1,2})")


def extract_datasource(html: str) -> dict | None:
    """The ``var datasource`` JSON object, or None when the page has none."""
    i = html.find("var datasource")
    if i < 0:
        return None
    j = html.find("{", i)
    if j < 0:
        return None
    try:
        obj, _ = json.JSONDecoder().raw_decode(html, j)
    except json.JSONDecodeError:
        return None
    return obj if isinstance(obj, dict) else None


def _ym(text: str) -> tuple[int, int] | None:
    m = _DATE_RE.search(text or "")
    return (int(m.group(1)), int(m.group(2))) if m else None


def classify_group(text: str, period_end: tuple[int, int] | None) -> str:
    t = normalize_fa(text)
    if "اصلاح شده" in t:
        return "C"
    if "اصلاحات" in t:
        return "A"
    if "ماهه" in t:
        return "M"
    if "مانده" in t or "برآورد" in t or "پیش بینی" in t or "پیشبینی" in t:
        return "F"
    if "توضیح" in t:
        return "N"
    if "وضعیت" in t:
        return "S"
    if "ابتدای" in t:
        ym = _ym(t)
        if ym is None or period_end is None:
            return "?"
        if ym == period_end:
            return "Y"
        if ym == (period_end[0] - 1, period_end[1]):
            return "L"
        return "P"
    return "?"


def classify_measure(text: str) -> str:
    t = normalize_fa(text)
    if "تولید" in t:
        return "p"
    if "مبلغ ارزی" in t:
        return "f"
    if "نرخ" in t:
        return "r"
    if "مبلغ" in t:
        return "a"
    if "تعداد" in t or "مقدار" in t:
        return "q"
    return "?"


_LABELS = (  # (substring, label kind); order matters
    ("نام محصول", "name"), ("نوع انرژی", "name"), ("شرح", "name"), ("منابع ارزی", "name"),
    ("واحد", "unit"), ("نوع ارز", "unit"), ("صنعت", "aux"), ("طبقه بندی", "aux"),
)


def classify_label(text: str) -> str | None:
    t = normalize_fa(text)
    for sub, kind in _LABELS:
        if t.startswith(sub):
            return kind
    return None


@dataclass
class Column:
    seq: int
    group: str            # letter
    measure: str          # letter, "" for text-only columns (S, N)
    group_text: str = ""
    measure_text: str = ""


@dataclass
class TableLayout:
    alias: str
    abbr: str
    sequence: int
    label_cols: dict[str, int] = field(default_factory=dict)   # kind -> columnSequence
    aux_cols: list[int] = field(default_factory=list)
    columns: dict[int, Column] = field(default_factory=dict)   # columnSequence -> Column
    header_rows: list[int] = field(default_factory=list)
    rows: dict[int, dict[int, dict]] = field(default_factory=dict)  # rowSeq -> colSeq -> cell
    problems: list[str] = field(default_factory=list)

    def signature(self) -> str:
        if not self.columns:
            return self.abbr
        order: list[tuple[str, str]] = []
        seen: dict[str, str] = {}
        for col in sorted(self.columns.values(), key=lambda c: c.seq):
            if col.group not in seen:
                seen[col.group] = ""
                order.append((col.group, ""))
            seen[col.group] += col.measure
        parts: list[tuple[str, str]] = []
        for g, _ in order:
            m = seen[g]
            if parts and parts[-1][1] == m and m:
                parts[-1] = (parts[-1][0] + g, m)
            else:
                parts.append((g, m))
        body = "|".join(f"{g}:{m}" if m else g for g, m in parts)
        return f"{self.abbr}[{body}]"

    def group_col(self, group: str, measure: str) -> int | None:
        for col in self.columns.values():
            if col.group == group and col.measure == measure:
                return col.seq
        return None


@dataclass
class Layout:
    period_end: str | None
    year_end: str | None
    title: str
    tables: dict[str, TableLayout]

    @property
    def signature(self) -> str:
        tabs = sorted(self.tables.values(), key=lambda t: (t.sequence, t.alias))
        sig = ";".join(t.signature() for t in tabs)
        if len(sig) > SIG_MAX:
            digest = hashlib.sha1(sig.encode("utf-8")).hexdigest()[:10]
            sig = sig[:SIG_MAX - 12] + "~" + digest
        return sig

    @property
    def problems(self) -> list[str]:
        return [f"{t.alias}: {p}" for t in self.tables.values() for p in t.problems]


def _abbr(alias: str) -> str:
    if alias in TABLE_ABBR:
        return TABLE_ABBR[alias]
    caps = "".join(ch for ch in alias if ch.isupper() or ch.isdigit())
    return caps or alias[:4]


def _table_layout(tb: dict, period_end: tuple[int, int] | None) -> TableLayout:
    alias = tb.get("aliasName") or f"table{tb.get('code')}"
    lay = TableLayout(alias=alias, abbr=_abbr(alias), sequence=int(tb.get("sequence") or 0))
    rows: dict[int, dict[int, dict]] = defaultdict(dict)
    header: dict[int, dict[int, dict]] = defaultdict(dict)
    for c in tb.get("cells") or []:
        r, col = int(c.get("rowSequence") or 0), int(c.get("columnSequence") or 0)
        if (c.get("cellGroupName") or "") == "Header":
            header[r][col] = c
        else:
            rows[r][col] = c
    lay.rows = dict(rows)
    lay.header_rows = sorted(header)
    if not header:
        return lay
    top_r = lay.header_rows[0]
    bottom = header[lay.header_rows[1]] if len(lay.header_rows) > 1 else {}
    if len(lay.header_rows) > 2:
        lay.problems.append(f"{len(lay.header_rows)} header rows")
    for col, c in sorted(header[top_r].items()):
        span = int(c.get("colSpan") or 1)
        text = normalize_fa(c.get("value"))
        label = classify_label(text) if span == 1 or not bottom else None
        if label is None and span > 1 and bottom:
            # a label spanning several columns (e.g. «شرح» over name + unit): labels below
            sub = [bottom.get(k) for k in range(col, col + span)]
            if all(s is not None and classify_label(s.get("value")) for s in sub) \
                    and classify_label(text):
                for k in range(col, col + span):
                    kind = classify_label(bottom[k].get("value"))
                    lay.label_cols.setdefault(kind, k) if kind != "aux" else lay.aux_cols.append(k)
                continue
        if label is not None:
            if label == "aux":
                lay.aux_cols.append(col)
            else:
                lay.label_cols.setdefault(label, col)
            continue
        g = classify_group(text, period_end)
        for k in range(col, col + span):
            sub = bottom.get(k)
            if sub is None:
                m = "" if g in ("S", "N") else "?"
            else:
                m = classify_measure(sub.get("value"))
            if g == "?" or m == "?":
                lay.problems.append(f"unclassified header col {k}: {text!r} / "
                                    f"{normalize_fa(sub.get('value')) if sub else ''!r}")
            lay.columns[k] = Column(k, g, m, text, normalize_fa(sub.get("value")) if sub else "")
    # bottom-row labels not under any top header (e.g. «نام محصول», «واحد» under «شرح»)
    for col, c in bottom.items():
        if col in lay.columns or col in lay.label_cols.values() or col in lay.aux_cols:
            continue
        kind = classify_label(c.get("value"))
        if kind == "aux":
            lay.aux_cols.append(col)
        elif kind:
            lay.label_cols.setdefault(kind, col)
    if lay.columns and "name" not in lay.label_cols:
        lay.problems.append("no name column")
    return lay


def analyze(ds: dict) -> Layout:
    period_end = ds.get("periodEndToDate") or ""
    pe = _ym(normalize_fa(period_end))
    tables: dict[str, TableLayout] = {}
    for sheet in ds.get("sheets") or []:
        for tb in sheet.get("tables") or []:
            lay = _table_layout(tb, pe)
            tables[lay.alias] = lay
    return Layout(period_end=normalize_fa(period_end) or None,
                  year_end=normalize_fa(ds.get("yearEndToDate")) or None,
                  title=normalize_fa(ds.get("title_Fa")), tables=tables)
