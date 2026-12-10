"""Chain-link spreads and margins.

- spread(link, m) = P_out − Σ tons_per_ton · P_in, null unless every price exists in m.
  Prices come from the chosen source; a product with no price in that source in the 12
  months ending at m is priced from the first other source with a price in m (order
  ime, codal, bazaar, global) and reported in ``fallback`` (``link_prices``).
- energy, ``norm``: gas_m3 × gas tariff + elec_kwh × electricity tariff (latest tariff
  effective on or before m); null when a carrier the link uses has no tariff yet.
- energy, ``actual`` (``company_energy_month``; gas + electricity; amounts million rial):
  * links represented by single-step companies (profile ``single_step`` with
    ``main_link_code``): Σ energy amount ÷ Σ production of the link's output;
  * other links: the volume-weighted actual unit rates paid by tracked companies that
    month applied to the link's norms.
- calibration (integrated companies): actual energy amount ÷ Σ(production × norm energy
  cost of the producing link at the company's own rates); flag outside 0.7–1.4.
- margin = spread − energy; margin_pct = margin ÷ output price used (incl. fallback) × 100.
"""
from __future__ import annotations

import bisect

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from orechain.core.textnorm import normalize_fa
from orechain.metrics.common import (cached, companies, div, fx_monthly, grid_for, links, num,
                                     prev_ym, tariff_at, tariffs)
from orechain.metrics.prices import company_rows, monthly_prices, production_once
from orechain.models import Company, CompanyEnergyMonth

CAL_LOW, CAL_HIGH = 0.7, 1.4
CAVEAT_PURCHASED = ("کدال فقط انرژی خریداری‌شده را نشان می‌دهد؛ برق تولید داخل کارخانه "
                    "(خودتأمین) دیده نمی‌شود.")


# --- spreads -----------------------------------------------------------------------

FALLBACK_ORDER = ("ime", "codal", "bazaar", "global")
FALLBACK_WINDOW = 12  # months, ending at (and including) the month being computed


def _link_codes(lk: dict) -> list[str]:
    """Inputs then output, without repeats."""
    return list(dict.fromkeys([i["product"] for i in lk["inputs"]] + [lk["output"]]))


@cached
def link_prices(session: Session, source: str) -> dict[str, dict[str, tuple[float, str]]]:
    """product → {ym: (rial/t, source used)} for every product a chain link uses.

    A product with no price at all in ``source`` in the ``FALLBACK_WINDOW`` months ending at
    ``m`` takes, for ``m``, the price of the first other source in ``FALLBACK_ORDER`` with a
    price for ``m``. A product that ``source`` does cover keeps its gaps.
    """
    own = monthly_prices(session, source)
    others = [(s, monthly_prices(session, s)) for s in FALLBACK_ORDER if s != source]
    codes = list(dict.fromkeys(c for lk in links(session) for c in _link_codes(lk) if c))
    out: dict[str, dict[str, tuple[float, str]]] = {}
    for code in codes:
        mine = own.get(code, {})
        covered = sorted(mine)
        months = set(mine)
        for _, pr in others:
            months.update(pr.get(code, {}))
        res: dict[str, tuple[float, str]] = {}
        for m in sorted(months):
            if m in mine:
                res[m] = (mine[m], source)
                continue
            i = bisect.bisect_left(covered, prev_ym(m, FALLBACK_WINDOW - 1))
            if i < len(covered) and covered[i] <= m:
                continue  # the chosen source covers this product: keep the gap
            for src, pr in others:
                v = pr.get(code, {}).get(m)
                if v is not None:
                    res[m] = (v, src)
                    break
        out[code] = res
    return out


@cached
def link_months(session: Session, source: str) -> dict[str, dict[str, dict]]:
    """link → {ym: {spread, pout, fallback: [{product, source}]}}, months with a spread only.

    ``pout`` is the output price actually used (own source or fallback). A month in which
    every price of the link would be a fallback gets no spread: at least one input or the
    output must come from ``source``.
    """
    prices = link_prices(session, source)
    out: dict[str, dict[str, dict]] = {}
    for lk in links(session):
        res: dict[str, dict] = {}
        if lk["inputs"]:
            for m, (po, so) in prices.get(lk["output"], {}).items():
                cost, fb = 0.0, []
                for i in lk["inputs"]:
                    hit = prices.get(i["product"], {}).get(m)
                    if hit is None:
                        cost = None
                        break
                    cost += i["tons_per_ton"] * hit[0]
                    if hit[1] != source:
                        fb.append({"product": i["product"], "source": hit[1]})
                if cost is None:
                    continue
                if so != source:
                    fb.append({"product": lk["output"], "source": so})
                if len(fb) == len(lk["inputs"]) + 1:
                    continue  # nothing from the chosen source
                res[m] = {"spread": po - cost, "pout": po, "fallback": fb}
        out[lk["code"]] = res
    return out


