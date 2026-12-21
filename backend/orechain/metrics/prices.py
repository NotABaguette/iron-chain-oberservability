"""Product prices per source, on the Jalali month grid (and trade-day grid).

- **ime**: benchmark rows only, rial trades only, volume-weighted
  ``Σ price_avg·qty ÷ Σ qty``; rows with zero/NULL quantity or price are ignored.
  The contract types are those the product's benchmark rule allows (seeds/mapping_ime.yaml:
  e.g. billet نقدی only, rebar نقدی and سلف). Settlement groups («نوع تسویه», see
  ``core.settlement``) are never averaged together: every default figure uses the product's
  headline group (``Product.ime_settlement``); a month without headline lots is empty. A month
  in which none of the product's benchmark lots has a settlement label (old history) uses the
  unlabelled lots as its headline; ``headline_breaks`` marks where that history ends.
- **codal**: tracked companies' *domestic* ``company_month`` rows,
  ``Σ amount·10⁶ ÷ Σ sales_qty`` (rows with a positive amount and quantity).
- **bazaar / global**: monthly (or daily) mean of ``price_obs`` after converting
  ``inc_vat`` to ex-VAT (``common.VAT_TABLE``) and USD observations to rial with that
  day's free-market rate (for ``unit=usd``: USD kept, rial ÷ that day's rate).
- **global** for a product with a chain series (``seeds/global_series.yaml``) whose primary
  instrument has values: those values instead (``globaldata.chain``), converted with the
  free dollar of the same day (monthly instruments: of the month); a Jalali month with a
  spec break uses only the values from the break on.

USD for ime/codal: monthly rial ÷ monthly mean free close; daily rial ÷ that day's
close (carried forward over non-trading days).
"""
from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from orechain.core import clock
from orechain.core.jalali import jdate_str
from orechain.core import settlement as stl
from orechain.core.textnorm import normalize_fa
from orechain.metrics.common import (cached, daily_fx, div, fx_monthly, grid_for, num,
                                     product_maps, vat_rate, ym)
from orechain.models import Company, CompanyMonth, ImeTrade, PriceObs

SOURCES = ("ime", "codal", "bazaar", "global")
RIAL_NAMES = {"ریال", "rial", "irr", ""}
KHUZESTAN = "فخوز"
REFS = ("codal_domestic", "codal_export", "codal_blend", "ime_billet")
REF_NAMES = {
    "codal_domestic": "نرخ شمش فولاد خوزستان (کدال، داخلی)",
    "codal_export": "نرخ شمش فولاد خوزستان (کدال، صادراتی)",
    "codal_blend": "نرخ شمش فولاد خوزستان (کدال، میانگین داخلی و صادراتی)",
    "ime_billet": "میانگین وزنی شمش در بورس کالا",
}
SOURCE_NAMES = {"ime": "بورس کالا", "codal": "کدال", "bazaar": "بازار آزاد",
                "global": "قیمت جهانی"}


# --- IME ---------------------------------------------------------------------------

def _is_rial(currency: str | None) -> bool:
    return currency is None or normalize_fa(currency).lower() in RIAL_NAMES


SETTLEMENTS = ("headline", *stl.GROUPS)
LOT_COLUMNS = ["product", "gdate", "jdate", "ym", "price", "qty", "settlement", "headline"]


def check_settlement(settlement: str) -> str:
    if settlement not in SETTLEMENTS:
        raise ValueError(f"settlement must be one of {', '.join(SETTLEMENTS)}: {settlement!r}")
    return settlement


