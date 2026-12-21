"""Read-only data endpoints (any logged-in user)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from orechain.api.deps import (current_user, get_db, v_enum, v_product, v_products, v_ym)
from orechain.metrics import balance as m_balance
from orechain.metrics import codal as m_codal
from orechain.metrics import common, freshness, fx, margins, overview, prices, ratios
from orechain.models.facts import PARSE_STATUSES

router = APIRouter(dependencies=[Depends(current_user)])

SOURCES = prices.SOURCES
REFS = prices.REFS
METHODS = ("norm", "actual")
UNITS = ("rial", "usd")
GRAINS = ("month", "day")
SETTLEMENTS = ("headline", "cash", "credit", "split")


def _range(frm: str | None, to: str | None) -> tuple[str | None, str | None]:
    f, t = v_ym(frm, "ماه شروع"), v_ym(to, "ماه پایان")
    if f and t and f > t:
        raise HTTPException(422, "ماه شروع نباید بعد از ماه پایان باشد.")
    return f, t


@router.get("/meta")
def meta(db: Session = Depends(get_db)) -> dict:
    months = prices.data_months(db)
    cur = common.current_ym()
    return {
        "products": [{k: p[k] for k in ("code", "name_fa", "stage", "sort_order",
                                        "ime_settlement")}
                     for p in common.products(db)],
        "links": [{k: lk[k] for k in ("code", "name_fa", "output", "inputs", "gas_m3",
                                      "elec_kwh")} for lk in common.links(db)],
        "companies": [{k: c[k] for k in ("ticker", "name_fa", "profile")}
                      for c in common.companies(db)],
        "sources": [{"code": c, "name_fa": prices.SOURCE_NAMES[c]} for c in SOURCES],
        "freshness": freshness.freshness(db),
        "months": {"min": months[0] if months else cur, "max": cur},
    }


@router.get("/overview")
def get_overview(source: str | None = None, ref: str | None = None, method: str | None = None,
                 unit: str | None = None, db: Session = Depends(get_db)) -> dict:
    return overview.overview(db, v_enum(source, SOURCES, "منبع", "ime"),
                             v_enum(ref, REFS, "مرجع شمش", "codal_domestic"),
                             v_enum(method, METHODS, "روش انرژی", "norm"),
                             v_enum(unit, UNITS, "واحد", "rial"))


@router.get("/series/prices")
def series_prices(products: str | None = None, source: str | None = None,
                  unit: str | None = None, grain: str | None = None,
                  frm: str | None = Query(None, alias="from"),
                  to: str | None = None, settlement: str | None = None,
                  db: Session = Depends(get_db)) -> dict:
    f, t = _range(frm, to)
    src = v_enum(source, SOURCES, "منبع", "ime")
    stl = v_enum(settlement, SETTLEMENTS, "نوع تسویه", "headline")
    return prices.price_series(db, v_products(db, products), src,
                               v_enum(unit, UNITS, "واحد", "rial"),
                               v_enum(grain, GRAINS, "بازه زمانی", "month"), f, t,
                               stl if src == "ime" else "headline")


@router.get("/fx")
def get_fx(grain: str | None = None, frm: str | None = Query(None, alias="from"),
           to: str | None = None, db: Session = Depends(get_db)) -> dict:
    f, t = _range(frm, to)
    return fx.fx_series(db, v_enum(grain, GRAINS, "بازه زمانی", "month"), f, t)


@router.get("/ratios/ref")
def ratios_ref(source: str | None = None, ref: str | None = None, products: str | None = None,
               frm: str | None = Query(None, alias="from"), to: str | None = None,
               db: Session = Depends(get_db)) -> dict:
    f, t = _range(frm, to)
    return ratios.ratios_ref(db, v_enum(source, SOURCES, "منبع", "ime"),
                             v_enum(ref, REFS, "مرجع شمش", "codal_domestic"),
                             v_products(db, products), f, t)


@router.get("/ratios/matrix")
def ratios_matrix(ym: str | None = None, source: str | None = None,
                  db: Session = Depends(get_db)) -> dict:
    month = v_ym(ym) or common.last_ended_ym()
    return ratios.ratio_matrix(db, month, v_enum(source, SOURCES, "منبع", "ime"))


@router.get("/ratios/pair")
def ratios_pair(a: str | None = None, b: str | None = None, source_a: str | None = None,
                source_b: str | None = None, frm: str | None = Query(None, alias="from"),
                to: str | None = None, db: Session = Depends(get_db)) -> dict:
    f, t = _range(frm, to)
    return ratios.ratio_pair(db, v_product(db, a, "محصول صورت"), v_product(db, b, "محصول مخرج"),
                             v_enum(source_a, SOURCES, "منبع صورت", "ime"),
                             v_enum(source_b, SOURCES, "منبع مخرج", "ime"), f, t)


@router.get("/margins")
def get_margins(method: str | None = None, unit: str | None = None, source: str | None = None,
                frm: str | None = Query(None, alias="from"), to: str | None = None,
                db: Session = Depends(get_db)) -> dict:
    f, t = _range(frm, to)
    return margins.margins(db, v_enum(method, METHODS, "روش انرژی", "norm"),
                           v_enum(unit, UNITS, "واحد", "rial"),
                           v_enum(source, SOURCES, "منبع", "ime"), f, t)


@router.get("/balance")
def get_balance(product: str | None = None, db: Session = Depends(get_db)) -> dict:
    return m_balance.balance(db, v_product(db, product))


@router.get("/codal/billet")
def codal_billet(frm: str | None = Query(None, alias="from"), to: str | None = None,
                 db: Session = Depends(get_db)) -> dict:
    f, t = _range(frm, to)
    return m_codal.billet_table(db, f, t)


@router.get("/codal/company")
def codal_company(ticker: str | None = None, db: Session = Depends(get_db)) -> dict:
    if not ticker:
        raise HTTPException(422, "نماد شرکت لازم است.")
    view = m_codal.company_view(db, ticker.strip())
    if view is None:
        raise HTTPException(404, f"شرکتی با نماد «{ticker}» ثبت نشده است.")
    return view


@router.get("/codal/letters")
def codal_letters(ticker: str | None = None, status: str | None = None,
                  db: Session = Depends(get_db)) -> list[dict]:
    st = v_enum(status, PARSE_STATUSES, "وضعیت", "") or None
    return m_codal.letters(db, ticker or None, st)