def link_spreads(session: Session, source: str) -> dict[str, dict[str, float]]:
    """link → {ym: spread} (output price − Σ tons_per_ton × input price)."""
    return {code: {m: r["spread"] for m, r in rows.items()}
            for code, rows in link_months(session, source).items()}


def missing_prices(session: Session, source: str, lk: dict, month: str) -> list[str]:
    """Inputs/output of ``lk`` with no usable price (own source or fallback) in ``month``.

    When none of the link's products is priced by ``source`` in ``month`` (so the link
    cannot get a spread), all of its products are returned.
    """
    prices = link_prices(session, source)
    codes = _link_codes(lk)
    hits = {c: prices.get(c, {}).get(month) for c in codes}
    if not any(h is not None and h[1] == source for h in hits.values()):
        return codes
    return [c for c in codes if hits[c] is None]


# --- norm energy -------------------------------------------------------------------

def norm_energy(session: Session, months: list[str]) -> tuple[dict[str, dict[str, float | None]],
                                                              dict[str, list[str]]]:
    """(link → {ym: energy cost per ton}, carrier → months without a tariff)."""
    tt = tariffs(session)
    missing: dict[str, list[str]] = {"gas": [], "elec": []}
    rates = {}
    for m in months:
        g, e = tariff_at(tt.get("gas", []), m), tariff_at(tt.get("elec", []), m)
        rates[m] = (g, e)
    lks = links(session)
    uses_gas = any(lk["gas_m3"] > 0 for lk in lks)
    uses_elec = any(lk["elec_kwh"] > 0 for lk in lks)
    for m, (g, e) in rates.items():
        if g is None and uses_gas:
            missing["gas"].append(m)
        if e is None and uses_elec:
            missing["elec"].append(m)
    out = {}
    for lk in lks:
        out[lk["code"]] = {m: _energy(lk, g, e) for m, (g, e) in rates.items()}
    return out, missing


def _energy(lk: dict, gas_rate: float | None, elec_rate_kwh: float | None) -> float | None:
    total = 0.0
    if lk["gas_m3"] > 0:
        if gas_rate is None:
            return None
        total += lk["gas_m3"] * gas_rate
    if lk["elec_kwh"] > 0:
        if elec_rate_kwh is None:
            return None
        total += lk["elec_kwh"] * elec_rate_kwh
    return total


# --- actual energy -----------------------------------------------------------------

def _qty_factor(carrier: str, unit: str | None) -> float:
    """Factor to m³ (gas) or kWh (electricity). Codal electricity default: MWh."""
    u = normalize_fa(unit).replace(" ", "").lower()
    if carrier == "elec":
        if "گیگاوات" in u or "gwh" in u:
            return 1e6
        if "مگاوات" in u or "mwh" in u:
            return 1000.0
        if "کیلووات" in u or "kwh" in u:
            return 1000.0 if "هزار" in u else 1.0
        return 1000.0
    if "میلیون" in u:
        return 1e6
    if "هزار" in u:
        return 1000.0
    return 1.0


@cached
def energy_rows(session: Session) -> pd.DataFrame:
    """ticker, profile, tracked, main_link_code, carrier, ym, qty (m³ or kWh), amount (rial)."""
    rows = session.execute(select(
        Company.ticker, Company.profile, Company.tracked, Company.main_link_code,
        CompanyEnergyMonth.carrier, CompanyEnergyMonth.unit, CompanyEnergyMonth.jyear,
        CompanyEnergyMonth.jmonth, CompanyEnergyMonth.qty, CompanyEnergyMonth.amount)
        .join(Company, Company.id == CompanyEnergyMonth.company_id)
        .where(CompanyEnergyMonth.carrier.in_(("gas", "elec")))).all()
    recs = []
    for t, prof, tr, ml, car, unit, y, m, q, a in rows:
        qty = float(q) * _qty_factor(car, unit) if q is not None else None
        recs.append((t, prof, bool(tr), ml, car, f"{y:04d}/{m:02d}", qty,
                     float(a) * 1e6 if a is not None else None))
    return pd.DataFrame(recs, columns=["ticker", "profile", "tracked", "main_link_code",
                                       "carrier", "ym", "qty", "amount"])


