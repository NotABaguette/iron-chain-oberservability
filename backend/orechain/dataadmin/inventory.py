"""What each source holds: ``GET /api/admin/data/sources``.

Per source: ``rows`` (its main table: ime_trade, company_month, fx_rate, mkt_obs, and
price_obs + national_stat for ``manual``), ``first``/``last`` (Jalali dates of the data
itself: trade date, letter period end or company month, fx day, assessment date,
observation date / statistic month), ``raw_files``/``raw_bytes`` (its raw-store documents,
uncompressed size), ``last_run`` (newest ``collector_run`` of its collectors), ``auto``
(the scheduler switch) and ``job`` (its queued or running re-collect job). Additive:
``tables`` (row count of every table a reset of the source empties), ``imports`` (own
files imported), ``raw_sources``.
"""
from __future__ import annotations

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from orechain.core.jalali import format_ym, jdate_str, month_last_day
from orechain.dataadmin import COLLECTORS, NAMES_FA, RAW_SOURCES, SOURCES, jobs, switches
from orechain.globaldata import iso_utc
from orechain.models import (CodalFact, CodalLetter, CollectorRun, CompanyEnergyMonth,
                             CompanyInputMonth, CompanyMonth, DataImport, FxRate, ImeTrade,
                             MktImport, MktObs, NationalStat, PriceObs, RawDocument)

# Tables emptied by a reset of each source, in a safe delete order (children first).
TABLES = {
    "ime": (ImeTrade,),
    "codal": (CompanyMonth, CompanyEnergyMonth, CompanyInputMonth, CodalFact, CodalLetter),
    "fx": (FxRate,),
    "global": (MktObs, MktImport),
    "manual": (PriceObs, NationalStat),
}
MAIN = {"ime": ImeTrade, "codal": CompanyMonth, "fx": FxRate, "global": MktObs}


def _count(session: Session, model) -> int:
    return int(session.scalar(select(func.count()).select_from(model)) or 0)


def _jd(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        value = date.fromisoformat(value[:10])
    return jdate_str(value)


def _ym_last(code: int | None) -> str | None:
    if not code:
        return None
    return month_last_day(int(code) // 100, int(code) % 100)


def _ym_first(code: int | None) -> str | None:
    if not code:
        return None
    return f"{format_ym(int(code) // 100, int(code) % 100)}/01"


def _span(session: Session, source: str) -> tuple[str | None, str | None]:
    if source == "ime":
        lo, hi = session.execute(select(func.min(ImeTrade.gdate), func.max(ImeTrade.gdate))).one()
        return _jd(lo), _jd(hi)
    if source == "fx":
        lo, hi = session.execute(select(func.min(FxRate.gdate), func.max(FxRate.gdate))).one()
        return _jd(lo), _jd(hi)
    if source == "global":
        lo, hi = session.execute(select(func.min(MktObs.assess_date),
                                        func.max(MktObs.assess_date))).one()
        return _jd(lo), _jd(hi)
    if source == "codal":
        plo, phi = session.execute(select(func.min(CodalLetter.period_end),
                                          func.max(CodalLetter.period_end))).one()
        ym = CompanyMonth.jyear * 100 + CompanyMonth.jmonth
        mlo, mhi = session.execute(select(func.min(ym), func.max(ym))).one()
        firsts = [v for v in (plo, _ym_first(mlo)) if v]
        lasts = [v for v in (phi, _ym_last(mhi)) if v]
        return (min(firsts) if firsts else None), (max(lasts) if lasts else None)
    lo, hi = session.execute(select(func.min(PriceObs.gdate), func.max(PriceObs.gdate))).one()
    sym = NationalStat.jyear * 100 + NationalStat.jmonth
    slo, shi = session.execute(select(func.min(sym), func.max(sym))).one()
    firsts = [v for v in (_jd(lo), _ym_first(slo)) if v]
    lasts = [v for v in (_jd(hi), _ym_last(shi)) if v]
    return (min(firsts) if firsts else None), (max(lasts) if lasts else None)


def _last_run(session: Session, source: str) -> dict | None:
    names = COLLECTORS[source]
    if not names:
        return None
    r = session.scalar(select(CollectorRun).where(CollectorRun.collector.in_(names))
                       .order_by(CollectorRun.started_at.desc(), CollectorRun.id.desc())
                       .limit(1))
    if r is None:
        return None
    return {"collector": r.collector, "status": r.status, "finished_at": iso_utc(r.finished_at),
            "message": r.error, "window": r.window, "started_at": iso_utc(r.started_at)}


def source_row(session: Session, source: str) -> dict:
    tables = {m.__tablename__: _count(session, m) for m in TABLES[source]}
    if source == "manual":
        rows = tables["price_obs"] + tables["national_stat"]
    else:
        rows = tables[MAIN[source].__tablename__]
    first, last = _span(session, source)
    raw = RAW_SOURCES[source]
    raw_files, raw_bytes = (session.execute(
        select(func.count(), func.coalesce(func.sum(RawDocument.size), 0))
        .where(RawDocument.source.in_(raw))).one() if raw else (0, 0))
    if source == "global":
        q = select(func.count()).select_from(MktImport).where(MktImport.kind != "collector")
    else:
        q = select(func.count()).select_from(DataImport).where(DataImport.source == source)
    imports = int(session.scalar(q) or 0)
    return {"source": source, "name_fa": NAMES_FA[source], "rows": int(rows),
            "first": first, "last": last, "raw_files": int(raw_files),
            "raw_bytes": int(raw_bytes), "last_run": _last_run(session, source),
            "auto": switches.is_auto(source), "job": jobs.active(source),
            "tables": tables, "imports": imports, "raw_sources": list(raw)}


def sources(session: Session) -> list[dict]:
    return [source_row(session, s) for s in SOURCES]
