"""Resolve parsed Codal facts into monthly rows.

From the canonical letter of each company-month (the non-superseded one; if that
one is not parsed, the latest parsed version, noted in ``check_note``):

- ``company_month``: one-month production, sales quantity, amount (million rial)
  and rate per (product row, market). Market: «فروش داخلی» → domestic,
  «فروش صادراتی» → export, «درآمد ارائه خدمات» → other. Total rows, returns and
  discounts are not resolved.
- ``company_energy_month``: one-month quantity, rate and amount per energy row.
- ``company_input_month``: one-month raw-material purchases, origin domestic/import.

Rules:
- The rate is recomputed as amount × 10⁶ ÷ quantity; a reported rate more than
  0.5 % away is noted. Empty or zero quantities/amounts give a NULL rate.
- One-month values come from the one-month column (``derivation='month_column'``),
  cross-checked against the difference of this and the previous month's
  year-to-date (> 0.5 % noted). Without a one-month column they are derived from
  year-to-date differences (``derivation='ytd_diff'``; the first month of the fiscal
  year is the year-to-date itself).
- Quantities are converted to tons where the unit is تن / هزار تن / کیلوگرم (rates
  follow); other units are left as reported and named in ``check_note``.
- Product codes come from ``codal`` mapping rules: category ``PAS`` for sales rows,
  ``BRM`` for purchases (rules without category match both).
- Rows imported from the owner's own file (``company_month.import_id`` set) are kept: a
  rebuild deletes only collected rows and adds no collected row for the same company,
  month and market with the same raw name or the same product; ``remap`` leaves them alone.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from orechain.core.textnorm import normalize_fa
from orechain.mapping.rules import load_rules, match
from orechain.models import (CodalFact, CodalLetter, Company, CompanyEnergyMonth,
                             CompanyInputMonth, CompanyMonth)

TOL = 0.005
SALES_MARKETS = {"domestic": "domestic", "export": "export", "service": "other"}
INPUT_ORIGINS = {"domestic": "domestic", "import": "import"}


def unit_factor(unit: str | None) -> float | None:
    """Tons per reported unit, or None when the unit is not a known mass unit."""
    u = normalize_fa(unit).replace(" ", "")
    if u in ("تن", "تن(ton)", "ton", "tonne"):
        return 1.0
    if u in ("هزارتن",):
        return 1000.0
    if u in ("کیلوگرم", "کیلو", "kg"):
        return 0.001
    return None


def energy_carrier(name: str) -> str:
    t = normalize_fa(name)
    if "برق" in t:
        return "elec"
    if "گاز" in t:
        return "gas"
    if "آب" in t:
        return "water"
    return "other"


def _rel_diff(a: float, b: float) -> float:
    base = max(abs(a), abs(b))
    return 0.0 if base == 0 else abs(a - b) / base


def _rate(amount: float | None, qty: float | None) -> float | None:
    if amount is None or qty is None or qty <= 0 or amount <= 0:
        return None
    return amount * 1e6 / qty


@dataclass
class RowVals:
    """Values of one resolved row key in one letter: group -> measure -> value."""
    unit: str | None = None
    groups: dict[str, dict[str, float | None]] = field(default_factory=lambda: defaultdict(dict))
    merged: int = 0

    def get(self, group: str, measure: str) -> float | None:
        return self.groups.get(group, {}).get(measure)


@dataclass
class LetterData:
    letter: CodalLetter
    year_end_month: int | None
    sales: dict[tuple[str, str], RowVals]
    energy: dict[str, RowVals]
    inputs: dict[tuple[str, str], RowVals]
    has_month: dict[str, bool]
    unstated_market: set[str] = field(default_factory=set)


_ADDITIVE = ("prod_qty", "qty", "amount")


def _load_letter(session: Session, letter: CodalLetter) -> LetterData:
    facts = session.scalars(select(CodalFact).where(CodalFact.letter_id == letter.tracing_no)
                            .order_by(CodalFact.row_seq, CodalFact.id)).all()
    sales: dict[tuple[str, str], RowVals] = {}
    energy: dict[str, RowVals] = {}
    inputs: dict[tuple[str, str], RowVals] = {}
    has_month = defaultdict(bool)
    year_end = None
    seen_rows: dict[tuple, set] = defaultdict(set)
    unstated: set[str] = set()
    for f in facts:
        if f.table_alias == "META":
            if f.measure == "year_end_month" and f.value:
                year_end = int(f.value)
            continue
        label = f.row_label
        if label.startswith("جمع") or not f.col_group:
            continue
        alias = f.table_alias
        if alias == "Products":  # V1: market from the name suffix; none stated → domestic
            alias = "ProductionAndSales"
            if f.market is None:
                unstated.add(label)
            key, bucket = (SALES_MARKETS.get(f.market or "domestic", "domestic"), label), sales
        elif alias == "ProductionAndSales":
            if f.market not in SALES_MARKETS:
                continue
            key, bucket = (SALES_MARKETS[f.market], label), sales
        elif alias == "Energy":
            key, bucket = label, energy
        elif alias == "BuyRawMaterial":
            if f.market not in INPUT_ORIGINS:
                continue
            key, bucket = (INPUT_ORIGINS[f.market], label), inputs
        else:
            continue
        if f.col_group == "month":
            has_month[alias] = True
        rv = bucket.setdefault(key, RowVals())
        seen_rows[(alias, key)].add(f.row_seq)
        if f.measure in ("prod_qty", "qty") and rv.unit is None:
            rv.unit = f.unit
        g = rv.groups[f.col_group]
        if f.measure in _ADDITIVE and f.measure in g and len(seen_rows[(alias, key)]) > 1:
            if f.value is not None:
                g[f.measure] = (g[f.measure] or 0.0) + f.value
        elif f.measure == "rate" and f.measure in g and len(seen_rows[(alias, key)]) > 1:
            g[f.measure] = None  # merged rows: reported rate no longer meaningful
        else:
            g[f.measure] = f.value
    for (alias, key), seqs in seen_rows.items():
        bucket = {"ProductionAndSales": sales, "Energy": energy, "BuyRawMaterial": inputs}[alias]
        bucket[key].merged = len(seqs)
    return LetterData(letter, year_end, sales, energy, inputs, dict(has_month), unstated)


def _pick_letters(session: Session, company_id: int) -> dict[tuple[int, int], tuple[CodalLetter, str | None]]:
    letters = session.scalars(select(CodalLetter).where(
        CodalLetter.company_id == company_id, CodalLetter.period_months == 1,
        CodalLetter.jyear.is_not(None))).all()
    groups: dict[tuple[int, int], list[CodalLetter]] = defaultdict(list)
    for lt in letters:
        groups[(lt.jyear, lt.jmonth)].append(lt)
    chosen: dict[tuple[int, int], tuple[CodalLetter, str | None]] = {}
    for ym, group in groups.items():
        group.sort(key=lambda lt: (lt.publish_dt or "", lt.tracing_no))
        canonical = [lt for lt in group if lt.superseded_by is None] or group[-1:]
        canon = canonical[-1]
        if canon.parse_status == "parsed":
            chosen[ym] = (canon, None)
            continue
        parsed = [lt for lt in group if lt.parse_status == "parsed"]
        if parsed:
            chosen[ym] = (parsed[-1], f"canonical letter {canon.tracing_no} is "
                                      f"{canon.parse_status}; used earlier version "
                                      f"{parsed[-1].tracing_no}")
    return chosen


def _prev_month(y: int, m: int) -> tuple[int, int]:
    return (y, m - 1) if m > 1 else (y - 1, 12)


def _first_fiscal_month(year_end_month: int) -> int:
    return year_end_month % 12 + 1


class _Resolver:
    def __init__(self, session: Session, company: Company):
        self.s, self.company = session, company
        self.rules = load_rules(session, "codal")
        self.stats = defaultdict(int)

    def product(self, name: str, category: str) -> int | None:
        hit = match(self.rules, name=name, category=category, company_id=self.company.id)
        return hit[0] if hit else None

    def one_month(self, cur: LetterData, prev: LetterData | None, first_month: bool,
                  table: str, rv: RowVals, prev_rv: RowVals | None, measure: str,
                  notes: list[str], label: str) -> tuple[float | None, str]:
        """Return (value, derivation) for one measure."""
        ytd = rv.get("ytd", measure)
        if cur.has_month.get(table):
            val = rv.get("month", measure)
            # cross-check with year-to-date difference
            if first_month:
                diff = ytd
            elif prev is not None:
                prev_ytd = prev_rv.get("ytd", measure) if prev_rv else 0.0
                diff = None if ytd is None else ytd - (prev_ytd or 0.0)
            else:
                diff = None
            if diff is not None and (val or 0.0) != diff:
                v = val or 0.0
                if abs(v - diff) > 1 and _rel_diff(v, diff) > TOL:
                    amend = any((rv.get("amend", m) or 0) != 0 for m in _ADDITIVE)
                    notes.append(f"{label} month {v:,.0f} vs ytd diff {diff:,.0f}"
                                 + (" (letter has amendments)" if amend else ""))
            return val, "month_column"
        # no one-month column: derive
        if ytd is None:
            return None, "ytd_diff"
        if first_month:
            return ytd, "ytd_diff"
        corr = rv.get("ytd_corr", measure)
        if corr is not None:
            return ytd - corr, "ytd_diff"
        if prev is not None:
            prev_ytd = prev_rv.get("ytd", measure) if prev_rv else 0.0
            return ytd - (prev_ytd or 0.0), "ytd_diff"
        notes.append(f"{label}: no previous month to derive from")
        return None, "ytd_diff"

    def run(self) -> dict:
        s, cid = self.s, self.company.id
        s.execute(delete(CompanyMonth).where(CompanyMonth.company_id == cid,
                                             CompanyMonth.import_id.is_(None)))
        self.imported_names, self.imported_products = set(), set()
        for name, pid, market, y, m in s.execute(select(
                CompanyMonth.raw_name, CompanyMonth.product_id, CompanyMonth.market,
                CompanyMonth.jyear, CompanyMonth.jmonth).where(CompanyMonth.company_id == cid)):
            self.imported_names.add((name, market, y, m))
            if pid is not None:
                self.imported_products.add((pid, market, y, m))
        s.execute(delete(CompanyEnergyMonth).where(CompanyEnergyMonth.company_id == cid))
        s.execute(delete(CompanyInputMonth).where(CompanyInputMonth.company_id == cid))
        chosen = _pick_letters(s, cid)
        data = {ym: _load_letter(s, lt) for ym, (lt, _) in chosen.items()}
        for ym in sorted(data):
            cur = data[ym]
            pick_note = chosen[ym][1]
            fye = cur.year_end_month or self.company.fiscal_year_end_month or 12
            first = ym[1] == _first_fiscal_month(fye)
            prev = data.get(_prev_month(*ym)) if not first else None
            self._sales(ym, cur, prev, first, pick_note)
            self._energy(ym, cur, prev, first)
            self._inputs(ym, cur, prev, first)
            self.stats["months"] += 1
        s.flush()
        return dict(self.stats)

    def _sales(self, ym, cur: LetterData, prev, first, pick_note) -> None:
        t = "ProductionAndSales"
        for (market, name), rv in cur.sales.items():
            notes: list[str] = [pick_note] if pick_note else []
            prv = prev.sales.get((market, name)) if prev else None
            p, der = self.one_month(cur, prev, first, t, rv, prv, "prod_qty", notes, "production")
            q, _ = self.one_month(cur, prev, first, t, rv, prv, "qty", notes, "sales qty")
            a, _ = self.one_month(cur, prev, first, t, rv, prv, "amount", notes, "amount")
            reported = rv.get("month", "rate") if der == "month_column" else None
            factor = unit_factor(rv.unit)
            if factor is None:
                if rv.unit:
                    notes.append(f"unit {rv.unit!r} kept as reported (not tons)")
            elif factor != 1.0:
                p = p * factor if p is not None else None
                q = q * factor if q is not None else None
                reported = reported / factor if reported else reported
                notes.append(f"unit {rv.unit!r} converted to tons")
            rate = _rate(a, q)
            if rate and reported and _rel_diff(rate, reported) > TOL:
                notes.append(f"reported rate {reported:,.0f} vs computed {rate:,.0f}")
            if a and a > 0 and not (q and q > 0):
                notes.append("amount without sales quantity")
            if rv.merged > 1:
                notes.append(f"{rv.merged} rows with this name merged")
            if name in cur.unstated_market:
                notes.append("market not stated in this report format; taken as domestic")
            pid = self.product(name, "PAS")
            if (name, market, *ym) in self.imported_names or \
                    (pid is not None and (pid, market, *ym) in self.imported_products):
                self.stats["kept_imported"] += 1
                continue
            self.s.add(CompanyMonth(
                company_id=self.company.id, product_id=pid, raw_name=name,
                market=market, jyear=ym[0], jmonth=ym[1], prod_qty=p, sales_qty=q,
                sales_amount=a, rate=rate, derivation=der, check_note="; ".join(notes) or None,
                letter_id=cur.letter.tracing_no))
            self.stats["company_month"] += 1
            if notes and not (pick_note and len(notes) == 1):
                self.stats["noted"] += 1

    def _energy(self, ym, cur: LetterData, prev, first) -> None:
        t = "Energy"
        for name, rv in cur.energy.items():
            notes: list[str] = []
            prv = prev.energy.get(name) if prev else None
            q, _ = self.one_month(cur, prev, first, t, rv, prv, "qty", notes, "qty")
            a, _ = self.one_month(cur, prev, first, t, rv, prv, "amount", notes, "amount")
            rate = _rate(a, q)
            if rate is None and cur.has_month.get(t):
                r = rv.get("month", "rate")
                rate = r if r else None
            self.s.add(CompanyEnergyMonth(
                company_id=self.company.id, carrier=energy_carrier(name), raw_name=name,
                unit=rv.unit, jyear=ym[0], jmonth=ym[1], qty=q, rate=rate, amount=a,
                letter_id=cur.letter.tracing_no))
            self.stats["company_energy_month"] += 1

    def _inputs(self, ym, cur: LetterData, prev, first) -> None:
        t = "BuyRawMaterial"
        for (origin, name), rv in cur.inputs.items():
            notes: list[str] = []
            prv = prev.inputs.get((origin, name)) if prev else None
            q, _ = self.one_month(cur, prev, first, t, rv, prv, "qty", notes, "qty")
            a, _ = self.one_month(cur, prev, first, t, rv, prv, "amount", notes, "amount")
            unit = rv.unit
            factor = unit_factor(unit)
            if factor is not None and factor != 1.0 and q is not None:
                q, unit = q * factor, "تن"
            rate = _rate(a, q)
            self.s.add(CompanyInputMonth(
                company_id=self.company.id, raw_name=name, product_id=self.product(name, "BRM"),
                origin=origin, unit=unit, jyear=ym[0], jmonth=ym[1], qty=q, rate=rate, amount=a,
                letter_id=cur.letter.tracing_no))
            self.stats["company_input_month"] += 1


def resolve_company(session: Session, company: Company) -> dict:
    """Rebuild all resolved monthly rows of one company. Flushes, does not commit."""
    return _Resolver(session, company).run()


# --- mapping helpers for other workers -----------------------------------

def remap(session: Session) -> dict:
    """Re-apply ``codal`` mapping rules to resolved sales and purchase rows. Flushes."""
    rules = load_rules(session, "codal")
    out = {}
    for model, cat in ((CompanyMonth, "PAS"), (CompanyInputMonth, "BRM")):
        mapped = unmapped = changed = 0
        q = select(model)
        if model is CompanyMonth:
            q = q.where(CompanyMonth.import_id.is_(None))  # own-file rows keep their product
        for row in session.scalars(q):
            hit = match(rules, name=row.raw_name, category=cat, company_id=row.company_id)
            pid = hit[0] if hit else None
            if pid != row.product_id:
                row.product_id = pid
                changed += 1
            if pid is None:
                unmapped += 1
            else:
                mapped += 1
        out[model.__tablename__] = {"mapped": mapped, "unmapped": unmapped, "changed": changed}
    session.flush()
    return out


def unmapped_codal(session: Session, limit: int = 100) -> list[dict]:
    """Distinct raw names without a product, most frequent first.

    Each item: ``{table, ticker, raw_name, market, rows, last_period}``.
    """
    items: list[dict] = []
    for model, side_col, table in ((CompanyMonth, CompanyMonth.market, "company_month"),
                                   (CompanyInputMonth, CompanyInputMonth.origin,
                                    "company_input_month")):
        q = (select(Company.ticker, model.raw_name, side_col, func.count(),
                    func.max(model.jyear * 100 + model.jmonth))
             .join(Company, Company.id == model.company_id)
             .where(model.product_id.is_(None))
             .group_by(Company.ticker, model.raw_name, side_col))
        for ticker, name, side, n, last in session.execute(q):
            items.append({"table": table, "ticker": ticker, "raw_name": name, "market": side,
                          "rows": n, "last_period": f"{last // 100:04d}/{last % 100:02d}"})
    items.sort(key=lambda d: (-d["rows"], d["ticker"], d["raw_name"]))
    return items[:limit]
