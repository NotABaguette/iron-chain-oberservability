"""Admin endpoints (role ``editor``). Every write is audited and drops the metrics cache."""
from __future__ import annotations

import importlib
import re
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from orechain.api import templates, uploads
from orechain.api.deps import (CurrentUser, get_db, product_id, record_write, require_editor,
                               v_enum, v_product, v_ym)
from orechain.core.jalali import parse_jdate, parse_ym
from orechain.core.security import hash_password
from orechain.core.textnorm import normalize_fa, to_number
from orechain.mapping.rules import validate_pattern
from orechain.metrics.common import ym as fmt_ym
from orechain.models import (ChainLink, ChainLinkInput, CollectorRun, Company, EnergyTariff,
                             MappingRule, NationalStat, OfficialRatio, PriceObs, Product, User)
from orechain.models.facts import NATIONAL_MEASURES

router = APIRouter(prefix="/admin", dependencies=[Depends(require_editor)])


def _codes(db: Session) -> dict[int, str]:
    return dict(db.execute(select(Product.id, Product.code)).all())


def _ids(db: Session) -> dict[str, int]:
    return {c: i for i, c in _codes(db).items()}


def _number(v: Any, name: str, positive: bool = False, allow_none: bool = False) -> float | None:
    if v is None or (isinstance(v, str) and v.strip() == ""):
        if allow_none:
            return None
        raise ValueError(f"{name} لازم است")
    try:
        f = to_number(v)
    except ValueError:
        raise ValueError(f"{name} عدد نیست: «{v}»") from None
    if f is None:
        if allow_none:
            return None
        raise ValueError(f"{name} لازم است")
    if f < 0 or (positive and f == 0):
        raise ValueError(f"{name} باید {'بزرگ‌تر از صفر' if positive else 'نامنفی'} باشد")
    return f


def _int(v: Any, name: str, lo: int, hi: int) -> int:
    f = _number(v, name)
    if f is None or f != int(f) or not lo <= f <= hi:
        raise ValueError(f"{name} باید عدد صحیح بین {lo} و {hi} باشد")
    return int(f)


def _xlsx(data: bytes, filename: str) -> Response:
    return Response(data, media_type=templates.XLSX_TYPE,
                    headers={"Content-Disposition": f'attachment; filename="{filename}"',
                             "Cache-Control": "no-store"})


def _422(errors: list[str]) -> HTTPException:
    more = f" (و {len(errors) - 5} خطای دیگر)" if len(errors) > 5 else ""
    return HTTPException(422, "؛ ".join(errors[:5]) + more)


# --- links ---------------------------------------------------------------------------

def _link_row(lk: ChainLink, codes: dict[int, str]) -> dict:
    return {"id": lk.id, "code": lk.code, "name_fa": lk.name_fa,
            "output": codes.get(lk.output_product_id),
            "inputs": [{"product": codes.get(i.product_id), "tons_per_ton": i.tons_per_ton}
                       for i in lk.inputs],
            "gas_m3": lk.gas_m3, "elec_kwh": lk.elec_kwh, "note": lk.note}


@router.get("/links")
def list_links(db: Session = Depends(get_db)) -> list[dict]:
    codes = _codes(db)
    return [_link_row(lk, codes) for lk in db.scalars(
        select(ChainLink).order_by(ChainLink.sort_order, ChainLink.id))]


class LinkInputBody(BaseModel):
    product: str
    tons_per_ton: float


class LinkBody(BaseModel):
    inputs: list[LinkInputBody]
    gas_m3: float
    elec_kwh: float
    note: str | None = None