@cached
def ime_lots(session: Session) -> pd.DataFrame:
    """Every usable benchmark lot: product, gdate, jdate, ym, price, qty, settlement (group),
    headline (bool: counts in the product's headline figure)."""
    id2code, by_code = product_maps(session)
    rows = session.execute(select(
        ImeTrade.product_id, ImeTrade.gdate, ImeTrade.jdate, ImeTrade.jyear, ImeTrade.jmonth,
        ImeTrade.price_avg, ImeTrade.qty, ImeTrade.currency, ImeTrade.settlement).where(
        ImeTrade.is_benchmark.is_(True), ImeTrade.product_id.is_not(None),
        ImeTrade.qty > 0, ImeTrade.price_avg > 0)).all()
    recs = [(id2code.get(pid), g, jd, ym(y, m), float(p), float(q), stl.group_of(st))
            for pid, g, jd, y, m, p, q, cur, st in rows if _is_rial(cur) and pid in id2code]
    df = pd.DataFrame(recs, columns=LOT_COLUMNS[:-1])
    if df.empty:
        return pd.DataFrame(columns=LOT_COLUMNS)
    df["headline"] = mark_headline(df, by_code)
    return df


def mark_headline(df: pd.DataFrame, by_code: dict[str, dict]) -> pd.Series:
    """Per lot (columns product, ym, settlement group): does it count in the product's
    headline figure? Its group is the product's headline group, or it is unlabelled in a
    month in which none of the product's lots has a label."""
    if df.empty:
        return pd.Series([], dtype=bool)
    head = df["product"].map({c: p["ime_settlement"] for c, p in by_code.items()})
    labelled = df["settlement"] != stl.UNKNOWN
    pm = df["product"] + "|" + df["ym"]
    has_label = pm.isin(set(pm[labelled]))
    return ((df["settlement"] == head) | (~labelled & ~has_label)).astype(bool)


@cached
def ime_trades(session: Session, settlement: str = "headline") -> pd.DataFrame:
    """Usable benchmark trades of one settlement selection: product, gdate, jdate, ym, price,
    qty. ``headline`` (default): the product's headline group (plus unlabelled lots of months
    without any label); ``cash`` / ``credit`` / ``unknown``: that group only."""
    df = ime_lots(session)
    sel = df["headline"].astype(bool) if check_settlement(settlement) == "headline" \
        else df["settlement"] == settlement
    return df[sel][["product", "gdate", "jdate", "ym", "price", "qty"]].reset_index(drop=True)


def headline_unlabelled_months(session: Session) -> dict[str, set[str]]:
    """product -> months whose headline figure comes from unlabelled lots."""
    df = ime_lots(session)
    d = df[df["headline"].astype(bool) & (df["settlement"] == stl.UNKNOWN)]
    out: dict[str, set[str]] = {}
    for p, m in zip(d["product"], d["ym"]):
        out.setdefault(p, set()).add(m)
    return out


def headline_breaks(keys: list[str], unlabelled: set[str]) -> list[dict]:
    """Points of a sorted month/day grid (``keys``) where unlabelled history ends: the first
    key with headline data after a run of keys whose headline came from unlabelled lots."""
    out, prev = [], False
    for k in keys:
        cur = k[:7] in unlabelled
        if prev and not cur:
            out.append({"x": k, "reason_fa": stl.BREAK_REASON_FA})
        prev = cur
    return out


