"""Data freshness per source: last date and ok / stale / empty.

Thresholds (days since the last date): IME 7, free dollar 4, bazaar 7, global 40;
Codal: latest resolved period ended more than 70 days ago (≈ 2 months);
national: latest approved month ended more than 100 days ago (≈ 3 months).
Global: the latest manual global price or the latest current value of a chain series'
primary instrument (what feeds the chain's global prices).
"""
from __future__ import annotations

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from orechain.core import clock
from orechain.core.jalali import jdate_str, month_last_day, to_gregorian
from orechain.models import CompanyMonth, FxRate, ImeTrade, MktObs, NationalStat, PriceObs

THRESHOLD_DAYS = {"ime": 7, "fx": 4, "bazaar": 7, "global": 40, "codal": 70, "national": 100}
NAMES = {"ime": "بورس کالا", "codal": "کدال", "fx": "دلار آزاد", "bazaar": "بازار آزاد",
         "global": "قیمت جهانی", "national": "آمار ملی"}
ORDER = ["ime", "codal", "fx", "bazaar", "global", "national"]


def _status(last: date | None, source: str, today: date) -> str:
    if last is None:
        return "empty"
    return "stale" if (today - last).days > THRESHOLD_DAYS[source] else "ok"


def _period_end(y: int | None, m: int | None) -> tuple[date | None, str | None]:
    if not y or not m:
        return None, None
    s = month_last_day(int(y), int(m))
    return to_gregorian(s), s


def freshness(session: Session, today: date | None = None) -> list[dict]:
    today = today or clock.tehran_date()
    last: dict[str, tuple[date | None, str | None]] = {}
    g = session.scalar(select(func.max(ImeTrade.gdate)).where(ImeTrade.qty > 0))
    last["ime"] = (g, jdate_str(g) if g else None)
    g = session.scalar(select(func.max(FxRate.gdate)).where(FxRate.kind == "free"))
    last["fx"] = (g, jdate_str(g) if g else None)
    for src in ("bazaar", "global"):
        g = session.scalar(select(func.max(PriceObs.gdate)).where(PriceObs.source == src))
        if src == "global":
            from orechain.globaldata.chain import chain_instruments
            ids = [inst.id for _, inst in chain_instruments(session).values()]
            s = session.scalar(select(func.max(MktObs.assess_date)).where(
                MktObs.instrument_id.in_(ids), MktObs.status == "current")) if ids else None
            if isinstance(g, str):
                g = date.fromisoformat(g)
            if isinstance(s, str):
                s = date.fromisoformat(s)
            g = max((d for d in (g, s) if d is not None), default=None)
        last[src] = (g, jdate_str(g) if g else None)
    p = session.scalar(select(func.max(CompanyMonth.jyear * 100 + CompanyMonth.jmonth)))
    last["codal"] = _period_end(p // 100, p % 100) if p else (None, None)
    p = session.scalar(select(func.max(NationalStat.jyear * 100 + NationalStat.jmonth))
                       .where(NationalStat.status == "approved"))
    last["national"] = _period_end(p // 100, p % 100) if p else (None, None)
    if isinstance(last["ime"][0], str):  # defensive: some drivers return strings
        last["ime"] = (date.fromisoformat(last["ime"][0]), last["ime"][1])
    out = []
    for src in ORDER:
        d, s = last[src]
        if isinstance(d, str):
            d = date.fromisoformat(d)
        out.append({"source": src, "name_fa": NAMES[src], "last_date": s,
                    "status": _status(d, src, today)})
    return out