@router.put("/links/{code}")
def update_link(code: str, body: LinkBody, db: Session = Depends(get_db),
                user: CurrentUser = Depends(require_editor)) -> dict:
    lk = db.scalar(select(ChainLink).where(ChainLink.code == code))
    if lk is None:
        raise HTTPException(404, f"حلقه‌ای با کد «{code}» وجود ندارد.")
    ids = _ids(db)
    errors, seen = [], set()
    if not body.inputs:
        errors.append("دست‌کم یک ورودی لازم است")
    for i in body.inputs:
        if i.product not in ids:
            errors.append(f"کد محصول نامعتبر: «{i.product}»")
        elif ids[i.product] == lk.output_product_id:
            errors.append("محصول خروجی نمی‌تواند ورودی همان حلقه باشد")
        if i.product in seen:
            errors.append(f"محصول «{i.product}» تکراری است")
        seen.add(i.product)
        if not 0 < i.tons_per_ton <= 20:
            errors.append("ضریب مصرف (تن به ازای تن) باید بین 0 و 20 باشد")
    if body.gas_m3 < 0 or body.elec_kwh < 0:
        errors.append("نُرم انرژی نمی‌تواند منفی باشد")
    if errors:
        raise _422(errors)
    lk.inputs.clear()
    db.flush()
    lk.inputs = [ChainLinkInput(product_id=ids[i.product], tons_per_ton=i.tons_per_ton)
                 for i in body.inputs]
    lk.gas_m3, lk.elec_kwh = body.gas_m3, body.elec_kwh
    if body.note is not None:
        lk.note = body.note
    db.flush()
    row = _link_row(lk, _codes(db))
    record_write(db, user, "link.update",
                 f"{code}: inputs={[(i.product, i.tons_per_ton) for i in body.inputs]} "
                 f"gas={body.gas_m3} elec={body.elec_kwh}")
    return row


# --- tariffs -------------------------------------------------------------------------

def _tariff_row(t: EnergyTariff) -> dict:
    return {"id": t.id, "carrier": t.carrier, "ym": fmt_ym(t.jyear, t.jmonth),
            "rial_per_unit": t.rial_per_unit, "note": t.note}


@router.get("/tariffs")
def list_tariffs(db: Session = Depends(get_db)) -> list[dict]:
    return [_tariff_row(t) for t in db.scalars(select(EnergyTariff).order_by(
        EnergyTariff.carrier, EnergyTariff.jyear, EnergyTariff.jmonth))]


class TariffBody(BaseModel):
    carrier: str
    ym: str
    rial_per_unit: float
    note: str | None = None


@router.post("/tariffs")
def upsert_tariff(body: TariffBody, db: Session = Depends(get_db),
                  user: CurrentUser = Depends(require_editor)) -> dict:
    carrier = v_enum(body.carrier, ("gas", "elec"), "حامل انرژی")
    y, m = parse_ym(v_ym(body.ym, required=True))
    if not body.rial_per_unit > 0:
        raise HTTPException(422, "نرخ باید بزرگ‌تر از صفر باشد.")
    t = db.scalar(select(EnergyTariff).where(EnergyTariff.carrier == carrier,
                                             EnergyTariff.jyear == y, EnergyTariff.jmonth == m))
    if t is None:
        t = EnergyTariff(carrier=carrier, jyear=y, jmonth=m)
        db.add(t)
    t.rial_per_unit, t.note = body.rial_per_unit, body.note
    db.flush()
    row = _tariff_row(t)
    record_write(db, user, "tariff.upsert", f"{carrier} {row['ym']} {body.rial_per_unit}")
    return row


@router.delete("/tariffs/{tid}")
def delete_tariff(tid: int, db: Session = Depends(get_db),
                  user: CurrentUser = Depends(require_editor)) -> dict:
    t = db.get(EnergyTariff, tid)
    if t is None:
        raise HTTPException(404, "این تعرفه وجود ندارد.")
    detail = f"{t.carrier} {fmt_ym(t.jyear, t.jmonth)} {t.rial_per_unit}"
    db.delete(t)
    record_write(db, user, "tariff.delete", detail)
    return {"ok": True}


# --- official ratios -----------------------------------------------------------------

def _ratio_row(r: OfficialRatio, codes: dict[int, str]) -> dict:
    return {"id": r.id, "product": codes.get(r.product_id),
            "ref_product": codes.get(r.ref_product_id), "min_pct": r.min_pct,
            "max_pct": r.max_pct, "from": fmt_ym(r.from_jyear, r.from_jmonth),
            "to": fmt_ym(r.to_jyear, r.to_jmonth) if r.to_jyear else None, "note": r.note}


@router.get("/official-ratios")
def list_ratios(db: Session = Depends(get_db)) -> list[dict]:
    codes = _codes(db)
    return [_ratio_row(r, codes) for r in db.scalars(select(OfficialRatio).order_by(
        OfficialRatio.product_id, OfficialRatio.from_jyear, OfficialRatio.from_jmonth))]


