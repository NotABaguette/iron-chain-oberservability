"""Read side of the global series: ``GET /api/global/series``, ``GET /api/global/series/{code}``,
provenance ``kind=global`` and the MCP tool. Every series is readable by any logged-in user.

Only ``current`` observations are shown; pending revisions wait for an editor. ``stale``: the
latest value is older than its frequency allows (daily 7 days, twice weekly 10, weekly 14,
fortnightly 21, dekad 20, monthly 62, quarterly 120; unknown frequency 14).
"""
from __future__ import annotations

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from orechain.core import clock
from orechain.core.jalali import jdate_str, to_gregorian
from orechain.globaldata import iso_utc
from orechain.globaldata.catalog import Catalog
from orechain.models import MktImport, MktInstrument, MktObs, MktSeries, MktSpecVersion, Product

STALE_DAYS = {"daily": 7, "twice_weekly": 10, "weekly": 14, "fortnightly": 21, "dekad": 20,
              "monthly": 62, "quarterly": 120}
PROVIDER_FA = {"platts": "پلاتس (S&P Global)", "fastmarkets": "فست‌مارکتس (Metal Bulletin)",
               "metal_expert": "متال اکسپرت", "argus": "آرگوس", "mysteel": "مای‌استیل",
               "kallanish": "کالانیش", "bigmint": "بیگ‌مینت", "steelorbis": "استیل‌اوربیس",
               "world_bank": "بانک جهانی", "imf": "صندوق بین‌المللی پول", "fred": "FRED",
               "ecb": "بانک مرکزی اروپا", "exchange": "بورس کالای چین", "manual": "ورود دستی"}


class NotFound(Exception):
    """No such series / instrument / value; ``str(exc)`` is the Persian message."""


def unit_of(inst: MktInstrument) -> str:
    if inst.unit_text:
        return inst.unit_text
    return f"{inst.currency}/{inst.uom}" if inst.uom else inst.currency


def spec_dict(sp: MktSpecVersion | None) -> dict | None:
    if sp is None:
        return None
    return {"effective_from": sp.effective_from.isoformat() if sp.effective_from else None,
            "effective_from_jalali": jdate_str(sp.effective_from) if sp.effective_from else None,
            "text": sp.text, "fe_pct": sp.fe_pct, "moisture_pct": sp.moisture_pct,
            "notice_url": sp.notice_url}


def instrument_dict(catalog: Catalog, inst: MktInstrument, stats: dict | None = None) -> dict:
    st = (stats or {}).get(inst.id, {})
    return {"id": inst.id, "provider": inst.provider, "provider_fa": PROVIDER_FA.get(inst.provider),
            "symbol": inst.symbol, "bate": inst.bate, "calc_type": inst.calc_type,
            "currency": inst.currency, "uom": inst.uom, "unit": unit_of(inst),
            "basis": inst.basis, "frequency": inst.frequency,
            "publish_weekday": inst.publish_weekday, "description": inst.description,
            "attribution": inst.attribution, "status": inst.status,
            "primary": bool(inst.is_primary), "replaces": inst.replaces,
            "code_public": bool(inst.code_public), "verify": bool(inst.verify),
            "verify_note": inst.verify_note,
            "spec": spec_dict(catalog.current_spec(inst)),
            "last_date": jdate_str(st["last"]) if st.get("last") else None,
            "count": st.get("count", 0), "pending": st.get("pending", 0)}


def _stats(session: Session) -> dict[int, dict]:
    out: dict[int, dict] = {}
    for iid, last, n in session.execute(
            select(MktObs.instrument_id, func.max(MktObs.assess_date), func.count())
            .where(MktObs.status == "current").group_by(MktObs.instrument_id)):
        out[iid] = {"last": last, "count": n}
    for iid, n in session.execute(select(MktObs.instrument_id, func.count())
                                  .where(MktObs.status == "pending")
                                  .group_by(MktObs.instrument_id)):
        out.setdefault(iid, {})["pending"] = n
    return out


def is_stale(inst: MktInstrument, last: date | None, today: date | None = None) -> bool:
    if last is None:
        return False
    today = today or clock.tehran_date()
    return (today - last).days > STALE_DAYS.get(inst.frequency or "", 14)


