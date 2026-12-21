"""Provenance for ``GET /api/provenance``: the evidence behind one number of the dashboard.

Every value is taken from the same metrics function, with the same rounding, as the
endpoint that shows it, so they agree exactly:

- ``price``: ``/api/series/prices`` (``unit=rial``) — IME: volume-weighted mean of the
  benchmark trades of one settlement selection (``settlement``: ``headline`` by default,
  ``cash``, ``credit`` or ``unknown``; ``core.settlement``) (evidence: those trades, the 20
  largest by value, each with IME's «نوع تسویه» text; top-level ``other_group``: the other
  labelled group in the same period, or null); Codal: tracked companies' domestic
  Σ amount × 10⁶ ÷ Σ tons (evidence: the letter and its parsed rows);
  bazaar / global: mean of the manual observations, ex-VAT, USD at that day's free rate
  (evidence: the observations; the audit log records who wrote prices and when, but not
  per row, so the writes are listed separately). Global for a product with a chain series:
  the primary instrument's values (evidence type ``global_series``: each value with its
  file, row and the free-dollar rate used; the rial figure is derived).
- ``fx``: ``/api/fx`` — monthly mean of daily closes, or one day's close.
- ``codal``: a company's month — with ``product`` the rate (rial per ton) of ``market``
  (domestic by default; ``export``; ``blend`` = both), which for فخوز billet equals
  ``/api/codal/billet``; without ``product`` the month's total sales (million rial).
- ``ratio``: ``/api/ratios/ref`` (``ref``) or ``/api/ratios/pair`` (``b``, both from
  ``source`` unless ``source_b`` is given).
- ``margin``: ``/api/margins`` (``unit=rial``); ``metric`` picks margin (default),
  spread, energy or margin_pct.
- ``global``: one published value of a global series (``series``, optional ``instrument``,
  ``day``): evidence type ``import_file`` (``globaldata.read.provenance_global``).

Rows that came from the owner's own file (``import_id`` set; ``dataadmin.imports``) carry
their file in the evidence rows (``import_id``, ``file_name``, ``row_ref``) and the evidence
lists the files (``files``: file name, sha256, who, when). When every row behind the value
is from files, the evidence type is ``import_file`` (with ``source_type`` = the usual type
and the main file's ``file_name``, ``sha256``, ``imported_by``, ``imported_at``).

Functions raise ``NotFound`` (Persian message) when there is no such value; parameter
validation is the caller's (``api.routes_quality``).
"""
from __future__ import annotations

from collections import Counter
from datetime import UTC, date, datetime

import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from orechain.core import settlement as stl
from orechain.core.jalali import days_in_month, jdate_str, parse_ym, to_gregorian
from orechain.metrics import margins as m_margins
from orechain.metrics import prices as m_prices
from orechain.metrics.codal import codal_url
from orechain.metrics.common import (daily_fx, div, fx_frame, fx_monthly, links, num,
                                     product_maps, tariff_at, tariffs, vat_rate)
from orechain.models import (AuditLog, CodalLetter, CollectorRun, Company, CompanyMonth,
                             DataImport, FxRate, ImeTrade, MktImport, PriceObs, Product,
                             RawDocument)

KINDS = ("price", "fx", "codal", "ratio", "margin", "global")
FX_KINDS = ("free", "nima")
MARKETS = ("domestic", "export", "blend")
METRICS = ("margin", "spread", "energy", "margin_pct")
SHOWN_MAX = 20
MONTHS_FA = ("فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور", "مهر", "آبان", "آذر",
             "دی", "بهمن", "اسفند")
FX_NAMES = {"free": "دلار آزاد", "nima": "دلار نیما"}
FX_SLUGS = {"free": "price_dollar_rl", "nima": "nima_sell_usd"}
MARKET_FA = {"domestic": "فروش داخلی", "export": "صادرات", "blend": "داخلی و صادراتی"}
METHOD_FA = {"norm": "انرژی به روش نُرم", "actual": "انرژی واقعی کدال"}
METRIC_FA = {"margin": "حاشیه", "spread": "اختلاف قیمت", "energy": "هزینهٔ انرژی",
             "margin_pct": "درصد حاشیه"}
SOURCE_INFO = {
    "ime": ("بورس کالا", "https://www.ime.co.ir/"),
    "codal": ("کدال", "https://www.codal.ir/"),
    "bazaar": ("بازار آزاد", None),
    "global": ("قیمت جهانی", None),
    "fx": ("TGJU", "https://www.tgju.org/"),
}
REF_PROV = {"codal_domestic": "domestic", "codal_export": "export", "codal_blend": "blend"}


class NotFound(Exception):
    """No such value; ``str(exc)`` is the Persian message for the 404 ``detail``."""


# --- helpers --------------------------------------------------------------------------