class RatioBody(BaseModel):
    model_config = {"populate_by_name": True}
    product: str
    ref_product: str
    min_pct: float | None = None
    max_pct: float | None = None
    from_: str | None = Field(None, alias="from")
    to: str | None = None
    note: str | None = None


@router.post("/official-ratios")
def upsert_ratio(body: RatioBody, db: Session = Depends(get_db),
                 user: CurrentUser = Depends(require_editor)) -> dict:
    p = product_id(db, v_product(db, body.product))
    rp = product_id(db, v_product(db, body.ref_product, "محصول مرجع"))
    if p == rp:
        raise HTTPException(422, "محصول و محصول مرجع نباید یکی باشند.")
    f = v_ym(body.from_, "ماه شروع", required=True)
    t = v_ym(body.to, "ماه پایان")
    if t and t < f:
        raise HTTPException(422, "ماه پایان نباید قبل از ماه شروع باشد.")
    if body.min_pct is None and body.max_pct is None:
        raise HTTPException(422, "دست‌کم یکی از حد پایین یا حد بالا لازم است.")
    for v in (body.min_pct, body.max_pct):
        if v is not None and not 0 < v <= 1000:
            raise HTTPException(422, "درصدها باید بین 0 و 1000 باشند.")
    if body.min_pct is not None and body.max_pct is not None and body.min_pct > body.max_pct:
        raise HTTPException(422, "حد پایین نباید از حد بالا بیشتر باشد.")
    fy, fm = parse_ym(f)
    ty, tm = parse_ym(t) if t else (None, None)
    r = db.scalar(select(OfficialRatio).where(
        OfficialRatio.product_id == p, OfficialRatio.ref_product_id == rp,
        OfficialRatio.from_jyear == fy, OfficialRatio.from_jmonth == fm))
    if r is None:
        r = OfficialRatio(product_id=p, ref_product_id=rp, from_jyear=fy, from_jmonth=fm)
        db.add(r)
    r.min_pct, r.max_pct, r.to_jyear, r.to_jmonth, r.note = (body.min_pct, body.max_pct, ty, tm,
                                                             body.note)
    db.flush()
    row = _ratio_row(r, _codes(db))
    record_write(db, user, "official_ratio.upsert",
                 f"{body.product}/{body.ref_product} from {f} to {t} "
                 f"{body.min_pct}-{body.max_pct}")
    return row


@router.delete("/official-ratios/{rid}")
def delete_ratio(rid: int, db: Session = Depends(get_db),
                 user: CurrentUser = Depends(require_editor)) -> dict:
    r = db.get(OfficialRatio, rid)
    if r is None:
        raise HTTPException(404, "این نسبت رسمی وجود ندارد.")
    db.delete(r)
    record_write(db, user, "official_ratio.delete", str(rid))
    return {"ok": True}


# --- mapping -------------------------------------------------------------------------

def _codal_resolve():
    try:
        return importlib.import_module("orechain.parsers.codal.resolve")
    except ModuleNotFoundError:
        return None


@router.get("/mapping/unmapped")
def unmapped(source: str | None = None, limit: int = Query(200, ge=1, le=2000),
             db: Session = Depends(get_db)) -> list[dict]:
    src = v_enum(source, ("ime", "codal"), "منبع", "")
    out: list[dict] = []
    if src in ("", "ime"):
        from orechain.mapping.apply import unmapped_ime
        out += [{"source": "ime", "raw_name": r["goods_name"], "category": r["category"],
                 "company": None, "count": r["rows"], "last_seen": r["last_jdate"]}
                for r in unmapped_ime(db, limit)]
    if src in ("", "codal"):
        mod = _codal_resolve()
        fn = getattr(mod, "unmapped_codal", None) if mod else None
        if fn is not None:
            cat = {"company_month": "PAS", "company_input_month": "BRM"}
            out += [{"source": "codal", "raw_name": r["raw_name"],
                     "category": cat.get(r["table"], r["table"]), "company": r["ticker"],
                     "count": r["rows"], "last_seen": r["last_period"]}
                    for r in fn(db, limit)]
    return out


def _rule_row(r: MappingRule, codes: dict[int, str], tickers: dict[int, str]) -> dict:
    return {"id": r.id, "source": r.source, "category": r.category, "pattern": r.pattern,
            "company": tickers.get(r.company_id) if r.company_id else None,
            "product": codes.get(r.product_id), "market": r.market,
            "is_benchmark": bool(r.is_benchmark), "priority": r.priority, "note": r.note}


