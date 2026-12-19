"""The chain's ``global`` price source from the series.

For each product with a ``chain`` series, the series' primary instrument is used once it has
a current value: its values in a Jalali month are averaged (``metrics.prices.obs_agg``),
converted to rial with the free dollar of the same day (daily/weekly instruments) or the
month's mean free dollar (monthly/quarterly instruments and ``monthly_avg``). A monthly value
sits on the first day of its Gregorian month, so it counts in the Jalali month that holds that
day (the month that covers most of it). A spec break inside a Jalali month: only values from
the break on count for that month (never spliced). Products without such a series keep the
manual ``price_obs`` rows with ``source=global``.
"""
from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from orechain.core.jalali import jym
from orechain.globaldata.catalog import Catalog
from orechain.models import MktImport, MktInstrument, MktObs, MktSeries, Product

MONTHLY = ("monthly", "quarterly")
COLUMNS = ["product", "gdate", "jdate", "ym", "rial", "usd", "in_month"]


def monthly_kind(inst: MktInstrument) -> bool:
    return inst.frequency in MONTHLY or inst.calc_type == "monthly_avg"


def chain_instruments(session: Session) -> dict[str, tuple[MktSeries, MktInstrument]]:
    """product code → (chain series, its primary instrument), USD or IRR primaries only."""
    out = {}
    rows = session.execute(
        select(Product.code, MktSeries, MktInstrument)
        .join(MktSeries, MktSeries.product_id == Product.id)
        .join(MktInstrument, MktInstrument.series_id == MktSeries.id)
        .where(MktSeries.chain.is_(True), MktInstrument.is_primary.is_(True),
               MktInstrument.currency.in_(("USD", "IRR")))).all()
    for code, s, inst in rows:
        out.setdefault(code, (s, inst))
    return out


def _break_dates(catalog: Catalog, inst: MktInstrument) -> list[date]:
    return [b.effective_from for _, b in catalog.breaks(inst)]


def chain_rows(session: Session) -> tuple[list[tuple], set[str]]:
    """Rows ``COLUMNS`` for the products covered by a series, and the covered products."""
    from orechain.metrics.common import daily_fx, fx_monthly, ym

    chains = chain_instruments(session)
    if not chains:
        return [], set()
    catalog = Catalog.load(session)
    fx = daily_fx(session, "free")
    fxm = fx_monthly(session, "free")
    recs, covered = [], set()
    for code, (_, inst) in chains.items():
        obs = session.execute(select(MktObs.assess_date, MktObs.jdate, MktObs.jyear,
                                     MktObs.jmonth, MktObs.value)
                              .where(MktObs.instrument_id == inst.id,
                                     MktObs.status == "current")).all()
        if not obs:
            continue
        covered.add(code)
        breaks = _break_dates(catalog, inst)
        monthly = monthly_kind(inst)
        for g, jd, y, m, value in obs:
            month = ym(y, m)
            rate = fxm.get(month) if monthly else fx.on(g)
            v = float(value)
            if inst.currency == "USD":
                usd, rial = v, (v * rate if rate else None)
            else:
                rial, usd = v, (v / rate if rate else None)
            in_month = not any(jym(b) == (y, m) and g < b for b in breaks)
            recs.append((code, g, jd, month, rial, usd, in_month))
    return recs, covered


def evidence_rows(session: Session, product: str, y: int, m: int, gday: date | None
                  ) -> tuple[MktSeries, MktInstrument, list[dict]] | None:
    """The observations behind one global chain price (month, or one day)."""
    from orechain.metrics.common import daily_fx, fx_monthly, ym

    hit = chain_instruments(session).get(product)
    if hit is None:
        return None
    s, inst = hit
    q = select(MktObs, MktImport).join(MktImport, MktImport.id == MktObs.import_id).where(
        MktObs.instrument_id == inst.id, MktObs.status == "current")
    q = q.where(MktObs.assess_date == gday) if gday else q.where(MktObs.jyear == y,
                                                                  MktObs.jmonth == m)
    rows = session.execute(q.order_by(MktObs.assess_date)).all()
    if not rows:
        exists = session.scalar(select(MktObs.id).where(MktObs.instrument_id == inst.id,
                                                        MktObs.status == "current").limit(1))
        return (s, inst, []) if exists else None
    catalog = Catalog.load(session)
    breaks = _break_dates(catalog, inst)
    fx = daily_fx(session, "free")
    fxm = fx_monthly(session, "free")
    monthly = monthly_kind(inst)
    out = []
    for o, imp in rows:
        rate = fxm.get(ym(o.jyear, o.jmonth)) if monthly else fx.on(o.assess_date)
        rial = o.value * rate if (rate and inst.currency == "USD") else \
            (o.value if inst.currency == "IRR" else None)
        used = gday is not None or not any(jym(b) == (o.jyear, o.jmonth) and o.assess_date < b
                                           for b in breaks)
        out.append({"date": o.jdate, "value": o.value, "currency": inst.currency,
                    "fx_rate": rate, "fx_basis": "month" if monthly else "day",
                    "rial": round(rial) if rial is not None else None, "used": used,
                    "corrected": bool(o.corrected), "file_name": imp.file_name,
                    "import_id": imp.id, "row_ref": o.row_ref})
    return s, inst, out