def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def month_fa(ym: str) -> str:
    y, m = parse_ym(ym)
    return f"{MONTHS_FA[m - 1]} {y}"


def period(ym: str | None, day: str | None) -> dict:
    if day:
        return {"ym": day[:7], "from": day, "to": day, "day": day}
    y, m = parse_ym(ym)
    return {"ym": ym, "from": f"{ym}/01", "to": f"{ym}/{days_in_month(y, m):02d}", "day": None}


def _when(ym: str | None, day: str | None) -> str:
    return day if day else month_fa(ym)


def _source(code: str) -> dict:
    name, url = SOURCE_INFO[code]
    return {"code": code, "name_fa": name, "url": url}


def _name(session: Session, code: str) -> str:
    _, by_code = product_maps(session)
    return by_code[code]["name_fa"] if code in by_code else code


def _pid(session: Session, code: str) -> int | None:
    id2code, _ = product_maps(session)
    return next((i for i, c in id2code.items() if c == code), None)


def _gday(day: str) -> date:
    return to_gregorian(day)


def _doc(kind: str, title: str, value, unit: str, method: str, source: dict, per: dict,
         updated: datetime | None, evidence: dict, components: list | None = None,
         links_: list | None = None, **extra) -> dict:
    return {"kind": kind, "title_fa": title, "value": value, "unit": unit, "method_fa": method,
            "source": source, "period": per, "updated_at": _iso(updated), "evidence": evidence,
            "components": components or [], "links": links_ or [], **extra}


def _imports(session: Session, ids) -> dict[int, dict]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {i.id: {"import_id": i.id, "file_name": i.file_name, "sha256": i.sha256,
                   "imported_by": i.imported_by, "imported_at": _iso(i.imported_at)}
            for i in session.scalars(select(DataImport).where(DataImport.id.in_(ids)))}


def _with_files(session: Session, ev: dict, shown: list[tuple[int | None, str | None]],
                all_ids: list[int | None]) -> dict:
    """Mark own-file rows (``shown`` is aligned with ``ev["rows"]``); see module docstring."""
    info = _imports(session, all_ids)
    if not info:
        return ev
    for row, (iid, ref) in zip(ev["rows"], shown):
        if iid in info:
            row.update(import_id=iid, file_name=info[iid]["file_name"], row_ref=ref)
    ev["files"] = sorted(info.values(), key=lambda f: f["import_id"])
    if all_ids and all(i in info for i in all_ids):
        main = info[Counter(all_ids).most_common(1)[0][0]]
        ev["source_type"], ev["type"] = ev["type"], "import_file"
        ev.update({k: main[k] for k in ("import_id", "file_name", "sha256", "imported_by",
                                         "imported_at")})
    return ev


def source_updated(session: Session, source: str) -> datetime | None:
    """When the data of a source last changed (fetch time, or the last manual write)."""
    if source in ("ime", "codal"):
        return session.scalar(select(func.max(RawDocument.fetched_at))
                              .where(RawDocument.source == source))
    if source == "fx":
        return session.scalar(select(func.max(CollectorRun.finished_at)).where(
            CollectorRun.collector == "fx_tgju", CollectorRun.status == "ok"))
    manual = session.scalar(select(func.max(AuditLog.at)).where(AuditLog.action.like("price.%")))
    if source == "global":
        return _latest(manual, session.scalar(select(func.max(MktImport.imported_at))))
    return manual


def _latest(*values: datetime | None) -> datetime | None:
    vals = [v if v.tzinfo else v.replace(tzinfo=UTC) for v in values if v is not None]
    return max(vals) if vals else None


# --- price -----------------------------------------------------------------------------

PROV_SETTLEMENTS = ("headline", *stl.GROUPS)


def price_value(session: Session, product: str, source: str, ym: str | None,
                day: str | None, settlement: str = "headline") -> float | None:
    """The rial value ``/api/series/prices`` shows for this product, source and period
    (``settlement`` applies to ime only)."""
    if day:
        if source == "ime":
            df = m_prices.ime_daily(session, settlement)
        else:
            df = m_prices.obs_agg(session, source, "rial", "day")
        if df.empty:
            return None
        hit = df[(df["product"] == product) & (df["jdate"] == day)]
        v = float(hit["price"].iloc[0]) if not hit.empty else None
    elif source in ("bazaar", "global"):
        df = m_prices.obs_agg(session, source, "rial", "month")
        hit = df[(df["product"] == product) & (df["ym"] == ym)] if not df.empty else df
        v = float(hit["price"].iloc[0]) if not hit.empty and not pd.isna(hit["price"].iloc[0]) else None
    else:
        v = m_prices.monthly_prices(session, source, *((settlement,) if source == "ime" else ())
                                    ).get(product, {}).get(ym)
    return m_prices._round_price(v, "rial")