def _latest(session: Session, inst: MktInstrument) -> MktObs | None:
    return session.scalar(select(MktObs).where(MktObs.instrument_id == inst.id,
                                               MktObs.status == "current")
                          .order_by(MktObs.assess_date.desc()).limit(1))


def _products(session: Session) -> dict[int, str]:
    return dict(session.execute(select(Product.id, Product.code)).all())


def series_list(session: Session) -> list[dict]:
    catalog = Catalog.load(session)
    stats = _stats(session)
    products = _products(session)
    by_series: dict[int, list[MktInstrument]] = {}
    for inst in catalog.instruments.values():
        by_series.setdefault(inst.series_id, []).append(inst)
    out = []
    for s in session.scalars(select(MktSeries).order_by(MktSeries.sort_order, MktSeries.id)):
        insts = sorted(by_series.get(s.id, []), key=lambda i: (i.sort_order, i.id))
        primary = next((i for i in insts if i.is_primary), insts[0] if insts else None)
        shown = primary if primary is not None and primary.id in stats and \
            stats[primary.id].get("last") else None
        if shown is None:  # the primary has no data yet: the newest of the others
            dated = [i for i in insts if stats.get(i.id, {}).get("last")]
            shown = max(dated, key=lambda i: stats[i.id]["last"]) if dated else None
        latest, stale = None, False
        if shown is not None:
            o = _latest(session, shown)
            latest = {"date": o.jdate, "gdate": o.assess_date.isoformat(), "value": o.value,
                      "unit": unit_of(shown), "instrument": shown.id,
                      "corrected": bool(o.corrected)}
            stale = is_stale(shown, o.assess_date)
        out.append({"code": s.code, "name_fa": s.name_fa, "name_en": s.name_en,
                    "product": products.get(s.product_id), "chain": bool(s.chain),
                    "rank": s.rank, "p1": bool(s.p1), "note": s.note,
                    "unit_display": unit_of(primary) if primary else None,
                    "primary": instrument_dict(catalog, primary, stats) if primary else None,
                    "instruments": [instrument_dict(catalog, i, stats) for i in insts],
                    "latest": latest, "stale": stale})
    return out


def _series(session: Session, code: str) -> MktSeries:
    s = session.scalar(select(MktSeries).where(MktSeries.code == code))
    if s is None:
        raise NotFound(f"سری جهانی با کد «{code}» در فهرست نیست.")
    return s


def _instrument(catalog: Catalog, s: MktSeries, instrument_id: int | None) -> MktInstrument:
    insts = [i for i in catalog.instruments.values() if i.series_id == s.id]
    if instrument_id is None:
        inst = next((i for i in insts if i.is_primary), insts[0] if insts else None)
        if inst is None:
            raise NotFound(f"سری «{s.code}» ابزاری ندارد.")
        return inst
    inst = next((i for i in insts if i.id == instrument_id), None)
    if inst is None:
        raise NotFound(f"ابزار {instrument_id} در سری «{s.code}» نیست.")
    return inst


def series_detail(session: Session, code: str, instrument_id: int | None = None,
                  frm: str | None = None, to: str | None = None) -> dict:
    """``frm``/``to``: Jalali days (inclusive)."""
    catalog = Catalog.load(session)
    s = _series(session, code)
    inst = _instrument(catalog, s, instrument_id)
    q = select(MktObs).where(MktObs.instrument_id == inst.id, MktObs.status == "current")
    if frm:
        q = q.where(MktObs.assess_date >= to_gregorian(frm))
    if to:
        q = q.where(MktObs.assess_date <= to_gregorian(to))
    rows = list(session.scalars(q.order_by(MktObs.assess_date)))
    pending = session.scalars(select(MktObs.jdate).where(MktObs.instrument_id == inst.id,
                                                         MktObs.status == "pending")
                              .order_by(MktObs.assess_date)).all()
    breaks = [{"date": jdate_str(b.effective_from), "gdate": b.effective_from.isoformat(),
               "from_spec": a.text, "to_spec": b.text, "notice_url": b.notice_url}
              for a, b in catalog.breaks(inst)]
    return {"code": s.code, "name_fa": s.name_fa, "name_en": s.name_en,
            "instrument": instrument_dict(catalog, inst, _stats(session)),
            "unit": unit_of(inst),
            "x": [o.jdate for o in rows], "values": [o.value for o in rows],
            "gdates": [o.assess_date.isoformat() for o in rows], "breaks": breaks,
            "corrected": [o.jdate for o in rows if o.corrected],
            "preliminary": [o.jdate for o in rows if o.preliminary],
            "pending": sorted(set(pending)), "attribution": inst.attribution}