@router.get("/mapping/rules")
def list_rules(source: str | None = None, db: Session = Depends(get_db)) -> list[dict]:
    src = v_enum(source, ("ime", "codal", "bazaar"), "منبع", "")
    q = select(MappingRule).order_by(MappingRule.source, MappingRule.priority.desc(),
                                     MappingRule.id)
    if src:
        q = q.where(MappingRule.source == src)
    codes = _codes(db)
    tickers = dict(db.execute(select(Company.id, Company.ticker)).all())
    return [_rule_row(r, codes, tickers) for r in db.scalars(q)]


class RuleBody(BaseModel):
    source: str
    category: str | None = None
    pattern: str | None = None
    company: str | None = None
    product: str
    market: str | None = None
    is_benchmark: bool = False
    priority: int = 0
    note: str | None = None


def _apply_source(db: Session, source: str) -> int:
    if source == "ime":
        from orechain.mapping.apply import apply_ime
        return int(apply_ime(db).get("changed", 0))
    if source == "codal":
        mod = _codal_resolve()
        fn = getattr(mod, "remap", None) if mod else None
        if fn is None:
            return 0
        res = fn(db) or {}
        return int(sum(v.get("changed", 0) for v in res.values() if isinstance(v, dict)))
    return 0


@router.post("/mapping/rules")
def create_rule(body: RuleBody, db: Session = Depends(get_db),
                user: CurrentUser = Depends(require_editor)) -> dict:
    src = v_enum(body.source, ("ime", "codal", "bazaar"), "منبع")
    pid = product_id(db, v_product(db, body.product))
    category = (body.category or "").strip() or None
    pattern = (body.pattern or "").strip() or None
    if category is None and pattern is None:
        raise HTTPException(422, "دست‌کم یکی از «دسته» یا «الگو» لازم است.")
    if pattern:
        try:
            validate_pattern(pattern)
        except (re.error, ValueError) as exc:
            raise HTTPException(422, f"الگوی عبارت منظم نامعتبر است: {exc}") from None
    company_id = None
    if body.company:
        company_id = db.scalar(select(Company.id).where(
            Company.ticker == normalize_fa(body.company)))
        if company_id is None:
            company_id = db.scalar(select(Company.id).where(Company.ticker == body.company))
        if company_id is None:
            raise HTTPException(422, f"شرکتی با نماد «{body.company}» ثبت نشده است.")
    market = v_enum(body.market, ("domestic", "export", "other"), "بازار", "") or None
    rule = MappingRule(source=src, category=category, pattern=pattern, company_id=company_id,
                       product_id=pid, market=market, is_benchmark=body.is_benchmark,
                       priority=body.priority, note=body.note)
    db.add(rule)
    db.flush()
    changed = _apply_source(db, src)
    rid = rule.id
    record_write(db, user, "mapping_rule.create",
                 f"{rid} {src} cat={category} pattern={pattern} -> {body.product}; "
                 f"changed {changed}")
    return {"id": rid, "mapped_rows": changed}


@router.delete("/mapping/rules/{rid}")
def delete_rule(rid: int, db: Session = Depends(get_db),
                user: CurrentUser = Depends(require_editor)) -> dict:
    r = db.get(MappingRule, rid)
    if r is None:
        raise HTTPException(404, "این قاعده وجود ندارد.")
    src = r.source
    db.delete(r)
    db.flush()
    changed = _apply_source(db, src)
    record_write(db, user, "mapping_rule.delete", f"{rid} {src}; changed {changed}")
    return {"mapped_rows": changed}


# --- national statistics -------------------------------------------------------------

def _stat_row(s: NationalStat, codes: dict[int, str]) -> dict:
    return {"id": s.id, "product": codes.get(s.product_id), "year": s.jyear,
            "month": s.jmonth, "measure": s.measure, "cumulative_value": s.cumulative_value,
            "status": s.status, "source_note": s.source_note}


@router.get("/national-stats")
def list_stats(product: str | None = None, year: int | None = None,
               db: Session = Depends(get_db)) -> list[dict]:
    q = select(NationalStat).order_by(NationalStat.product_id, NationalStat.jyear,
                                      NationalStat.jmonth, NationalStat.measure)
    if product:
        q = q.where(NationalStat.product_id == product_id(db, v_product(db, product)))
    if year is not None:
        q = q.where(NationalStat.jyear == year)
    codes = _codes(db)
    return [_stat_row(s, codes) for s in db.scalars(q)]


