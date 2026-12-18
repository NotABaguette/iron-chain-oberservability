"""Market data as of one Tehran day, for the brief, the questions and the prediction targets.

Nothing after the day is used (``ORECHAIN_NOW`` may be set in the past of the data):
monthly figures stop at the last complete month (``upto``), daily ones at the day itself.
The reference billet is Khuzestan Steel's Codal domestic rate when Codal is fresh, else the
IME billet price (as in ``metrics.opportunities``). Cached per day like the other metrics.
"""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy.orm import Session

from orechain.metrics import opportunities as m_opp
from orechain.metrics.codal import company_view
from orechain.metrics.common import (cached, companies, current_ym, fx_frame, links,
                                     official_ratios, prev_ym, product_maps)
from orechain.metrics.margins import link_months
from orechain.metrics.prices import (ime_daily, ime_trades, monthly_prices, monthly_volumes,
                                     ref_billet)

MAIN_PRODUCTS = ("billet", "rebar", "hrc", "slab", "pellet", "concentrate", "dri", "beam")


@cached
def snapshot(session: Session, today: date) -> dict:
    upto = prev_ym(current_ym(today))
    _, by_code = product_maps(session)
    status = m_opp.source_status(session, today)
    prices = {p: {m: v for m, v in s.items() if m <= upto}
              for p, s in monthly_prices(session, "ime").items()}
    volumes = {p: {m: v for m, v in s.items() if m <= upto}
               for p, s in monthly_volumes(session, "ime").items()}
    codal_ref = {m: v for m, v in ref_billet(session, "codal_domestic").items() if m <= upto}
    use_codal = status["codal"]["status"] == "ok" and bool(codal_ref) and \
        max(codal_ref) >= prev_ym(upto, 1)
    ref_code = "codal_domestic" if use_codal else "ime_billet"
    ref = codal_ref if use_codal else dict(prices.get("billet", {}))
    ratios = {p: {m: v / ref[m] for m, v in s.items() if ref.get(m)}
              for p, s in prices.items() if not (p == "billet" and ref_code == "ime_billet")}
    shares = {}
    for code, rows in link_months(session, "ime").items():
        shares[code] = {m: r["spread"] / r["pout"] * 100 for m, r in rows.items()
                        if m <= upto and r["pout"]}
    daily: dict[str, list] = {}
    df = ime_daily(session)
    if not df.empty:
        df = df[df["gdate"] <= today].sort_values("gdate")
        for p, g, jd, pr, vol in zip(df["product"], df["gdate"], df["jdate"], df["price"],
                                     df["volume"]):
            daily.setdefault(p, []).append((g, jd, float(pr), float(vol)))
    trades: dict[str, dict[date, int]] = {}  # benchmark trades per product and day
    tr = ime_trades(session)
    if not tr.empty:
        tr = tr[tr["gdate"] <= today]
        for (p, g), n in tr.groupby(["product", "gdate"]).size().items():
            trades.setdefault(p, {})[g] = int(n)
    fx = {}
    fxm = {}
    for kind in ("free", "nima"):
        f = fx_frame(session, kind)
        rows = [(g, jd, float(c), y) for g, jd, c, y in zip(f["gdate"], f["jdate"], f["close"],
                                                           f["ym"]) if g <= today] \
            if not f.empty else []
        fx[kind] = [(g, jd, c) for g, jd, c, _ in rows]
        acc: dict[str, list[float]] = {}
        for _, _, c, y in rows:
            if y <= upto:
                acc.setdefault(y, []).append(c)
        fxm[kind] = {y: sum(v) / len(v) for y, v in acc.items()}
    comps = []
    for c in companies(session):
        if not c["tracked"]:
            continue
        view = company_view(session, c["ticker"])
        if not view or not view["x"]:
            continue
        series = {k: {m: e for m, e in d.items() if m <= upto}
                  for k, d in m_opp.company_series(view).items()}
        reported = {}
        for row in view["products"]:
            if row["product"]:
                for i, m in enumerate(view["x"]):
                    if m <= upto and (row["prod_qty"][i] is not None
                                      or row["sales_qty"][i] is not None):
                        reported.setdefault(m, set()).add(row["product"])
        comps.append({"ticker": c["ticker"], "name_fa": c["name_fa"], "series": series,
                      "reported": {m: sorted(v) for m, v in reported.items()}})
    opp = m_opp.compute(session, today)
    return {
        "today": today, "upto": upto, "status": status,
        "names": {code: m_opp.short_name(code, by_code) for code in by_code},
        "prices": prices, "volumes": volumes, "ref_code": ref_code, "ref": ref,
        "ratios": ratios, "bands": official_ratios(session),
        "links": [{k: lk[k] for k in ("code", "name_fa", "output", "inputs")}
                  for lk in links(session)],
        "shares": shares, "daily": daily, "trades": trades, "fx": fx, "fxm": fxm,
        "companies": comps,
        "opportunities": opp["items"], "opp_warnings": opp["warnings"],
    }


def window_avg(mk: dict, product: str, start: date, end: date) -> tuple[float, float] | None:
    """Volume-weighted IME price and tons of ``product`` over ``start``..``end``."""
    pv = vol = 0.0
    for g, _, price, v in mk["daily"].get(product, []):
        if start <= g <= end and g <= mk["today"]:
            pv += price * v
            vol += v
    return (pv / vol, vol) if vol > 0 else None


def window_trades(mk: dict, product: str, start: date, end: date) -> int:
    """Benchmark trades of ``product`` over ``start``..``end``."""
    return sum(n for g, n in mk["trades"].get(product, {}).items()
               if start <= g <= end and g <= mk["today"])


def week_avg(mk: dict, product: str, saturday: date) -> float | None:
    hit = window_avg(mk, product, saturday, saturday + timedelta(days=6))
    return hit[0] if hit else None


def fx_close_on_or_before(mk: dict, d: date, kind: str = "free",
                          max_back: int = 4) -> tuple[date, str, float] | None:
    best = None
    for g, jd, c in mk["fx"].get(kind, []):
        if g <= d:
            best = (g, jd, c)
        else:
            break
    if best and (d - best[0]).days <= max_back:
        return best
    return None


def fx_first_after(mk: dict, d: date, kind: str = "free") -> tuple[date, str, float] | None:
    for g, jd, c in mk["fx"].get(kind, []):
        if g > d:
            return g, jd, c
    return None


def ref_name(mk: dict) -> str:
    return "شمش (نرخ کدال فولاد خوزستان)" if mk["ref_code"] == "codal_domestic" else \
        "شمش بورس"


def opportunity_for(mk: dict, *, product: str | None = None, link: str | None = None,
                    ticker: str | None = None, ym: str | None = None) -> str | None:
    """Id of an opportunity item about this subject (and month), if any."""
    for it in mk["opportunities"]:
        sub = it["subject"]
        if ym and it["ym"] != ym:
            continue
        if ticker:
            if sub["type"] == "company" and sub["code"] == ticker and \
                    (product is None or sub.get("product") == product):
                return it["id"]
        elif link:
            if sub["type"] == "link" and sub["code"] == link:
                return it["id"]
        elif product and sub["type"] == "product" and sub["code"] == product:
            return it["id"]
    return None