# --- provenance ------------------------------------------------------------------------

def _evidence(session: Session, o: MktObs) -> dict:
    imp = session.get(MktImport, o.import_id)
    revs = session.scalars(select(MktObs).where(MktObs.instrument_id == o.instrument_id,
                                                MktObs.assess_date == o.assess_date)
                           .order_by(MktObs.revision)).all()
    return {"type": "import_file", "file_name": imp.file_name, "sha256": imp.sha256,
            "preset": imp.preset, "kind": imp.kind, "source_url": imp.source_url,
            "imported_by": imp.imported_by, "imported_at": iso_utc(imp.imported_at),
            "import_id": imp.id, "row_ref": o.row_ref, "corrected": bool(o.corrected),
            "preliminary": bool(o.preliminary),
            "revisions": [{"value": r.value, "revision": r.revision,
                           "recorded_at": iso_utc(r.recorded_at), "status": r.status,
                           "import_id": r.import_id, "corrected": bool(r.corrected),
                           "decided_by": r.decided_by} for r in revs],
            "evidence_file": {"name": imp.evidence_name, "sha256": imp.evidence_sha256}
            if imp.evidence_sha256 else None}


def observation_on(session: Session, inst: MktInstrument, day: str | None) -> MktObs | None:
    q = select(MktObs).where(MktObs.instrument_id == inst.id, MktObs.status == "current")
    if day:
        q = q.where(MktObs.assess_date <= to_gregorian(day))
    return session.scalar(q.order_by(MktObs.assess_date.desc()).limit(1))


def provenance_global(session: Session, code: str, instrument_id: int | None,
                      day: str | None) -> dict:
    catalog = Catalog.load(session)
    s = _series(session, code)
    inst = _instrument(catalog, s, instrument_id)
    o = observation_on(session, inst, day)
    if o is not None and day and o.jdate != day:
        gap = (to_gregorian(day) - o.assess_date).days
        if inst.frequency == "daily" or gap > STALE_DAYS.get(inst.frequency or "", 14):
            o = None
    if o is None:
        when = f" در {day}" if day else ""
        raise NotFound(f"برای {s.name_fa} ({inst.symbol}، {inst.bate}){when} مقداری ثبت "
                       f"نشده است.")
    spec = catalog.spec_on(inst, o.assess_date)
    exact = day is None or o.jdate == day
    method = (f"مقدار منتشرشدهٔ {PROVIDER_FA.get(inst.provider, inst.provider)} برای "
              f"{inst.symbol} (باته {inst.bate}، {inst.calc_type}) در {o.jdate}، بدون تغییر "
              f"و بدون میانگین‌گیری از منابع دیگر؛ {unit_of(inst)}"
              + (f"؛ مشخصات: {spec.text}" if spec else "")
              + ("" if exact else f"؛ نزدیک‌ترین مقدار پیش از {day}") + ".")
    source = {"code": "global", "name_fa": PROVIDER_FA.get(inst.provider, inst.provider),
              "url": None}
    title = f"{s.name_fa}، {inst.symbol} ({inst.bate})، {o.jdate}"
    per = {"ym": o.jdate[:7], "from": o.jdate, "to": o.jdate, "day": o.jdate}
    imp = session.get(MktImport, o.import_id)
    return {"kind": "global", "title_fa": title, "value": o.value, "unit": unit_of(inst),
            "method_fa": method, "source": source, "period": per,
            "updated_at": iso_utc(imp.imported_at), "evidence": _evidence(session, o),
            "components": [], "links": [], "attribution": inst.attribution,
            "spec": spec_dict(spec),
            "ref": {"kind": "global", "series": s.code, "instrument": inst.id, "day": o.jdate}}


# --- MCP -------------------------------------------------------------------------------

def mcp_series(session: Session, code: str | None, instrument_id: int | None,
               frm: str | None, to: str | None) -> dict:
    if not code:
        return {"items": series_list(session)}
    return series_detail(session, code, instrument_id, frm, to)
