"""Data trust endpoints (any logged-in user): ``GET /api/quality``, ``GET /api/provenance``."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from orechain.api.deps import bad, current_user, get_db, v_day, v_enum, v_product, v_ym
from orechain.globaldata import read as g_read
from orechain.metrics import common
from orechain.metrics import prices as m_prices
from orechain.metrics import provenance as prov
from orechain.metrics import quality as m_quality

router = APIRouter(dependencies=[Depends(current_user)])

SOURCES = m_prices.SOURCES
REFS = m_prices.REFS
METHODS = ("norm", "actual")


@router.get("/quality")
def get_quality(db: Session = Depends(get_db)) -> dict:
    return m_quality.quality(db)


def _period(ym: str | None, day: str | None, allow_day: bool = True) -> tuple[str | None, str | None]:
    has_ym = ym is not None and str(ym).strip() != ""
    has_day = day is not None and str(day).strip() != ""
    if has_ym and has_day:
        raise bad("فقط یکی از ماه (ym) یا روز (day) را بدهید.")
    if has_day:
        if not allow_day:
            raise bad("این مقدار ماهانه است؛ به جای روز (day) ماه (ym) را بدهید.")
        return None, v_day(day, "روز")
    return v_ym(ym, "ماه", required=True), None


def provenance_query(db: Session, kind: str | None = None, product: str | None = None,
                     source: str | None = None, ym: str | None = None, day: str | None = None,
                     fx: str | None = None, ticker: str | None = None, market: str | None = None,
                     ref: str | None = None, b: str | None = None, source_b: str | None = None,
                     link: str | None = None, method: str | None = None,
                     metric: str | None = None, series: str | None = None,
                     instrument: str | int | None = None,
                     settlement: str | None = None) -> dict:
    """Validate a ProvRef (422 with a Persian detail) and build its provenance (404 if none)."""
    k = v_enum(kind, prov.KINDS, "نوع (kind)")
    if k == "global":
        if not series or not str(series).strip():
            raise bad("کد سری جهانی (series) لازم است.")
        inst = None
        if instrument is not None and str(instrument).strip() != "":
            try:
                inst = int(instrument)
            except (TypeError, ValueError):
                raise bad(f"شناسهٔ ابزار (instrument) نامعتبر است: «{instrument}».") from None
        d = v_day(day, "روز") if day is not None and str(day).strip() != "" else None
        try:
            return g_read.provenance_global(db, str(series).strip(), inst, d)
        except g_read.NotFound as exc:
            raise HTTPException(404, str(exc)) from None
    try:
        if k == "price":
            src = v_enum(source, SOURCES, "منبع", "ime")
            code = v_product(db, product)
            m, d = _period(ym, day, allow_day=src != "codal")
            stl = v_enum(settlement, prov.PROV_SETTLEMENTS, "نوع تسویه (settlement)",
                         "headline")
            return prov.provenance_price(db, code, src, m, d, stl)
        if k == "fx":
            kind_fx = v_enum(fx, prov.FX_KINDS, "نوع دلار (fx)", "free")
            m, d = _period(ym, day)
            return prov.provenance_fx(db, kind_fx, m, d)
        if k == "codal":
            if not ticker or not ticker.strip():
                raise bad("نماد شرکت (ticker) لازم است.")
            m, _ = _period(ym, day, allow_day=False)
            code = v_product(db, product) if product else None
            mk = v_enum(market, prov.MARKETS, "بازار (market)", "domestic")
            return prov.provenance_codal(db, ticker.strip(), m, code, mk)
        if k == "ratio":
            src = v_enum(source, SOURCES, "منبع", "ime")
            code = v_product(db, product)
            m, _ = _period(ym, day, allow_day=False)
            has_ref, has_b = bool(ref), bool(b)
            if has_ref == has_b:
                raise bad("دقیقاً یکی از مرجع شمش (ref) یا محصول مخرج (b) را بدهید.")
            if has_ref:
                return prov.provenance_ratio(db, code, src, m, ref=v_enum(ref, REFS, "مرجع شمش"))
            src_b = v_enum(source_b, SOURCES, "منبع مخرج", src)
            return prov.provenance_ratio(db, code, src, m, b=v_product(db, b, "محصول مخرج"),
                                         source_b=src_b)
        # margin
        if not link:
            raise bad("کد حلقه (link) لازم است.")
        codes = [lk["code"] for lk in common.links(db)]
        if link not in codes:
            raise bad(f"کد حلقه نامعتبر است: «{link}»؛ مقدارهای مجاز: {', '.join(codes)}.")
        mth = v_enum(method, METHODS, "روش انرژی", "norm")
        src = v_enum(source, SOURCES, "منبع", "ime")
        met = v_enum(metric, prov.METRICS, "شاخص (metric)", "margin")
        m, _ = _period(ym, day, allow_day=False)
        return prov.provenance_margin(db, link, mth, src, m, met)
    except prov.NotFound as exc:
        raise HTTPException(404, str(exc)) from None


@router.get("/provenance")
def get_provenance(kind: str | None = None, product: str | None = None,
                   source: str | None = None, ym: str | None = None, day: str | None = None,
                   fx: str | None = None, ticker: str | None = None, market: str | None = None,
                   ref: str | None = None, b: str | None = None, source_b: str | None = None,
                   link: str | None = None, method: str | None = None,
                   metric: str | None = None, series: str | None = None,
                   instrument: str | None = None, settlement: str | None = None,
                   db: Session = Depends(get_db)) -> dict:
    return provenance_query(db, kind=kind, product=product, source=source, ym=ym, day=day,
                            fx=fx, ticker=ticker, market=market, ref=ref, b=b,
                            source_b=source_b, link=link, method=method, metric=metric,
                            series=series, instrument=instrument, settlement=settlement)