def price_ref(product: str, source: str, ym: str | None = None, day: str | None = None,
              settlement: str = "headline") -> dict:
    ref = {"kind": "price", "product": product, "source": source}
    ref.update({"day": day} if day else {"ym": ym})
    if source == "ime" and settlement != "headline":
        ref["settlement"] = settlement
    return ref


def _ime_rows(session: Session, product: str, ym: str | None, day: str | None) -> list:
    """Every usable benchmark trade of the product in the period (all settlement groups)."""
    pid = _pid(session, product)
    q = select(ImeTrade).where(ImeTrade.product_id == pid, ImeTrade.is_benchmark.is_(True),
                               ImeTrade.qty > 0, ImeTrade.price_avg > 0)
    if day:
        q = q.where(ImeTrade.gdate == _gday(day))
    else:
        y, m = parse_ym(ym)
        q = q.where(ImeTrade.jyear == y, ImeTrade.jmonth == m)
    return [t for t in session.scalars(q) if m_prices._is_rial(t.currency)]


def _ime_selection(session: Session, product: str, trades: list, settlement: str
                   ) -> tuple[str, list, list, str | None]:
    """(group shown, its trades, the other labelled group's trades, that group or None), with
    the same headline rule as ``prices.ime_lots``."""
    head = product_maps(session)[1][product]["ime_settlement"]
    unl = m_prices.headline_unlabelled_months(session).get(product, set())
    group = head if settlement == "headline" else settlement
    mine = [t for t in trades if stl.group_of(t.settlement) == group]
    if settlement == "headline":
        mine += [t for t in trades if stl.group_of(t.settlement) == stl.UNKNOWN
                 and f"{t.jyear:04d}/{t.jmonth:02d}" in unl]
        if mine and all(stl.group_of(t.settlement) == stl.UNKNOWN for t in mine):
            return stl.UNKNOWN, mine, [], None
    if group == stl.UNKNOWN:
        return group, mine, [], None
    other = stl.CREDIT if group == stl.CASH else stl.CASH
    return group, mine, [t for t in trades if stl.group_of(t.settlement) == other], other


def _weighted(trades: list) -> float | None:
    q = sum(t.qty for t in trades)
    return sum(t.price_avg * t.qty for t in trades) / q if q > 0 else None


def _price_ime(session: Session, product: str, ym: str | None, day: str | None,
               settlement: str = "headline") -> tuple[str, dict, list, datetime | None]:
    group, trades, others, other = _ime_selection(
        session, product, _ime_rows(session, product, ym, day), settlement)
    trades.sort(key=lambda t: (-(t.price_avg * t.qty), t.jdate, t.report_pk))
    docs = {t.raw_document_id for t in trades if t.raw_document_id}
    updated = session.scalar(select(func.max(RawDocument.fetched_at))
                             .where(RawDocument.id.in_(docs))) if docs else None
    rows = [{"date": t.jdate, "symbol": t.symbol, "goods_name": t.goods_name,
             "producer": t.producer, "contract_type": t.contract_type, "qty": num(t.qty),
             "price": num(t.price_avg, 0), "value_rial": num(t.price_avg * t.qty, 0),
             "settlement": t.settlement, "report_pk": t.report_pk}
            for t in trades[:SHOWN_MAX]]
    span = "روز" if day else "ماه"
    method = (f"میانگین وزنی قیمت معاملات شاخص {_name(session, product)} در {span} "
              f"(Σ قیمت × تناژ ÷ Σ تناژ)؛ فقط معاملات ریالی با تناژ و قیمت مثبت. "
              + _ime_method(session, product, group, trades))
    evidence = {"type": "ime_trades", "count": len(trades), "shown": len(rows),
                "qty_total": num(sum(t.qty for t in trades), 1), "rows": rows,
                "settlement": group, "settlement_fa": stl.name_fa(group)}
    other_group = None
    if others:
        other_group = {"settlement": other, "settlement_fa": stl.name_fa(other),
                                   "price": num(_weighted(others), 0),
                                   "qty_total": num(sum(t.qty for t in others), 1),
                                   "count": len(others)}
    evidence = _with_files(session, evidence, [(t.import_id, t.row_ref) for t in trades[:SHOWN_MAX]],
                           [t.import_id for t in trades])
    evidence["other_group"] = other_group  # moved to the document's top level by the caller
    lk = [{"label_fa": "گزارش معاملات بورس کالا", "url": "https://www.ime.co.ir/"}]
    return method, evidence, lk, updated


