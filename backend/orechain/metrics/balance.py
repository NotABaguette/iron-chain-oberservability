"""Production vs consumption from approved national cumulative statistics, plus the Codal panel.

monthly(m) = cumulative(m) − cumulative(m−1); month 1 = cumulative(1).
Apparent consumption = the entered ``consumption`` measure when present, otherwise
production + import − export (computed on cumulative values, then differenced).
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from orechain.metrics.common import cached, current_ym, num, product_maps
from orechain.metrics.prices import company_rows, production_once
from orechain.models import NationalStat, Product

MEASURES = ["production", "import", "export", "consumption"]


def _monthly(cum: list[float | None]) -> list[float | None]:
    out: list[float | None] = []
    for i, v in enumerate(cum):
        if i == 0:
            out.append(v)
        elif v is None or cum[i - 1] is None:
            out.append(None)
        else:
            out.append(v - cum[i - 1])
    return out


@cached
def balance(session: Session, product: str) -> dict:
    _, by_code = product_maps(session)
    pid = session.scalar(select(Product.id).where(Product.code == product))
    rows = session.execute(select(NationalStat.jyear, NationalStat.jmonth, NationalStat.measure,
                                  NationalStat.cumulative_value).where(
        NationalStat.product_id == pid, NationalStat.status == "approved")).all()
    cum: dict[str, dict[int, list[float | None]]] = {m: {} for m in MEASURES}
    for y, mo, meas, val in rows:
        if meas in cum and 1 <= mo <= 12:
            cum[meas].setdefault(int(y), [None] * 12)[mo - 1] = num(val)
    nat_years = {y for d in cum.values() for y in d}
    # apparent consumption where not entered
    for y in nat_years:
        entered = cum["consumption"].get(y, [None] * 12)
        p = cum["production"].get(y, [None] * 12)
        i = cum["import"].get(y, [None] * 12)
        e = cum["export"].get(y, [None] * 12)
        derived = [ent if ent is not None else
                   (p[k] + i[k] - e[k] if None not in (p[k], i[k], e[k]) else None)
                   for k, ent in enumerate(entered)]
        if any(v is not None for v in derived):
            cum["consumption"][y] = derived
    monthly = {m: {str(y): _monthly(v) for y, v in d.items()} for m, d in cum.items()}
    cumulative = {m: {str(y): list(v) for y, v in d.items()} for m, d in cum.items()}

    # Codal panel
    df = company_rows(session)
    d = df[(df["tracked"]) & (df["product"] == product)] if not df.empty else df
    cprod: dict[str, list] = {}
    csales: dict[str, list] = {}
    tickers: list[str] = []
    if not d.empty:
        prod = production_once(d)
        for m, v in zip(prod["ym"], prod["prod_qty"]):
            y, mo = int(m[:4]), int(m[5:7])
            arr = cprod.setdefault(str(y), [None] * 12)
            arr[mo - 1] = (arr[mo - 1] or 0.0) + float(v)
        s = d[d["market"].isin(["domestic", "export"]) & d["sales_qty"].notna()]
        for m, g in s.groupby("ym"):
            y, mo = int(m[:4]), int(m[5:7])
            csales.setdefault(str(y), [None] * 12)[mo - 1] = float(g["sales_qty"].sum())
        tickers = sorted(set(prod["ticker"]) | set(s["ticker"]))
    share: dict[str, list] = {}
    for y, arr in cprod.items():
        nat = monthly["production"].get(y)
        share[y] = ([num(c / nat[k] * 100, 2) if c is not None and nat[k] else None
                     for k, c in enumerate(arr)] if nat else [None] * 12)
    years = sorted(nat_years | {int(y) for y in cprod} | {int(y) for y in csales})
    if not years:
        years = [int(current_ym()[:4])]
    return {"product": product, "name_fa": by_code[product]["name_fa"], "years": years,
            "measures": MEASURES, "monthly": monthly, "cumulative": cumulative,
            "codal": {"production": cprod, "sales": csales, "share_pct": share,
                      "companies": tickers},
            "has_national": bool(rows)}