def _rates(df: pd.DataFrame, keys: list[str]) -> dict[tuple, float]:
    d = df[(df["qty"].fillna(0) > 0) & (df["amount"].fillna(0) > 0)]
    if d.empty:
        return {}
    g = d.groupby([*keys, "carrier"], as_index=False).agg(q=("qty", "sum"), a=("amount", "sum"))
    return {tuple(r[k] for k in [*keys, "carrier"]): r["a"] / r["q"]
            for _, r in g.iterrows()}


def actual_energy(session: Session, months: list[str]
                  ) -> tuple[dict[str, dict[str, float | None]], dict[str, str], list[dict]]:
    """(link → {ym: energy per ton}, link → approach, calibration rows)."""
    lks = links(session)
    comps = companies(session)
    df = energy_rows(session)
    tracked = df[df["tracked"]] if not df.empty else df
    pooled = _rates(tracked, ["ym"]) if not df.empty else {}
    # single-step representation
    single = {c["ticker"]: c["main_link_code"] for c in comps
              if c["profile"] == "single_step" and c["main_link_code"] and c["tracked"]}
    rows = company_rows(session)
    prod = production_once(rows) if not rows.empty else pd.DataFrame(
        columns=["ticker", "product", "ym", "prod_qty"])
    approach: dict[str, str] = {}
    out: dict[str, dict[str, float | None]] = {}
    for lk in lks:
        tickers = [t for t, code in single.items() if code == lk["code"]]
        res: dict[str, float | None] = {}
        if tickers:
            approach[lk["code"]] = "single_step"
            e = df[df["ticker"].isin(tickers)] if not df.empty else df
            p = prod[prod["ticker"].isin(tickers) & (prod["product"] == lk["output"])]
            for m in months:
                amt = e[e["ym"] == m]["amount"].sum() if not e.empty else 0.0
                tons = p[p["ym"] == m]["prod_qty"].sum() if not p.empty else 0.0
                res[m] = float(amt) / float(tons) if amt > 0 and tons > 0 else None
        else:
            approach[lk["code"]] = "rates"
            for m in months:
                res[m] = _energy(lk, pooled.get((m, "gas")), pooled.get((m, "elec")))
        out[lk["code"]] = res
    calib = calibration(session, months, df, prod, lks, comps)
    return out, approach, calib


def calibration(session: Session, months: list[str], df: pd.DataFrame, prod: pd.DataFrame,
                lks: list[dict], comps: list[dict]) -> list[dict]:
    if df.empty:
        return []
    by_output: dict[str, dict] = {}
    for lk in lks:
        by_output.setdefault(lk["output"], lk)
    own = _rates(df, ["ticker", "ym"])
    mset = set(months)
    out = []
    for c in comps:
        if c["profile"] != "integrated":
            continue
        e = df[(df["ticker"] == c["ticker"]) & df["ym"].isin(mset)]
        if e.empty:
            continue
        for m, g in e.groupby("ym"):
            actual = float(g["amount"].fillna(0).sum())
            p = prod[(prod["ticker"] == c["ticker"]) & (prod["ym"] == m)]
            implied = 0.0
            ok = True
            for prd, q in zip(p["product"], p["prod_qty"]):
                lk = by_output.get(prd)
                if lk is None or not q or q <= 0:
                    continue
                cost = _energy(lk, own.get((c["ticker"], m, "gas")),
                               own.get((c["ticker"], m, "elec")))
                if cost is None:
                    ok = False
                    break
                implied += float(q) * cost
            k = actual / implied if ok and implied > 0 and actual > 0 else None
            out.append({"ticker": c["ticker"], "name_fa": c["name_fa"], "ym": m,
                        "k": num(k, 3),
                        "flag": bool(k is not None and (k < CAL_LOW or k > CAL_HIGH))})
    out.sort(key=lambda r: (r["ym"], r["ticker"]))
    return out


# --- assembled ---------------------------------------------------------------------

def _ranges(months: list[str]) -> str:
    """'1403/01 تا 1403/05، 1404/02' from a sorted month list."""
    from orechain.metrics.common import next_ym
    if not months:
        return ""
    parts, start, prev = [], months[0], months[0]
    for m in months[1:]:
        if m == next_ym(prev):
            prev = m
            continue
        parts.append(start if start == prev else f"{start} تا {prev}")
        start = prev = m
    parts.append(start if start == prev else f"{start} تا {prev}")
    return "، ".join(parts)