def _stat_validator(db: Session):
    ids = _ids(db)

    def validate(r: dict) -> dict:
        prod = str(r.get("product") or "").strip()
        if prod not in ids:
            raise ValueError(f"کد محصول نامعتبر: «{prod}»")
        meas = str(r.get("measure") or "").strip()
        if meas not in NATIONAL_MEASURES:
            raise ValueError(f"شاخص نامعتبر: «{meas}» (مجاز: {', '.join(NATIONAL_MEASURES)})")
        note = r.get("source_note")
        return {"product_id": ids[prod], "jyear": _int(r.get("year"), "سال", 1350, 1500),
                "jmonth": _int(r.get("month"), "ماه", 1, 12), "measure": meas,
                "cumulative_value": _number(r.get("cumulative_value"), "مقدار تجمعی"),
                "source_note": str(note).strip() if note not in (None, "") else None}
    return validate


def _save_stats(db: Session, user: CurrentUser, rows: list[dict]) -> int:
    for v in rows:
        s = db.scalar(select(NationalStat).where(
            NationalStat.product_id == v["product_id"], NationalStat.jyear == v["jyear"],
            NationalStat.jmonth == v["jmonth"], NationalStat.measure == v["measure"]))
        if s is None:
            s = NationalStat(**{k: v[k] for k in ("product_id", "jyear", "jmonth", "measure")})
            db.add(s)
        s.cumulative_value, s.source_note = v["cumulative_value"], v["source_note"]
        s.status, s.entered_by = "draft", user.username
    db.flush()
    return len(rows)


@router.post("/national-stats")
def upsert_stats(body: list[dict[str, Any]], db: Session = Depends(get_db),
                 user: CurrentUser = Depends(require_editor)) -> dict:
    validate = _stat_validator(db)
    good, errors = [], []
    for i, r in enumerate(body, start=1):
        try:
            good.append(validate(r))
        except ValueError as exc:
            errors.append(f"ردیف {i}: {exc}")
    if errors:
        raise _422(errors)
    n = _save_stats(db, user, good)
    record_write(db, user, "national_stat.upsert", f"{n} rows (draft)")
    return {"ok": True, "rows": n}


@router.post("/national-stats/upload")
def upload_stats(file: UploadFile = File(...), db: Session = Depends(get_db),
                 user: CurrentUser = Depends(require_editor)) -> dict:
    header, rows = uploads.read_table(file)
    uploads.check_columns(header, uploads.STAT_REQUIRED)
    res = uploads.import_rows(rows, _stat_validator(db), lambda g: _save_stats(db, user, g))
    if res["rows"]:
        record_write(db, user, "national_stat.upload",
                     f"{file.filename}: {res['rows']} rows (draft)")
    return res


@router.get("/national-stats/template")
def stats_template(db: Session = Depends(get_db)) -> Response:
    return _xlsx(templates.national_stats_template(db), "national-stats-template.xlsx")


class IdsBody(BaseModel):
    ids: list[int]


def _set_status(db: Session, user: CurrentUser, ids: list[int], status: str) -> dict:
    rows = db.scalars(select(NationalStat).where(NationalStat.id.in_(ids))).all() if ids else []
    for s in rows:
        s.status = status
    record_write(db, user, f"national_stat.{'approve' if status == 'approved' else 'unapprove'}",
                 f"ids={sorted(s.id for s in rows)}")
    return {"ok": True, "rows": len(rows)}


@router.post("/national-stats/approve")
def approve_stats(body: IdsBody, db: Session = Depends(get_db),
                  user: CurrentUser = Depends(require_editor)) -> dict:
    return _set_status(db, user, body.ids, "approved")


@router.post("/national-stats/unapprove")
def unapprove_stats(body: IdsBody, db: Session = Depends(get_db),
                    user: CurrentUser = Depends(require_editor)) -> dict:
    return _set_status(db, user, body.ids, "draft")