def _ime_method(session: Session, product: str, group: str, trades: list) -> str:
    """The contract types the benchmark spec allows and those really traded, and the
    settlement group."""
    spec = session.scalar(select(Product.benchmark_spec).where(Product.code == product))
    used = sorted({t.contract_type for t in trades if t.contract_type})
    out = f"مشخصهٔ شاخص: {spec}؛ " if spec else ""
    out += f"نوع قرارداد در این معاملات: {'، '.join(used) or 'نامشخص'}؛ "
    if group == stl.UNKNOWN:
        out += ("نوع تسویه: نامشخص (در این دوره «نوع تسویه» در گزارش بورس کالا خالی است؛ "
                "هیچ معاملهٔ شاخصی برچسب تسویه ندارد).")
    else:
        texts = " یا ".join(f"«{x}»" for x in stl.TEXTS_FA[group])
        out += (f"نوع تسویه: {stl.name_fa(group)} ({texts}). معاملات گروه دیگر جدا نشان داده "
                f"می‌شوند و با این گروه میانگین گرفته نمی‌شوند.")
    return out


def _letter_doc(lt: CodalLetter | None) -> dict:
    if lt is None:
        return {"tracing_no": None, "title": None, "publish_dt": None, "url": None,
                "is_amendment": False}
    return {"tracing_no": lt.tracing_no, "title": lt.title, "publish_dt": lt.publish_dt,
            "url": codal_url(lt.url), "is_amendment": bool(lt.is_amendment)}


def _cm_row(r: CompanyMonth, id2code: dict, ticker: str | None = None) -> dict:
    out = {"raw_name": r.raw_name, "product": id2code.get(r.product_id), "market": r.market,
           "sales_qty": num(r.sales_qty), "amount": num(r.sales_amount),
           "rate": num(r.rate, 0), "check_note": r.check_note, "tracing_no": r.letter_id,
           "prod_qty": num(r.prod_qty)}
    if ticker is not None:
        out["ticker"] = ticker
    return out


def _letters_evidence(session: Session, rows: list[tuple[CompanyMonth, str]]
                      ) -> tuple[dict, list, datetime | None]:
    id2code, _ = product_maps(session)
    ids = [r.letter_id for r, _ in rows if r.letter_id]
    letters = {lt.tracing_no: lt for lt in session.scalars(
        select(CodalLetter).where(CodalLetter.tracing_no.in_(ids)))} if ids else {}
    main = None
    if ids:
        weight = Counter()
        for r, _ in rows:
            if r.letter_id:
                weight[r.letter_id] += abs(r.sales_amount or 0) + 1e-9
        main = letters.get(weight.most_common(1)[0][0])
    ev = {"type": "codal_letter", **_letter_doc(main),
          "rows": [_cm_row(r, id2code, t) for r, t in rows]}
    ev = _with_files(session, ev, [(r.import_id, r.row_ref) for r, _ in rows],
                     [r.import_id for r, _ in rows])
    lk = [{"label_fa": f"نامه {lt.tracing_no} در کدال" if len(letters) > 1 else "نامه در کدال",
           "url": codal_url(lt.url)} for lt in letters.values() if lt.url]
    docs = [lt.raw_document_id for lt in letters.values() if lt.raw_document_id]
    updated = session.scalar(select(func.max(RawDocument.fetched_at))
                             .where(RawDocument.id.in_(docs))) if docs else None
    return ev, lk, updated


def _price_codal(session: Session, product: str, ym: str) -> tuple[str, dict, list, datetime | None]:
    pid = _pid(session, product)
    y, m = parse_ym(ym)
    rows = session.execute(
        select(CompanyMonth, Company.ticker).join(Company, Company.id == CompanyMonth.company_id)
        .where(CompanyMonth.product_id == pid, CompanyMonth.jyear == y, CompanyMonth.jmonth == m,
               CompanyMonth.market == "domestic", Company.tracked.is_(True))
        .order_by(Company.id, CompanyMonth.raw_name)).all()
    rows = [(r, t) for r, t in rows if (r.sales_qty or 0) > 0 and (r.sales_amount or 0) > 0]
    ev, lk, updated = _letters_evidence(session, rows)
    tickers = sorted({t for _, t in rows})
    method = (f"نرخ فروش داخلی {_name(session, product)} در گزارش ماهانهٔ کدال: Σ مبلغ فروش "
              f"(میلیون ریال) × 10⁶ ÷ Σ مقدار فروش (تن) ردیف‌های داخلی شرکت‌های پایش‌شده "
              f"({'، '.join(tickers)}).")
    return method, ev, lk, updated


