"""Chain overview: latest price per node and latest spread/margin per link.

Each node uses its own latest *ended* month with a price (``price_ym`` may differ per
node); ``change_pct`` is versus the previous month with data; ``ratio_to_ref`` uses the
reference value of the node's own month; ``last_week_price`` is the IME volume-weighted
price over the last 7 days (the source's own daily mean for bazaar/global).

Links show their latest month with a spread (``ym``), the products priced from a fallback
source in that month (``fallback``) and, when there is no spread at all, the products
without a usable price in the last ended month (``missing``). Nodes are never substituted.
"""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy.orm import Session

from orechain.core import clock
from orechain.core.jalali import to_gregorian
from orechain.metrics.common import (band_in_force, cached, daily_fx, div, fx_frame, fx_monthly,
                                     last_ended_ym, links, prev_ym, num, official_ratios, products)
from orechain.metrics.margins import link_table, missing_prices
from orechain.metrics.prices import (REF_NAMES, ime_last_week, monthly_prices, monthly_volumes,
                                     obs_agg, ref_billet)


MAX_AGE_MONTHS = 12  # a node price older than this (vs the last ended month) is not shown


def _latest(values: dict[str, float], upto: str, since: str = "") -> tuple[str | None, float | None]:
    ms = sorted(m for m, v in values.items() if since <= m <= upto and v is not None)
    return (ms[-1], values[ms[-1]]) if ms else (None, None)


@cached
def overview(session: Session, source: str, ref: str, method: str, unit: str,
             today: date | None = None) -> dict:
    today = today or clock.tehran_date()
    upto = last_ended_ym(today)
    prices = monthly_prices(session, source)
    vols = monthly_volumes(session, source)
    refv = ref_billet(session, ref)
    fxm = fx_monthly(session, "free")
    bands = official_ratios(session)

    def u(v: float | None, month: str | None) -> float | None:
        if unit == "rial":
            return num(v, 0)
        return num(div(v, fxm.get(month)) if month else None, 2)

    if source in ("bazaar", "global"):
        lw: dict[str, tuple[float, str]] = {}
        d = obs_agg(session, source, "rial", "day")
        start = today - timedelta(days=6)
        if not d.empty:
            w = d[(d["gdate"] >= start) & (d["gdate"] <= today)]
            for prod, g in w.groupby("product"):
                lw[prod] = (float(g["price"].mean()), str(g["jdate"].max()))
    else:
        lw = ime_last_week(session, today)
    fxd = daily_fx(session, "free")

    nodes = []
    for p in products(session):
        vals = prices.get(p["code"], {})
        pym, price = _latest(vals, upto, prev_ym(upto, MAX_AGE_MONTHS))
        change = None
        if pym:
            prev_m, prev_v = _latest(vals, max((m for m in vals if m < pym), default=""))
            if prev_m and prev_m < pym and prev_v:
                change = num((price / prev_v - 1) * 100, 2)
        band = band_in_force(bands, p["code"], pym)
        lwp, lwd = lw.get(p["code"], (None, None))
        if unit == "usd" and lwp is not None:
            lwp = div(lwp, fxd.on(to_gregorian(lwd)))
        nodes.append({
            "product": p["code"], "name_fa": p["name_fa"], "stage": p["stage"],
            "price": u(price, pym), "price_ym": pym, "change_pct": change,
            "ratio_to_ref": num(div(price, refv.get(pym)) if pym else None, 6),
            "official": ({"min_pct": band["min_pct"], "max_pct": band["max_pct"],
                          "ref_product": band["ref_product"]} if band else None),
            "last_week_price": num(lwp, 0 if unit == "rial" else 2), "last_week_date": lwd,
            "volume": num(vols.get(p["code"], {}).get(pym), 1) if pym else None,
        })

    t = link_table(session, method, source, None, upto)
    x = t["x"]
    out_links = []
    for lk in links(session):
        r = t["rows"][lk["code"]]
        idx = None
        for i in range(len(x) - 1, -1, -1):
            if r["spread"][i] is not None:
                idx = i
                break
        m = x[idx] if idx is not None else None
        pick = (lambda k: r[k][idx]) if idx is not None else (lambda k: None)
        out_links.append({"code": lk["code"], "name_fa": lk["name_fa"], "output": lk["output"],
                          "inputs": lk["inputs"], "spread": u(pick("spread"), m),
                          "energy_cost": u(pick("energy"), m), "margin": u(pick("margin"), m),
                          "margin_pct": pick("margin_pct"), "ym": m,
                          "fallback": pick("fallback") or [],
                          "missing": (missing_prices(session, source, lk, upto)
                                      if m is None else [])})

    rym, rval = _latest(refv, upto)
    f, n = fx_frame(session, "free"), fx_frame(session, "nima")
    fx = {"free": num(f["close"].iloc[-1], 0) if not f.empty else None,
          "nima": num(n["close"].iloc[-1], 0) if not n.empty else None,
          "date": str(f["jdate"].iloc[-1]) if not f.empty else None}
    return {"ym": upto, "unit": unit,
            "ref": {"code": ref, "name_fa": REF_NAMES[ref], "value": u(rval, rym), "ym": rym},
            "fx": fx, "nodes": nodes, "links": out_links}