@router.delete("/national-stats/{sid}")
def delete_stat(sid: int, db: Session = Depends(get_db),
                user: CurrentUser = Depends(require_editor)) -> dict:
    s = db.get(NationalStat, sid)
    if s is None:
        raise HTTPException(404, "این ردیف آمار وجود ندارد.")
    db.delete(s)
    record_write(db, user, "national_stat.delete", str(sid))
    return {"ok": True}


# --- manual prices -------------------------------------------------------------------

CURRENCY_ALIASES = {"irr": "IRR", "rial": "IRR", "ریال": "IRR", "usd": "USD", "dollar": "USD",
                    "دلار": "USD", "$": "USD"}


def _price_row(p: PriceObs, codes: dict[int, str]) -> dict:
    from orechain.core.jalali import jdate_str
    return {"id": p.id, "product": codes.get(p.product_id), "source": p.source,
            "date": jdate_str(p.gdate), "price": p.price, "currency": p.currency,
            "basis": p.basis, "location": p.location or None, "note": p.note}


@router.get("/prices")
def list_prices(source: str | None = None, product: str | None = None,
                db: Session = Depends(get_db)) -> list[dict]:
    src = v_enum(source, ("bazaar", "global"), "منبع", "")
    q = select(PriceObs).order_by(PriceObs.gdate.desc(), PriceObs.id.desc())
    if src:
        q = q.where(PriceObs.source == src)
    if product:
        q = q.where(PriceObs.product_id == product_id(db, v_product(db, product)))
    codes = _codes(db)
    return [_price_row(p, codes) for p in db.scalars(q.limit(5000))]


def _price_validator(db: Session):
    ids = _ids(db)

    def validate(r: dict) -> dict:
        prod = str(r.get("product") or "").strip()
        if prod not in ids:
            raise ValueError(f"کد محصول نامعتبر: «{prod}»")
        src = str(r.get("source") or "").strip().lower()
        if src not in ("bazaar", "global"):
            raise ValueError(f"منبع باید bazaar یا global باشد: «{src}»")
        try:
            jd = parse_jdate(str(r.get("date") or ""))
        except ValueError:
            raise ValueError(f"تاریخ نامعتبر: «{r.get('date')}» (قالب: 1405/08/30)") from None
        cur_raw = str(r.get("currency") or "IRR").strip()
        cur = CURRENCY_ALIASES.get(cur_raw.lower(), cur_raw.upper())
        if cur not in ("IRR", "USD"):
            raise ValueError(f"واحد پول باید IRR یا USD باشد: «{cur_raw}»")
        basis = str(r.get("basis") or "ex_vat").strip().lower()
        if basis not in ("ex_vat", "inc_vat"):
            raise ValueError(f"مبنا باید ex_vat یا inc_vat باشد: «{basis}»")
        note = r.get("note")
        return {"product_id": ids[prod], "source": src, "gdate": jd.to_gregorian(),
                "jyear": jd.year, "jmonth": jd.month,
                "price": _number(r.get("price"), "قیمت", positive=True), "currency": cur,
                "basis": basis, "location": str(r.get("location") or "").strip(),
                "note": str(note).strip() if note not in (None, "") else None}
    return validate


def _save_prices(db: Session, rows: list[dict]) -> int:
    for v in rows:
        p = db.scalar(select(PriceObs).where(
            PriceObs.product_id == v["product_id"], PriceObs.source == v["source"],
            PriceObs.location == v["location"], PriceObs.gdate == v["gdate"]))
        if p is None:
            p = PriceObs(**{k: v[k] for k in ("product_id", "source", "location", "gdate")})
            db.add(p)
        for k in ("jyear", "jmonth", "price", "currency", "basis", "note"):
            setattr(p, k, v[k])
        db.flush()
    return len(rows)


@router.post("/prices")
def upsert_prices(body: list[dict[str, Any]], db: Session = Depends(get_db),
                  user: CurrentUser = Depends(require_editor)) -> dict:
    validate = _price_validator(db)
    good, errors = [], []
    for i, r in enumerate(body, start=1):
        try:
            good.append(validate(r))
        except ValueError as exc:
            errors.append(f"ردیف {i}: {exc}")
    if errors:
        raise _422(errors)
    n = _save_prices(db, good)
    record_write(db, user, "price.upsert", f"{n} rows")
    return {"ok": True, "rows": n}