def _price_manual(session: Session, product: str, source: str, ym: str | None,
                  day: str | None) -> tuple[str, dict, list, datetime | None]:
    pid = _pid(session, product)
    q = select(PriceObs).where(PriceObs.product_id == pid, PriceObs.source == source,
                               PriceObs.price > 0).order_by(PriceObs.gdate, PriceObs.location)
    if day:
        q = q.where(PriceObs.gdate == _gday(day))
    else:
        y, m = parse_ym(ym)
        q = q.where(PriceObs.jyear == y, PriceObs.jmonth == m)
    fx = daily_fx(session, "free")
    rows = []
    for o in session.scalars(q):
        p = float(o.price)  # the conversion of metrics.prices.obs_frame, row by row
        if o.basis == "inc_vat":
            p = p / (1 + vat_rate(int(o.jyear)))
        rate = fx.on(o.gdate)
        rial = (p * rate if rate else None) if (o.currency or "IRR").upper() == "USD" else p
        rows.append({"date": _jd(o.gdate), "value": num(rial, 0), "currency": o.currency,
                     "basis": o.basis, "location": o.location, "note": o.note,
                     "price": num(o.price)})
    writes = list(session.scalars(select(AuditLog).where(AuditLog.action.like("price.%"))
                                  .order_by(AuditLog.at.desc()).limit(10)))
    entries = [{"username": a.username, "action": a.action, "at": _iso(a.at), "detail": a.detail}
               for a in writes]
    method = ("میانگین سادهٔ قیمت‌های ثبت‌شده به‌دست ویراستاران؛ قیمت با مالیات بر ارزش افزوده "
              "به بدون مالیات تبدیل و قیمت دلاری با نرخ دلار آزاد همان روز به ریال برده شده است. "
              "نام ثبت‌کنندهٔ هر ردیف جدا نگه داشته نمی‌شود؛ ثبت‌های قیمت در «entries» آمده است.")
    ev = {"type": "manual", "rows": rows, "entries": entries}
    return method, ev, [], writes[0].at if writes else None


def _jd(g: date) -> str:
    return jdate_str(g)


def _price_series(session: Session, product: str, ym: str | None, day: str | None):
    """Evidence of a global price taken from a chain series; None when none covers it."""
    from orechain.globaldata.chain import evidence_rows, monthly_kind
    from orechain.globaldata.read import unit_of

    y, m = parse_ym(ym or day[:7])
    hit = evidence_rows(session, product, y, m, _gday(day) if day else None)
    if hit is None:
        return None
    s, inst, rows = hit
    monthly = monthly_kind(inst)
    skipped = [r for r in rows if not r["used"]]
    method = (f"قیمت جهانی از سری «{s.name_fa}»، ابزار اصلی {inst.symbol} ({inst.provider}، "
              f"باتهٔ {inst.bate}، {unit_of(inst)}): "
              + ("مقدار همان روز" if day else "میانگین سادهٔ مقدارهای منتشرشدهٔ ماه")
              + "، به ریال برده‌شده با "
              + ("میانگین ماهانهٔ دلار آزاد" if monthly else "دلار آزاد همان روز")
              + " (عدد ریالی مشتق است؛ عدد منتشرشده دلاری است)."
              + (f" {len(skipped)} مقدارِ پیش از تغییر مشخصات در این ماه کنار گذاشته شد "
                 f"(سری پیوند زده نمی‌شود)." if skipped else ""))
    ev = {"type": "global_series", "series": s.code, "instrument": inst.id,
          "symbol": inst.symbol, "provider": inst.provider, "bate": inst.bate,
          "unit": unit_of(inst), "attribution": inst.attribution, "derived": True,
          "count": len(rows), "rows": rows[:SHOWN_MAX * 2]}
    comps = [{"label_fa": f"{inst.symbol} ({inst.bate})، {r['date']}", "value": r["value"],
              "unit": unit_of(inst), "role": "observation",
              "ref": {"kind": "global", "series": s.code, "instrument": inst.id,
                      "day": r["date"]}} for r in rows[:SHOWN_MAX]]
    ids = {r["import_id"] for r in rows}
    updated = session.scalar(select(func.max(MktImport.imported_at))
                             .where(MktImport.id.in_(ids))) if ids else None
    return method, ev, comps, updated


def global_note(session: Session, products) -> str:
    """The derived-value note for global prices that come from a series."""
    from orechain.globaldata.chain import chain_rows
    _, covered = chain_rows(session)
    hit = [p for p in products if p in covered]
    if not hit:
        return ""
    return (" قیمت جهانی " + "، ".join(_name(session, p) for p in hit) + " از سری‌های جهانی "
            "(ابزار اصلی هر سری) است و با دلار آزاد به ریال برده شده است (مقدار مشتق).")


def provenance_price(session: Session, product: str, source: str, ym: str | None,
                     day: str | None, settlement: str = "headline") -> dict:
    if source != "ime":
        settlement = "headline"
    value = price_value(session, product, source, ym, day, settlement)
    name = _name(session, product)
    when = _when(ym, day)
    if value is None:
        what = f" ({stl.name_fa(settlement)})" if settlement != "headline" else ""
        raise NotFound(f"برای {name}{what} از {m_prices.SOURCE_NAMES[source]} در {when} قیمتی "
                       f"ثبت نشده است.")
    comps = None
    extra: dict = {}
    series = _price_series(session, product, ym, day) if source == "global" else None
    if source == "ime":
        method, ev, lk, updated = _price_ime(session, product, ym, day, settlement)
        extra["other_group"] = ev.pop("other_group")
    elif source == "codal":
        method, ev, lk, updated = _price_codal(session, product, ym)
    elif series is not None:
        method, ev, comps, updated = series
        lk = []
    else:
        method, ev, lk, updated = _price_manual(session, product, source, ym, day)
    return _doc("price", f"قیمت {name}، {m_prices.SOURCE_NAMES[source]}، {when}", value,
                "rial_per_ton", method, _source(source), period(ym, day), updated, ev,
                comps, links_=lk, ref=price_ref(product, source, ym, day, settlement), **extra)


