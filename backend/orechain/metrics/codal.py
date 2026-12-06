"""Codal views: Khuzestan billet table, one company's monthly rows, letter list."""
from __future__ import annotations

from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from orechain.metrics.common import cached, div, fx_monthly, num, product_maps, ym
from orechain.metrics.prices import khuzestan_billet
from orechain.models import (CodalLetter, Company, CompanyEnergyMonth, CompanyInputMonth,
                             CompanyMonth)


CODAL_BASE = "https://www.codal.ir"


def codal_url(url: str | None) -> str | None:
    """Codal search returns site-relative report URLs; the API gives absolute ones."""
    if not url:
        return None
    if url.startswith("//"):
        return "https:" + url
    if url.startswith("/"):
        return CODAL_BASE + url
    return url


@cached
def billet_table(session: Session, frm: str | None, to: str | None) -> dict:
    fxm = fx_monthly(session, "free")
    rows = [r for r in khuzestan_billet(session)
            if (not frm or r["ym"] >= frm) and (not to or r["ym"] <= to)]
    ids = [r["letter_id"] for r in rows if r["letter_id"]]
    letters = {lt.tracing_no: lt for lt in session.scalars(
        select(CodalLetter).where(CodalLetter.tracing_no.in_(ids)))} if ids else {}
    out = []
    for r in rows:
        f = fxm.get(r["ym"])
        lt = letters.get(r["letter_id"])
        out.append({
            "ym": r["ym"], "domestic_rate": num(r["domestic_rate"], 0),
            "domestic_qty": num(r["dom_qty"]), "export_rate": num(r["export_rate"], 0),
            "export_qty": num(r["exp_qty"]), "blend_rate": num(r["blend_rate"], 0),
            "usd_free": num(f, 0),
            "domestic_rate_usd": num(div(r["domestic_rate"], f), 2),
            "export_rate_usd": num(div(r["export_rate"], f), 2),
            "blend_rate_usd": num(div(r["blend_rate"], f), 2),
            "prod_qty": num(r["prod_qty"]), "tracing_no": r["letter_id"],
            "url": codal_url(lt.url) if lt else None, "is_amendment": bool(lt.is_amendment) if lt else False,
        })
    return {"x": [r["ym"] for r in out], "rows": out}


def _rate(amount: float, qty: float) -> float | None:
    return amount * 1e6 / qty if qty and qty > 0 and amount and amount > 0 else None


@cached
def company_view(session: Session, ticker: str) -> dict | None:
    c = session.scalar(select(Company).where(Company.ticker == ticker))
    if c is None:
        return None
    id2code, by_code = product_maps(session)
    sales = session.scalars(select(CompanyMonth).where(CompanyMonth.company_id == c.id)).all()
    energy = session.scalars(select(CompanyEnergyMonth).where(
        CompanyEnergyMonth.company_id == c.id)).all()
    inputs = session.scalars(select(CompanyInputMonth).where(
        CompanyInputMonth.company_id == c.id)).all()
    x = sorted({ym(r.jyear, r.jmonth) for r in [*sales, *energy, *inputs]})
    idx = {m: i for i, m in enumerate(x)}
    n = len(x)

    prods: dict[tuple, dict] = {}
    for r in sales:
        key = (r.raw_name, r.market)
        d = prods.setdefault(key, {"raw_name": r.raw_name, "product": id2code.get(r.product_id),
                                   "market": r.market, "rate": [None] * n,
                                   "sales_qty": [None] * n, "prod_qty": [None] * n,
                                   "amount": [None] * n})
        i = idx[ym(r.jyear, r.jmonth)]
        d["rate"][i] = num(r.rate, 0)
        d["sales_qty"][i] = num(r.sales_qty)
        d["prod_qty"][i] = num(r.prod_qty)
        d["amount"][i] = num(r.sales_amount)
    order = {code: p["sort_order"] for code, p in by_code.items()}
    products = sorted(prods.values(), key=lambda d: (order.get(d["product"], 10_000),
                                                     d["raw_name"], d["market"]))

    def grouped(rows, keyf, meta):
        acc: dict = defaultdict(lambda: {"qty": [0.0] * n, "amount": [0.0] * n,
                                         "has": [False] * n})
        metas = {}
        for r in rows:
            k = keyf(r)
            metas.setdefault(k, meta(r))
            i = idx[ym(r.jyear, r.jmonth)]
            a = acc[k]
            if r.qty is not None:
                a["qty"][i] += r.qty
                a["has"][i] = True
            if r.amount is not None:
                a["amount"][i] += r.amount
                a["has"][i] = True
        out = []
        for k, a in acc.items():
            q = [num(v) if h else None for v, h in zip(a["qty"], a["has"])]
            am = [num(v) if h else None for v, h in zip(a["amount"], a["has"])]
            rt = [num(_rate(av or 0, qv or 0), 0) for av, qv in zip(am, q)]
            out.append({**metas[k], "qty": q, "rate": rt, "amount": am})
        return out

    en = grouped(energy, lambda r: r.carrier, lambda r: {"carrier": r.carrier})
    en.sort(key=lambda d: ["gas", "elec", "water", "other"].index(d["carrier"])
            if d["carrier"] in ("gas", "elec", "water", "other") else 9)
    ins = grouped(inputs, lambda r: r.raw_name,
                  lambda r: {"raw_name": r.raw_name, "product": id2code.get(r.product_id)})
    ins.sort(key=lambda d: (order.get(d["product"], 10_000), d["raw_name"]))
    return {"ticker": c.ticker, "name_fa": c.name_fa, "x": x, "products": products,
            "energy": en, "inputs": ins}


def letters(session: Session, ticker: str | None, status: str | None,
            limit: int = 2000) -> list[dict]:
    q = (select(CodalLetter, Company.ticker).join(Company, Company.id == CodalLetter.company_id)
         .order_by(CodalLetter.publish_dt.desc(), CodalLetter.tracing_no.desc()).limit(limit))
    if ticker:
        q = q.where(Company.ticker == ticker)
    if status:
        q = q.where(CodalLetter.parse_status == status)
    return [{"tracing_no": lt.tracing_no, "ticker": t, "title": lt.title,
             "period_end": lt.period_end, "publish_dt": lt.publish_dt,
             "is_amendment": bool(lt.is_amendment), "parse_status": lt.parse_status,
             "url": codal_url(lt.url)} for lt, t in session.execute(q)]