def _weighted(df: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame(columns=[*keys, "price", "volume"])
    d = df.assign(pv=df["price"] * df["qty"])
    g = d.groupby(keys, as_index=False).agg(pv=("pv", "sum"), volume=("qty", "sum"))
    g["price"] = g["pv"] / g["volume"]
    return g[[*keys, "price", "volume"]]


@cached
def ime_monthly(session: Session, settlement: str = "headline") -> pd.DataFrame:
    """product, ym, price (rial/t, volume-weighted), volume (t)."""
    return _weighted(ime_trades(session, settlement), ["product", "ym"])


@cached
def ime_daily(session: Session, settlement: str = "headline") -> pd.DataFrame:
    """product, jdate, gdate, price, volume per trade day."""
    return _weighted(ime_trades(session, settlement), ["product", "jdate", "gdate"])


def ime_last_week(session: Session, today: date | None = None,
                  settlement: str = "headline") -> dict[str, tuple[float, str]]:
    """product → (weighted price over the 7 days ending today, last trade day in that window)."""
    today = today or clock.tehran_date()
    df = ime_trades(session, settlement)
    if df.empty:
        return {}
    start = today - timedelta(days=6)
    w = df[(df["gdate"] >= start) & (df["gdate"] <= today)]
    out: dict[str, tuple[float, str]] = {}
    for prod, g in w.groupby("product"):
        out[prod] = (float((g["price"] * g["qty"]).sum() / g["qty"].sum()), str(g["jdate"].max()))
    return out


# --- Codal -------------------------------------------------------------------------

@cached
def company_rows(session: Session) -> pd.DataFrame:
    """Resolved company_month rows with ticker, profile, tracked flag and product code."""
    id2code, _ = product_maps(session)
    rows = session.execute(select(
        Company.ticker, Company.name_fa, Company.profile, Company.tracked,
        CompanyMonth.raw_name, CompanyMonth.product_id, CompanyMonth.market,
        CompanyMonth.jyear, CompanyMonth.jmonth, CompanyMonth.prod_qty, CompanyMonth.sales_qty,
        CompanyMonth.sales_amount, CompanyMonth.letter_id)
        .join(Company, Company.id == CompanyMonth.company_id)).all()
    recs = [(t, n, pr, bool(tr), raw, id2code.get(pid), mk, ym(y, m), y, m, pq, sq, sa, lt)
            for t, n, pr, tr, raw, pid, mk, y, m, pq, sq, sa, lt in rows]
    return pd.DataFrame(recs, columns=["ticker", "name_fa", "profile", "tracked", "raw_name",
                                       "product", "market", "ym", "jyear", "jmonth",
                                       "prod_qty", "sales_qty", "amount", "letter_id"])


def production_once(df: pd.DataFrame) -> pd.DataFrame:
    """Production per ticker, product and month, each product row counted once.

    A company-product row may repeat its production on both the domestic and the
    export sales row; take the largest value per (ticker, raw_name, month) across
    markets, then add up raw names that map to the same product.
    """
    d = df[df["product"].notna() & df["prod_qty"].notna()]
    if d.empty:
        return pd.DataFrame(columns=["ticker", "product", "ym", "prod_qty"])
    per_row = d.groupby(["ticker", "raw_name", "product", "ym"], as_index=False)["prod_qty"].max()
    return per_row.groupby(["ticker", "product", "ym"], as_index=False)["prod_qty"].sum()


def _rate_frame(df: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    d = df[(df["sales_qty"].fillna(0) > 0) & (df["amount"].fillna(0) > 0)]
    if d.empty:
        return pd.DataFrame(columns=[*keys, "amount", "qty", "price"])
    g = d.groupby(keys, as_index=False).agg(amount=("amount", "sum"), qty=("sales_qty", "sum"))
    g["price"] = g["amount"] * 1e6 / g["qty"]
    return g


@cached
def codal_monthly(session: Session) -> pd.DataFrame:
    """product, ym, price, volume from tracked companies' domestic sales."""
    df = company_rows(session)
    d = df[(df["tracked"]) & (df["market"] == "domestic") & df["product"].notna()]
    g = _rate_frame(d, ["product", "ym"])
    if g.empty:
        return pd.DataFrame(columns=["product", "ym", "price", "volume"])
    return g.rename(columns={"qty": "volume"})[["product", "ym", "price", "volume"]]


@cached
def khuzestan_billet(session: Session) -> list[dict]:
    """Per month: domestic/export amount & qty, rates, blend, production, letter id."""
    df = company_rows(session)
    d = df[(df["ticker"] == KHUZESTAN) & (df["product"] == "billet")]
    if d.empty:
        return []
    out: dict[str, dict] = {}
    for (month, market), g in d.groupby(["ym", "market"]):
        ok = g[(g["sales_qty"].fillna(0) > 0) & (g["amount"].fillna(0) > 0)]
        row = out.setdefault(month, {"ym": month, "dom_amount": None, "dom_qty": None,
                                     "exp_amount": None, "exp_qty": None, "letter_id": None})
        if market in ("domestic", "export") and not ok.empty:
            pre = "dom" if market == "domestic" else "exp"
            row[f"{pre}_amount"] = float(ok["amount"].sum())
            row[f"{pre}_qty"] = float(ok["sales_qty"].sum())
        lt = g["letter_id"].dropna()
        if not lt.empty and row["letter_id"] is None:
            row["letter_id"] = int(lt.iloc[0])
    prod = production_once(d)
    prod_by = dict(zip(prod["ym"], prod["prod_qty"]))
    rows = []
    for month in sorted(out):
        r = out[month]
        dom = div(r["dom_amount"] * 1e6 if r["dom_amount"] else None, r["dom_qty"])
        exp = div(r["exp_amount"] * 1e6 if r["exp_amount"] else None, r["exp_qty"])
        amt = (r["dom_amount"] or 0) + (r["exp_amount"] or 0)
        qty = (r["dom_qty"] or 0) + (r["exp_qty"] or 0)
        blend = amt * 1e6 / qty if qty > 0 and amt > 0 else None
        rows.append({**r, "domestic_rate": dom, "export_rate": exp, "blend_rate": blend,
                     "prod_qty": num(prod_by.get(month))})
    return rows


def ref_billet(session: Session, ref: str) -> dict[str, float]:
    """ym → reference billet price (rial/t)."""
    if ref == "ime_billet":
        df = ime_monthly(session)
        d = df[df["product"] == "billet"]
        return {m: float(p) for m, p in zip(d["ym"], d["price"])}
    key = {"codal_domestic": "domestic_rate", "codal_export": "export_rate",
           "codal_blend": "blend_rate"}[ref]
    return {r["ym"]: r[key] for r in khuzestan_billet(session) if r[key] is not None}


# --- bazaar / global ---------------------------------------------------------------

@cached
def obs_frame(session: Session, source: str) -> pd.DataFrame:
    """Observations of one source with ex-VAT price in rial and in USD (None if no rate)."""
    id2code, _ = product_maps(session)
    fx = daily_fx(session, "free")
    rows = session.execute(select(PriceObs.product_id, PriceObs.gdate, PriceObs.jyear,
                                  PriceObs.jmonth, PriceObs.price, PriceObs.currency,
                                  PriceObs.basis).where(PriceObs.source == source,
                                                        PriceObs.price > 0)).all()
    jcache: dict[date, str] = {}
    recs = []
    for pid, g, y, m, price, cur, basis in rows:
        if pid not in id2code:
            continue
        p = float(price)
        if basis == "inc_vat":
            p = p / (1 + vat_rate(int(y)))
        rate = fx.on(g)
        if (cur or "IRR").upper() == "USD":
            usd, rial = p, (p * rate if rate else None)
        else:
            rial, usd = p, (p / rate if rate else None)
        jd = jcache.get(g) or jcache.setdefault(g, jdate_str(g))
        recs.append((id2code[pid], g, jd, ym(y, m), rial, usd, True))
    if source == "global":
        from orechain.globaldata.chain import chain_rows
        series_recs, covered = chain_rows(session)
        recs = [r for r in recs if r[0] not in covered] + series_recs
    return pd.DataFrame(recs, columns=["product", "gdate", "jdate", "ym", "rial", "usd",
                                       "in_month"])


def obs_agg(session: Session, source: str, unit: str, grain: str) -> pd.DataFrame:
    df = obs_frame(session, source)
    keys = ["product", "ym"] if grain == "month" else ["product", "jdate", "gdate"]
    if grain == "month" and not df.empty:
        df = df[df["in_month"].astype(bool)]
    if df.empty:
        return pd.DataFrame(columns=[*keys, "price"])
    g = df.groupby(keys, as_index=False)[unit].mean()
    return g.rename(columns={unit: "price"})


# --- unified -----------------------------------------------------------------------

@cached
def monthly_prices(session: Session, source: str,
                   settlement: str = "headline") -> dict[str, dict[str, float]]:
    """product → {ym: rial/t} for a source (``settlement`` applies to ime only)."""
    if source == "ime":
        df = ime_monthly(session, settlement)
    elif source == "codal":
        df = codal_monthly(session)
    else:
        df = obs_agg(session, source, "rial", "month")
    out: dict[str, dict[str, float]] = {}
    for p, m, v in zip(df["product"], df["ym"], df["price"]):
        if v is not None and not pd.isna(v):
            out.setdefault(p, {})[m] = float(v)
    return out


@cached
def monthly_volumes(session: Session, source: str,
                    settlement: str = "headline") -> dict[str, dict[str, float]]:
    if source == "ime":
        df = ime_monthly(session, settlement)
    elif source == "codal":
        df = codal_monthly(session)
    else:
        return {}
    out: dict[str, dict[str, float]] = {}
    for p, m, v in zip(df["product"], df["ym"], df["volume"]):
        out.setdefault(p, {})[m] = float(v)
    return out


def to_unit_monthly(values: dict[str, float | None], unit: str,
                    fxm: dict[str, float]) -> dict[str, float | None]:
    if unit == "rial":
        return dict(values)
    return {m: div(v, fxm.get(m)) for m, v in values.items()}


def _round_price(v: float | None, unit: str) -> float | None:
    return num(v, 0 if unit == "rial" else 2)


def _ime_entries(c: str, name: str, head: str, settlement: str
                 ) -> list[tuple[str, str, str, bool]]:
    """(key, name_fa, selection, is_headline) of the ime series a settlement choice returns."""
    if settlement == "split":
        return [(f"{c}:{g}", f"{name} ({stl.name_fa(g)})", g, g == head) for g in stl.GROUPS]
    if settlement == "headline":
        return [(c, name, "headline", True)]
    return [(c, name, settlement, settlement == head)]


def _ime_meta(sel: str, head: str, is_head: bool, keys: list[str], unl: set[str],
              shown: list[str]) -> dict:
    group = head if sel == "headline" else sel
    on_grid = set(shown)
    breaks = [b for b in headline_breaks(keys, unl) if b["x"] in on_grid] \
        if sel == "headline" else []
    return {"settlement": group, "settlement_fa": stl.name_fa(group), "headline": is_head,
            "breaks": breaks}


def _top_breaks(plan: list, cells, unl: dict[str, set[str]], x: list[str]) -> list[dict]:
    """The response's ``breaks``: per product, where its unlabelled history ends, over every
    line shown for it; within the grid, one entry per point."""
    if not x:
        return []
    keys: dict[str, set[str]] = {}
    for c, _, _, sel, _ in plan:
        keys.setdefault(c, set()).update(cells(c, sel))
    out: dict[str, dict] = {}
    for c, ks in keys.items():
        for b in headline_breaks(sorted(ks), unl.get(c, set())):
            if x[0] <= b["x"] <= x[-1]:
                out.setdefault(b["x"], b)
    return [out[k] for k in sorted(out)]


@cached
def price_series(session: Session, products: tuple[str, ...], source: str, unit: str,
                 grain: str, frm: str | None, to: str | None,
                 settlement: str = "headline") -> dict:
    """Response of ``GET /api/series/prices``.

    For ``source=ime``, ``settlement`` is ``headline`` (default), ``cash``, ``credit`` or
    ``split`` (up to three entries per product: ``<code>:cash``, ``<code>:credit``,
    ``<code>:unknown``); each ime entry carries ``settlement``, ``settlement_fa``,
    ``headline`` and ``breaks`` (its own), and the response ``breaks`` (every shown product's,
    one per point; empty for ``cash`` / ``credit``). Other sources ignore it.
    """
    _, by_code = product_maps(session)
    codes = list(products) or list(by_code)
    if grain == "day" and source == "codal":
        grain = "month"  # Codal is monthly only
    ime = source == "ime"
    if ime and settlement not in ("split", *SETTLEMENTS):
        raise ValueError(f"unknown settlement {settlement!r}")
    unl = headline_unlabelled_months(session) if ime else {}
    plan = []  # (product, key, name, selection, is_headline)
    for c in codes:
        name = by_code[c]["name_fa"]
        if ime:
            head = by_code[c]["ime_settlement"]
            plan += [(c, k, n, sel, h) for k, n, sel, h in
                     _ime_entries(c, name, head, settlement)]
        else:
            plan.append((c, c, name, None, False))
    sels = sorted({p[3] for p in plan if p[3]})
    series = []
    if grain == "month":
        data: dict = {}
        vols: dict = {}
        if source in ("bazaar", "global"):
            df = obs_agg(session, source, unit, "month")
            for p, m, v in zip(df["product"], df["ym"], df["price"]):
                data.setdefault((p, None), {})[m] = float(v) if not pd.isna(v) else None
        else:
            fxm = fx_monthly(session, "free")
            for sel in (sels or [None]):
                extra = (sel,) if ime else ()
                for p, v in monthly_prices(session, source, *extra).items():
                    data[(p, sel)] = to_unit_monthly(v, unit, fxm)
                for p, v in monthly_volumes(session, source, *extra).items():
                    vols[(p, sel)] = v
        months = [m for c, _, _, sel, _ in plan for m in data.get((c, sel), {})]
        x = grid_for(months, frm, to)
        if ime and settlement == "split":  # only the groups that traded in the range
            plan = [e for e in plan if any(m in data.get((e[0], e[3]), {}) for m in x)]
        for c, key, name, sel, is_head in plan:
            d, vv = data.get((c, sel), {}), vols.get((c, sel), {})
            entry = {"key": key, "name_fa": name,
                     "data": [_round_price(d.get(m), unit) for m in x],
                     "volume": [num(vv.get(m), 1) for m in x]}
            if ime:
                entry.update(_ime_meta(sel, by_code[c]["ime_settlement"], is_head,
                                       sorted(d), unl.get(c, set()), x))
            series.append(entry)

        def cell_keys(c, sel):
            return data.get((c, sel), {})
    else:
        frames = {}
        for sel in (sels or [None]):
            if ime:
                df = ime_daily(session, sel)
                if unit == "usd" and not df.empty:
                    fx = daily_fx(session, "free")
                    df = df.assign(price=[div(p, fx.on(g))
                                          for p, g in zip(df["price"], df["gdate"])])
            else:
                df = obs_agg(session, source, unit, "day")
            df = df[df["product"].isin(codes)] if not df.empty else df
            if not df.empty:
                jm = df["jdate"].str.slice(0, 7)
                if frm:
                    df = df[jm >= frm]
                    jm = df["jdate"].str.slice(0, 7)
                if to:
                    df = df[jm <= to]
            frames[sel] = df
        cells: dict = {}
        for sel, df in frames.items():
            for p, jd, v, vol in zip(df["product"], df["jdate"], df["price"],
                                     df["volume"] if ime else [None] * len(df)):
                cells.setdefault((p, sel), {})[jd] = (v, vol)
        if ime and settlement == "split":
            plan = [e for e in plan if cells.get((e[0], e[3]))]
        x = sorted({jd for c, _, _, sel, _ in plan for jd in cells.get((c, sel), {})})
        for c, key, name, sel, is_head in plan:
            d = cells.get((c, sel), {})
            entry = {"key": key, "name_fa": name,
                     "data": [_round_price(d[k][0] if k in d else None, unit) for k in x],
                     "volume": [num(d[k][1], 1) if k in d else None for k in x]}
            if ime:
                entry.update(_ime_meta(sel, by_code[c]["ime_settlement"], is_head,
                                       sorted(d), unl.get(c, set()), x))
            series.append(entry)

        def cell_keys(c, sel):
            return cells.get((c, sel), {})
    out = {"x": x, "unit": unit, "grain": grain, "series": series}
    if ime:
        out["breaks"] = _top_breaks(plan, cell_keys, unl, x) \
            if settlement in ("headline", "split") else []
    return out


def data_months(session: Session) -> list[str]:
    """Every month with any price data (for the meta month range)."""
    months: set[str] = set()
    for src in SOURCES:
        for v in monthly_prices(session, src).values():
            months.update(v)
    return sorted(months)