# --- fx --------------------------------------------------------------------------------

def fx_value(session: Session, kind: str, ym: str | None, day: str | None) -> float | None:
    if day:
        df = fx_frame(session, kind)
        hit = df[df["jdate"] == day] if not df.empty else df
        return num(float(hit["close"].iloc[0]), 0) if not hit.empty else None
    return num(fx_monthly(session, kind).get(ym), 0)


def provenance_fx(session: Session, kind: str, ym: str | None, day: str | None) -> dict:
    value = fx_value(session, kind, ym, day)
    when = _when(ym, day)
    if value is None:
        raise NotFound(f"برای {FX_NAMES[kind]} در {when} نرخی ثبت نشده است.")
    df = fx_frame(session, kind)
    sub = df[df["jdate"] == day] if day else df[df["ym"] == ym]
    rows = [{"date": d, "value": num(float(c), 0)} for d, c in zip(sub["jdate"], sub["close"])]
    src = dict(((j, (i, r)) for j, i, r in session.execute(
        select(FxRate.jdate, FxRate.import_id, FxRate.row_ref).where(
            FxRate.kind == kind, FxRate.import_id.is_not(None),
            FxRate.jdate.in_([r["date"] for r in rows]))))) if rows else {}
    pairs = [src.get(r["date"], (None, None)) for r in rows]
    ev = _with_files(session, {"type": "fx_days", "rows": rows}, pairs, [i for i, _ in pairs])
    method = ("نرخ پایانی همان روز در TGJU" if day else
              f"میانگین سادهٔ نرخ پایانی {len(rows)} روز معاملاتی ماه در TGJU")
    url = f"https://www.tgju.org/profile/{FX_SLUGS[kind]}"
    return _doc("fx", f"{FX_NAMES[kind]}، {when}", value, "rial", method, _source("fx"),
                period(ym, day), source_updated(session, "fx"), ev,
                links_=[{"label_fa": f"{FX_NAMES[kind]} در TGJU", "url": url}],
                ref={"kind": "fx", "fx": kind, **({"day": day} if day else {"ym": ym})})


# --- codal -----------------------------------------------------------------------------

def codal_value(session: Session, ticker: str, ym: str, product: str | None,
                market: str = "domestic") -> tuple[float | None, list, Company | None]:
    c = session.scalar(select(Company).where(Company.ticker == ticker))
    if c is None:
        return None, [], None
    y, m = parse_ym(ym)
    q = select(CompanyMonth).where(CompanyMonth.company_id == c.id, CompanyMonth.jyear == y,
                                   CompanyMonth.jmonth == m)
    if product:
        q = q.where(CompanyMonth.product_id == _pid(session, product))
    rows = list(session.scalars(q.order_by(CompanyMonth.raw_name, CompanyMonth.market)))
    if product:
        markets = ("domestic", "export") if market == "blend" else (market,)
        use = [r for r in rows if r.market in markets and (r.sales_qty or 0) > 0
               and (r.sales_amount or 0) > 0]
        amt = sum(r.sales_amount for r in use)
        qty = sum(r.sales_qty for r in use)
        value = num(amt * 1e6 / qty, 0) if use and qty > 0 and amt > 0 else None
    else:
        amts = [r.sales_amount for r in rows if r.sales_amount is not None]
        value = num(sum(amts)) if amts else None
    return value, rows, c


def codal_ref(ticker: str, ym: str, product: str | None = None, market: str | None = None) -> dict:
    ref = {"kind": "codal", "ticker": ticker, "ym": ym}
    if product:
        ref["product"] = product
    if market and market != "domestic":
        ref["market"] = market
    return ref