CARRIER_FA = {"gas": "گاز", "elec": "برق"}


@cached
def link_table(session: Session, method: str, source: str, frm: str | None, to: str | None
               ) -> dict:
    """Rial values per link and month plus caveats/calibration (unit-free core).

    ``rows[code]["fallback"][i]`` lists the products priced from another source in ``x[i]``.
    """
    spreads = link_months(session, source)
    x = grid_for([m for v in spreads.values() for m in v], frm, to)
    caveats: list[str] = []
    calib: list[dict] = []
    lks = links(session)
    if method == "norm":
        energy, missing = norm_energy(session, x)
        for car, ms in missing.items():
            if ms:
                caveats.append(f"تعرفه {CARRIER_FA[car]} برای این ماه‌ها ثبت نشده است؛ هزینه "
                               f"انرژی و حاشیه آن‌ها خالی است: {_ranges(ms)}")
        caveats.append("روش نُرم: مصرف استاندارد گاز و برق هر حلقه × تعرفه رسمی همان ماه؛ "
                       "نُرم‌ها پیش‌فرض‌اند و باید بازبینی شوند.")
    else:
        energy, approach, calib = actual_energy(session, x)
        caveats.append(CAVEAT_PURCHASED)
        ss = [lk["name_fa"] for lk in lks if approach.get(lk["code"]) == "single_step"]
        rt = [lk["name_fa"] for lk in lks if approach.get(lk["code"]) == "rates"]
        if ss:
            caveats.append("حلقه‌هایی با هزینه انرژی شرکت‌های تک‌مرحله‌ای (هزینه انرژی ÷ تولید): "
                           + "، ".join(ss))
        if rt:
            caveats.append("حلقه‌هایی با نرخ واقعی واحد انرژی شرکت‌های پایش‌شده × نُرم مصرف: "
                           + "، ".join(rt))
        no_data = [m for m in x if all(energy[lk["code"]].get(m) is None for lk in lks)]
        if no_data:
            caveats.append("برای این ماه‌ها داده انرژی کدال در دسترس نیست: " + _ranges(no_data))
    rows = {}
    for lk in lks:
        sp, en = spreads.get(lk["code"], {}), energy.get(lk["code"], {})
        r = {"spread": [], "energy": [], "margin": [], "margin_pct": [], "fallback": []}
        for m in x:
            hit, e = sp.get(m), en.get(m)
            s = hit["spread"] if hit else None
            mg = s - e if s is not None and e is not None else None
            pct = div(mg, hit["pout"]) if hit else None
            r["spread"].append(s)
            r["energy"].append(e)
            r["margin"].append(mg)
            r["margin_pct"].append(num(pct * 100, 2) if pct is not None else None)
            r["fallback"].append(hit["fallback"] if hit else [])
        rows[lk["code"]] = r
    return {"x": x, "rows": rows, "calibration": calib, "caveats": caveats}


def fallback_counts(per_month: list[list[dict]]) -> list[dict]:
    """[{product, source, months}] from per-month fallback lists, in first-use order."""
    counts: dict[tuple[str, str], int] = {}
    for fb in per_month:
        for f in fb:
            key = (f["product"], f["source"])
            counts[key] = counts.get(key, 0) + 1
    return [{"product": p, "source": s, "months": n} for (p, s), n in counts.items()]


@cached
def margins(session: Session, method: str, unit: str, source: str, frm: str | None,
            to: str | None) -> dict:
    t = link_table(session, method, source, frm, to)
    x = t["x"]
    fxm = fx_monthly(session, "free") if unit == "usd" else {}
    nd = 0 if unit == "rial" else 2

    def conv(vals: list[float | None]) -> list[float | None]:
        if unit == "rial":
            return [num(v, nd) for v in vals]
        return [num(div(v, fxm.get(m)), nd) for v, m in zip(vals, x)]

    out_links = []
    for lk in links(session):
        r = t["rows"][lk["code"]]
        out_links.append({"code": lk["code"], "name_fa": lk["name_fa"], "output": lk["output"],
                          "spread": conv(r["spread"]), "energy": conv(r["energy"]),
                          "margin": conv(r["margin"]), "margin_pct": r["margin_pct"],
                          "fallback": fallback_counts(r["fallback"])})
    return {"x": x, "unit": unit, "method": method, "links": out_links,
            "calibration": t["calibration"], "caveats": t["caveats"]}