@router.delete("/prices/{pid}")
def delete_price(pid: int, db: Session = Depends(get_db),
                 user: CurrentUser = Depends(require_editor)) -> dict:
    p = db.get(PriceObs, pid)
    if p is None:
        raise HTTPException(404, "این قیمت وجود ندارد.")
    db.delete(p)
    record_write(db, user, "price.delete", str(pid))
    return {"ok": True}


@router.post("/prices/upload")
def upload_prices(file: UploadFile = File(...), db: Session = Depends(get_db),
                  user: CurrentUser = Depends(require_editor)) -> dict:
    header, rows = uploads.read_table(file)
    uploads.check_columns(header, uploads.PRICE_REQUIRED)
    res = uploads.import_rows(rows, _price_validator(db), lambda g: _save_prices(db, g))
    if res["rows"]:
        record_write(db, user, "price.upload", f"{file.filename}: {res['rows']} rows")
    return res


@router.get("/prices/template")
def prices_template(db: Session = Depends(get_db)) -> Response:
    return _xlsx(templates.prices_template(db), "prices-template.xlsx")


# --- collector runs ------------------------------------------------------------------

@router.get("/collector-runs")
def collector_runs(limit: int = Query(50, ge=1, le=500), db: Session = Depends(get_db)
                   ) -> list[dict]:
    def iso(d):
        return d.isoformat(sep=" ", timespec="seconds") if d else None
    return [{"id": r.id, "collector": r.collector, "window": r.window, "status": r.status,
             "rows": r.rows, "error": r.error, "started_at": iso(r.started_at),
             "finished_at": iso(r.finished_at)}
            for r in db.scalars(select(CollectorRun).order_by(
                CollectorRun.started_at.desc(), CollectorRun.id.desc()).limit(limit))]


# --- users ---------------------------------------------------------------------------

USERNAME_RE = re.compile(r"^[A-Za-z0-9_.\-]{3,64}$")
MIN_PASSWORD = 8


def _user_row(u: User) -> dict:
    return {"id": u.id, "username": u.username, "role": u.role, "active": bool(u.active)}


@router.get("/users")
def list_users(db: Session = Depends(get_db)) -> list[dict]:
    return [_user_row(u) for u in db.scalars(select(User).order_by(User.username))]


class UserCreateBody(BaseModel):
    username: str
    password: str
    role: str


class UserUpdateBody(BaseModel):
    role: str
    active: bool
    password: str | None = None


@router.post("/users")
def create_user(body: UserCreateBody, db: Session = Depends(get_db),
                user: CurrentUser = Depends(require_editor)) -> dict:
    name = body.username.strip()
    if not USERNAME_RE.match(name):
        raise HTTPException(422, "نام کاربری باید ۳ تا ۶۴ حرف لاتین، رقم یا . _ - باشد.")
    if len(body.password) < MIN_PASSWORD:
        raise HTTPException(422, f"گذرواژه باید دست‌کم {MIN_PASSWORD} نویسه باشد.")
    role = v_enum(body.role, ("viewer", "editor"), "نقش")
    if db.scalar(select(User).where(User.username == name)):
        raise HTTPException(409, "این نام کاربری قبلاً ثبت شده است.")
    u = User(username=name, password_hash=hash_password(body.password), role=role, active=True)
    db.add(u)
    db.flush()
    row = _user_row(u)
    record_write(db, user, "user.add", f"{name} role={role}")
    return row


@router.put("/users/{uid}")
def update_user(uid: int, body: UserUpdateBody, db: Session = Depends(get_db),
                user: CurrentUser = Depends(require_editor)) -> dict:
    u = db.get(User, uid)
    if u is None:
        raise HTTPException(404, "این کاربر وجود ندارد.")
    role = v_enum(body.role, ("viewer", "editor"), "نقش")
    if user.id == uid and (role != "editor" or not body.active):
        raise HTTPException(400, "نمی‌توانید نقش یا وضعیت حساب خودتان را کاهش دهید.")
    if body.password:
        if len(body.password) < MIN_PASSWORD:
            raise HTTPException(422, f"گذرواژه باید دست‌کم {MIN_PASSWORD} نویسه باشد.")
        u.password_hash = hash_password(body.password)
    u.role, u.active = role, body.active
    db.flush()
    row = _user_row(u)
    record_write(db, user, "user.update",
                 f"{u.username} role={role} active={body.active}"
                 + (" password changed" if body.password else ""))
    return row