def provenance_codal(session: Session, ticker: str, ym: str, product: str | None,
                     market: str = "domestic") -> dict:
    value, rows, c = codal_value(session, ticker, ym, product, market)
    if c is None:
        raise NotFound(f"شرکتی با نماد «{ticker}» ثبت نشده است.")
    what = f"{_name(session, product)}، {MARKET_FA[market]}" if product else "جمع فروش"
    if value is None:
        raise NotFound(f"برای {c.name_fa} ({ticker}) در {month_fa(ym)} ({what}) داده‌ای در "
                       f"گزارش‌های کدال نیست.")
    ev, lk, updated = _letters_evidence(session, [(r, c.ticker) for r in rows])
    if product:
        method = (f"نرخ {MARKET_FA[market]} {_name(session, product)}: Σ مبلغ فروش (میلیون ریال) × "
                  f"10⁶ ÷ Σ مقدار فروش (تن) ردیف‌های این ماه در گزارش ماهانهٔ کدال.")
        unit = "rial_per_ton"
    else:
        method = "جمع مبلغ فروش همهٔ ردیف‌های محصولات شرکت در گزارش ماهانهٔ کدال (میلیون ریال)."
        unit = "million_rial"
    return _doc("codal", f"{c.name_fa} ({c.ticker})، {what}، {month_fa(ym)}", value, unit,
                method, _source("codal"), period(ym, None), updated, ev, links_=lk,
                ref=codal_ref(c.ticker, ym, product, market))


# --- ratio -----------------------------------------------------------------------------

def _ref_component(session: Session, ref: str, ym: str) -> dict:
    v = m_prices.ref_billet(session, ref).get(ym)
    if ref == "ime_billet":
        pref = price_ref("billet", "ime", ym)
    else:
        pref = codal_ref(m_prices.KHUZESTAN, ym, "billet", REF_PROV[ref])
    return {"label_fa": m_prices.REF_NAMES[ref], "value": num(v, 0), "unit": "rial_per_ton",
            "ref": pref}


def provenance_ratio(session: Session, product: str, source: str, ym: str,
                     ref: str | None = None, b: str | None = None,
                     source_b: str | None = None) -> dict:
    pa = m_prices.monthly_prices(session, source).get(product, {}).get(ym)
    name = _name(session, product)
    sname = m_prices.SOURCE_NAMES[source]
    comp_a = {"label_fa": f"قیمت {name} ({sname})", "value": m_prices._round_price(pa, "rial"),
              "unit": "rial_per_ton", "ref": price_ref(product, source, ym)}
    if ref:
        den = m_prices.ref_billet(session, ref).get(ym)
        comp_b = _ref_component(session, ref, ym)
        title = f"نسبت قیمت {name} ({sname}) به {m_prices.REF_NAMES[ref]}، {month_fa(ym)}"
        other = m_prices.REF_NAMES[ref]
        sources = [source, "ime" if ref == "ime_billet" else "codal"]
    else:
        source_b = source_b or source
        den = m_prices.monthly_prices(session, source_b).get(b, {}).get(ym)
        bname = _name(session, b)
        comp_b = {"label_fa": f"قیمت {bname} ({m_prices.SOURCE_NAMES[source_b]})",
                  "value": m_prices._round_price(den, "rial"), "unit": "rial_per_ton",
                  "ref": price_ref(b, source_b, ym)}
        title = f"نسبت قیمت {name} به {bname}، {month_fa(ym)}"
        other = f"قیمت {bname}"
        sources = [source, source_b]
    value = num(div(pa, den), 6)
    if value is None:
        missing = name if pa is None else other
        raise NotFound(f"نسبت برای {month_fa(ym)} حساب نمی‌شود: {missing} در این ماه قیمت ندارد.")
    method = (f"نسبت = قیمت {name} ÷ {other}، هر دو ریال بر تن در همان ماه "
              f"(کسر ساده؛ 0.22 یعنی 22٪).")
    method += global_note(session, [p for p, src in ((product, source), (b, source_b))
                                    if p and src == "global"])
    extra = {"ref": {"kind": "ratio", "product": product, "source": source, "ym": ym,
                     **({"ref": ref} if ref else {"b": b})}}
    if not ref and source_b and source_b != source:
        extra["ref"]["source_b"] = source_b
    return _doc("ratio", title, value, "ratio", method, _source(source), period(ym, None),
                _latest(*(source_updated(session, s) for s in dict.fromkeys(sources))),
                {"type": "computed", "rows": []}, [comp_a, comp_b], **extra)


# --- margin ----------------------------------------------------------------------------

def _link(session: Session, code: str) -> dict | None:
    return next((lk for lk in links(session) if lk["code"] == code), None)


def provenance_margin(session: Session, link: str, method: str, source: str, ym: str,
                      metric: str = "margin") -> dict:
    lk = _link(session, link)
    if lk is None:
        raise NotFound(f"حلقه‌ای با کد «{link}» ثبت نشده است.")
    t = m_margins.link_table(session, method, source, None, None)
    r = t["rows"][link]
    i = t["x"].index(ym) if ym in t["x"] else None
    # energy depends only on norms/tariffs (or company costs), so it is shown without a spread
    if i is None or (r["spread"][i] is None and metric != "energy"):
        miss = m_margins.missing_prices(session, source, lk, ym)
        names = "، ".join(_name(session, c) for c in miss) or "قیمت‌ها"
        raise NotFound(f"{METRIC_FA[metric]} {lk['name_fa']} در {month_fa(ym)} حساب نمی‌شود: "
                       f"اختلاف قیمت این ماه معلوم نیست (بی‌قیمت: {names}).")
    spread, energy, margin, pct = r["spread"][i], r["energy"][i], r["margin"][i], r["margin_pct"][i]
    vals = {"spread": num(spread, 0), "energy": num(energy, 0), "margin": num(margin, 0),
            "margin_pct": pct}
    value = vals[metric]
    if value is None:
        why = "هزینهٔ انرژی این ماه معلوم نیست (تعرفه یا دادهٔ انرژی ثبت نشده است)"
        raise NotFound(f"{METRIC_FA[metric]} {lk['name_fa']} در {month_fa(ym)} حساب نمی‌شود: {why}.")
    lp = m_margins.link_prices(session, source)
    comps = []
    po = lp.get(lk["output"], {}).get(ym)
    comps.append({"label_fa": f"قیمت {_name(session, lk['output'])} (محصول)",
                  "value": num(po[0], 0) if po else None, "unit": "rial_per_ton",
                  "ref": price_ref(lk["output"], po[1], ym) if po else None,
                  "role": "output"})
    used = {po[1]} if po else set()
    for inp in lk["inputs"]:
        hit = lp.get(inp["product"], {}).get(ym)
        if hit:
            used.add(hit[1])
        comps.append({"label_fa": f"{num(inp['tons_per_ton'], 3)} تن {_name(session, inp['product'])} "
                                  f"برای هر تن",
                      "value": num(hit[0], 0) if hit else None, "unit": "rial_per_ton",
                      "ref": price_ref(inp["product"], hit[1], ym) if hit else None,
                      "role": "input", "tons_per_ton": inp["tons_per_ton"]})
    energy_c = {"label_fa": f"هزینهٔ انرژی ({METHOD_FA[method]})", "value": num(energy, 0),
                "unit": "rial_per_ton", "ref": None, "role": "energy"}
    if method == "norm":
        tt = tariffs(session)
        energy_c["detail"] = {"gas_m3": lk["gas_m3"], "gas_rial_per_m3": tariff_at(tt.get("gas", []), ym),
                              "elec_kwh": lk["elec_kwh"],
                              "elec_rial_per_kwh": tariff_at(tt.get("elec", []), ym)}
        energy_fa = "انرژی = گاز (m³ بر تن) × تعرفهٔ گاز + برق (kWh بر تن) × تعرفهٔ برق همان ماه"
    else:
        energy_fa = ("انرژی = هزینهٔ واقعی گاز و برق شرکت‌های پایش‌شده در کدال (تک‌مرحله‌ای: "
                     "هزینه ÷ تولید؛ دیگر حلقه‌ها: نرخ واقعی واحد × نُرم مصرف)")
    comps.append(energy_c)
    fb = r["fallback"][i]
    fb_fa = ""
    if fb:
        fb_fa = " قیمت " + "، ".join(f"{_name(session, f['product'])} از "
                                    f"{m_prices.SOURCE_NAMES[f['source']]}" for f in fb) + \
                " گرفته شد چون منبع انتخابی در 12 ماه اخیر برایش قیمتی نداشت."
    method_fa = (f"اختلاف قیمت = قیمت محصول − Σ (تن نهاده برای هر تن × قیمت نهاده)؛ {energy_fa}؛ "
                 f"حاشیه = اختلاف قیمت − انرژی؛ درصد حاشیه = حاشیه ÷ قیمت محصول × 100." + fb_fa)
    from_global = [c for c, hit in [(lk["output"], po)] + [
        (i["product"], lp.get(i["product"], {}).get(ym)) for i in lk["inputs"]]
        if hit and hit[1] == "global"]
    method_fa += global_note(session, from_global)
    unit = "pct" if metric == "margin_pct" else "rial_per_ton"
    title = f"{METRIC_FA[metric]} {lk['name_fa']}، {METHOD_FA[method]}، {month_fa(ym)}"
    return _doc("margin", title, value, unit, method_fa, _source(source), period(ym, None),
                _latest(*(source_updated(session, s) for s in sorted(used))),
                {"type": "computed", "rows": []}, comps,
                ref={"kind": "margin", "link": link, "method": method, "source": source,
                     "ym": ym, **({"metric": metric} if metric != "margin" else {})},
                spread=vals["spread"], energy=vals["energy"], margin=vals["margin"],
                margin_pct=vals["margin_pct"], fallback=fb)


__all__ = ["KINDS", "FX_KINDS", "MARKETS", "METRICS", "NotFound", "provenance_price",
           "provenance_fx", "provenance_codal", "provenance_ratio", "provenance_margin",
           "global_note",
           "price_value", "fx_value", "codal_value", "price_ref", "codal_ref", "month_fa",
           "period", "source_updated"]
