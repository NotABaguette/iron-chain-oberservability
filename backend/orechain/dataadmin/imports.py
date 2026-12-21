"""Own-file imports: ``POST /api/admin/data/import?source=ime|fx|codal&dry_run=true``.

Common rules: ``.csv`` or ``.xlsx`` (told apart by content, at most 20 MB); the header row is
found by its column names (an unknown layout is a 422 listing the columns found); a dry run
(the default) changes nothing; an apply keeps the file in the raw store (source
``import_<source>``) with its SHA-256 in ``data_import`` and every stored row keeps
``import_id`` and ``row_ref``; the same file again is a 409 (also on a dry run).

``ime`` — the trade report exported from ime.co.ir (``tableExport.csv``, or the same table
as ``.xlsx``): one row per trade, Persian headers (``IME_HEADERS``; whitespace inside a header
does not matter). Each row becomes the dict the IME API would return (``xTalarReportPK`` 0,
numbers without separators) and goes through the collector's own path:
``collectors.ime.convert_row``, its synthetic report keys, the mapping rules and
``upsert_trades``. The file has no category; it is taken from the symbol's commodity code
(``imecodes``). Rows whose code is unknown are outside the chain (aluminium, copper,
cement, …) and skipped. Per (day, category group 1-1 / 1-49 / 1-97):

- nothing stored for it → the rows are inserted;
- the IME API already covered it (stored API rows, or an ``ok`` collector window that ran
  after that day and after the last ``ime`` reset) or an earlier file did → nothing is inserted; the file is
  compared with the stored rows on (date, symbol, contract type, tons, price, offered):
  equal / different / only in the file / only in the database, every difference listed;
  on apply the result goes to the audit log (``ime.file_check``). To load another file for
  such a day, reset ``ime`` first.

When the collector later fetches a day and group that holds file rows, its rows replace
them (``collectors.ime.replace_file_rows``; audit ``ime.replace_file_rows``).

``fx`` — columns ``date`` (Jalali), ``free``, ``nima`` (rial per USD; Persian headers
تاریخ / آزاد / نیما also work). Upsert on (day, kind): the value becomes ``close``.

``codal`` — company months: ``company`` (ticker), ``month`` (``yyyy/mm``), ``product``
(product code, its Persian name, or the row name as in the Codal report, mapped by the
``codal`` rules), ``market`` (domestic/export), ``tonnage`` (sales, tons),
``amount_rial`` (sales, rial), optional ``prod_tonnage`` (production, tons) and ``note``.
Stored in ``company_month`` as entered by the user (``raw_name`` = the product as written);
an imported row replaces the collected rows of the same company, product, market and month,
and a later Codal parse keeps imported rows (``parsers.codal.resolve``).
"""
from __future__ import annotations

import hashlib
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session

from orechain.core import clock
from orechain.core.db import get_sessionmaker
from orechain.core.jalali import format_jdate, format_ym, jdate_str, parse_jdate, parse_ym
from orechain.core.textnorm import normalize_fa, to_latin_digits, to_number
from orechain.dataadmin import IMPORT_SOURCES, NAMES_FA, DataAdminError
from orechain.globaldata import GlobalImportError, iso_utc
from orechain.globaldata.reader import Sheet, read_book
from orechain.models import (AuditLog, CollectorRun, Company, CompanyMonth, DataImport, FxRate,
                             ImeTrade, Product)

PREVIEW = 20
MAX_ERRORS = 200
RAW = {"ime": "import_ime", "fx": "import_fx", "codal": "import_codal"}
LAYOUTS = {"ime": "ime_trade_report", "fx": "fx_rates", "codal": "codal_months"}
HEADER_SCAN = 30


def _hkey(value: Any) -> str:
    """Header key: Persian-normalised (BOM, ZWNJ, ی/ک), no whitespace, lower case."""
    return re.sub(r"\s+", "", normalize_fa(str(value))).lower() if value is not None else ""


def _hshow(value: Any) -> str:
    return re.sub(r"\s+", " ", normalize_fa(str(value))).strip() if value is not None else ""


@dataclass
class Parsed:
    layout: str
    fmt: str
    sheet: Sheet
    header_row: int                      # 0-based
    columns: dict[str, str]              # field -> header as written
    cols: dict[str, int]                 # field -> 0-based column
    rows: list[tuple[int, str, dict]] = field(default_factory=list)  # (row no, ref, cells)


def _book(content: bytes, file_name: str) -> list[Sheet]:
    try:
        return read_book(content, file_name)
    except GlobalImportError as exc:
        raise DataAdminError(exc.message_fa, exc.status) from None


def _found_columns(sheets: list[Sheet]) -> list[str]:
    best: list[str] = []
    for sh in sheets:
        for row in sh.rows[:HEADER_SCAN]:
            texts = [_hshow(v) for v in row if isinstance(v, str) and v.strip()]
            if len(texts) > len(best):
                best = texts
    return best


def _layout_error(source: str, sheets: list[Sheet], need: str) -> DataAdminError:
    found = _found_columns(sheets)
    shown = "، ".join(f"«{c}»" for c in found[:40]) or "هیچ ستونی"
    return DataAdminError(f"ساختار فایل برای {NAMES_FA[source]} شناخته نشد. ستون‌های یافت‌شده: "
                          f"{shown}. {need}")


def _parse(source: str, sheets: list[Sheet], aliases: dict[str, str],
           required: tuple[str, ...], need: str, any_of: tuple[str, ...] = ()) -> Parsed:
    """Find the header row (first sheet that has every required column) and read the rows."""
    keys = {_hkey(a): f for a, f in aliases.items()}
    for sh in sheets:
        for i, row in enumerate(sh.rows[:HEADER_SCAN]):
            cols: dict[str, int] = {}
            shown: dict[str, str] = {}
            for j, v in enumerate(row):
                f = keys.get(_hkey(v)) if isinstance(v, str) else None
                if f and f not in cols:
                    cols[f], shown[f] = j, _hshow(v)
            if all(r in cols for r in required) and (not any_of or any(a in cols for a in any_of)):
                p = Parsed(LAYOUTS[source], "csv" if sh.csv else "xlsx", sh, i, shown, cols)
                for k, r in enumerate(sh.rows[i + 1:], start=i + 1):
                    if not any(v not in (None, "") for v in r):
                        continue
                    cells = {f: (r[c] if c < len(r) else None) for f, c in cols.items()}
                    ref = str(k + 1) if sh.csv else f"{sh.name[:40]}!{k + 1}"
                    p.rows.append((k + 1, ref, cells))
                return p
    raise _layout_error(source, sheets, need)


def _num(value: Any, name: str, allow_negative: bool = False) -> float | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        n = to_number(value)
    except ValueError:
        raise ValueError(f"{name} عدد نیست: «{value}»") from None
    if n is not None and n < 0 and not allow_negative:
        raise ValueError(f"{name} نباید منفی باشد: «{value}»")
    return n


def _jday(value: Any, name: str = "تاریخ") -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return parse_jdate(str(value)).to_gregorian()
    except (ValueError, TypeError):
        raise ValueError(f"{name} نامعتبر است: «{value}» (قالب درست: 1405/09/30)") from None


class _Result:
    def __init__(self, source: str, dry_run: bool, file_name: str, sha: str, parsed: Parsed):
        self.source, self.dry_run = source, dry_run
        self.out: dict[str, Any] = {
            "dry_run": dry_run, "source": source, "import_id": None,
            "file": {"name": file_name, "sha256": sha, "rows": len(parsed.rows)},
            "inserted": 0, "updated": 0, "unchanged": 0, "skipped": 0, "errors": [],
            "errors_total": 0, "preview": [], "warnings": [],
            "detected": {"layout": parsed.layout, "format": parsed.fmt,
                         "sheet": None if parsed.sheet.csv else parsed.sheet.name,
                         "header_row": parsed.header_row + 1, "columns": parsed.columns}}

    def error(self, row: int, message: str) -> None:
        self.out["errors_total"] += 1
        self.out["skipped"] += 1
        if len(self.out["errors"]) < MAX_ERRORS:
            self.out["errors"].append({"row": row, "message_fa": message})

    def preview(self, item: dict) -> None:
        if len(self.out["preview"]) < PREVIEW:
            self.out["preview"].append(item)


# --- IME trade report ----------------------------------------------------------------------

IME_HEADERS = {
    "نام کالا": "GoodsName", "نماد": "Symbol", "تالار": "Talar", "تولید کننده": "ProducerName",
    "نوع قرارداد": "ContractType", "قیمت پایانی میانگین موزون": "Price",
    "ارزش معامله (هزارریال)": "TotalPrice", "قیمت پایانی": "Price1", "پایین ترین": "MinPrice",
    "بالاترین": "MaxPrice", "قیمت پایه عرضه": "ArzeBasePrice", "حجم عرضه": "arze",
    "تقاضا": "taghaza", "حجم قرارداد": "Quantity", "واحد": "Unit", "تاریخ معامله": "date",
    "تاریخ تحویل": "DeliveryDate", "مکان تحویل": "Warehouse", "عرضه کننده": "ArzehKonandeh",
    "تاریخ قیمت تسویه": "SettlementDate", "کارگزار": "cBrokerSpcName",
    "نحوه عرضه": "ModeDescription", "روش خرید": "MethodDescription",
    "نوع بسته بندی": "PacketName", "نوع تسویه": "Tasvieh", "نوع ارز": "Currency",
    "کد عرضه": "arzehPk",
}
IME_REQUIRED = ("GoodsName", "Symbol", "ContractType", "Price", "Quantity", "Unit", "date")
IME_NUMERIC = ("Price", "TotalPrice", "Price1", "MinPrice", "MaxPrice", "ArzeBasePrice", "arze",
               "taghaza", "Quantity")
IME_DATES = ("date", "DeliveryDate", "SettlementDate")
IME_NEED = ("فایل باید گزارش معاملات بورس کالا (ime.co.ir) باشد، با ستون‌های «نام کالا»، «نماد»، "
            "«نوع قرارداد»، «قیمت پایانی میانگین موزون»، «حجم قرارداد»، «واحد» و «تاریخ معامله».")
CMP_FIELDS = ("symbol", "contract_type", "qty", "price_avg", "offered")
OUTSIDE = "خارج از زنجیره"


def ime_raw(cells: dict[str, Any]) -> dict:
    """One file row → the dict the IME API returns for that trade (``xTalarReportPK`` 0)."""
    raw: dict[str, Any] = {}
    for f, v in cells.items():
        if isinstance(v, str):
            v = " ".join(v.split()) or None
        if f in IME_NUMERIC:
            raw[f] = _num(v, f, allow_negative=True)
        elif f == "arzehPk":
            digits = re.sub(r"[^0-9]", "", to_latin_digits(str(v))) if v is not None else ""
            raw[f] = digits or None
        elif f in IME_DATES:
            if isinstance(v, (datetime, date)):
                raw[f] = format_jdate(v.date() if isinstance(v, datetime) else v)
            else:
                raw[f] = to_latin_digits(v) if v is not None else None
        else:
            raw[f] = v if v is None else str(v)
    raw["xTalarReportPK"] = 0
    return raw


def group_of(category: str | None) -> str | None:
    if not category:
        return None
    parts = str(category).split("-")
    return "-".join(parts[:2]) if len(parts) >= 2 else None


def _in_group(group: str):
    return or_(ImeTrade.category == group, ImeTrade.category.like(group + "-%"))


def _last_ime_reset(session: Session) -> datetime | None:
    return session.scalar(select(func.max(AuditLog.at)).where(
        AuditLog.action == "data.reset",
        or_(AuditLog.detail.like("source=ime %"), AuditLog.detail.like("source=all %"))))


def _covered(session: Session, group: str, g: date, since: datetime | None) -> bool:
    """A successful IME collector window of this group includes the day and ran after it
    (and after ``since``, the last ``ime`` reset): the API answered for that day."""
    jd = jdate_str(g)
    q = select(CollectorRun.window, CollectorRun.started_at).where(
        CollectorRun.collector == "ime", CollectorRun.status == "ok",
        CollectorRun.window.like(group + ":%"))
    if since is not None:
        q = q.where(CollectorRun.started_at > since)
    for w, started in session.execute(q):
        _, _, span = (w or "").partition(":")
        lo, _, hi = span.partition("-")
        if lo and hi and lo <= jd <= hi and started is not None \
                and clock.tehran_date(started.replace(tzinfo=started.tzinfo or UTC)) > g:
            return True
    return False


def _cmp_row(v: dict, row: int | None = None) -> dict:
    d = {k: v.get(k) for k in ("symbol", "goods_name", "producer", "contract_type", "qty",
                               "price_avg", "offered", "settlement")}
    if row is not None:
        d["row"] = row
    return d


def _db_row(t: ImeTrade) -> dict:
    return {"symbol": t.symbol, "goods_name": t.goods_name, "producer": t.producer,
            "contract_type": t.contract_type, "qty": t.qty, "price_avg": t.price_avg,
            "offered": t.offered, "settlement": t.settlement, "report_pk": t.report_pk,
            "origin": "file" if t.import_id is not None else "api"}


def compare_day(file_rows: list[tuple[int, dict]], stored: list[ImeTrade]) -> dict:
    """Multiset compare on (symbol, contract type, tons, price, offered); leftovers paired by
    (symbol, contract type) are ``different``, the rest only in the file / database."""
    def key(v) -> tuple:
        return tuple(v.get(k) if isinstance(v, dict) else getattr(v, k) for k in CMP_FIELDS)
    pool: dict[tuple, list[ImeTrade]] = defaultdict(list)
    for t in stored:
        pool[key(t)].append(t)
    equal, rest_f = 0, []
    for row, v in file_rows:
        hit = pool.get(key(v))
        if hit:
            hit.pop()
            equal += 1
        else:
            rest_f.append((row, v))
    rest_d = [t for ts in pool.values() for t in ts]
    by_pair: dict[tuple, list[ImeTrade]] = defaultdict(list)
    for t in rest_d:
        by_pair[(t.symbol, t.contract_type)].append(t)
    different, only_f = [], []
    for row, v in rest_f:
        cand = by_pair.get((v.get("symbol"), v.get("contract_type")))
        if cand:
            t = cand.pop(0)
            different.append({"file": _cmp_row(v, row), "db": _db_row(t),
                              "fields": [k for k in CMP_FIELDS if v.get(k) != getattr(t, k)]})
        else:
            only_f.append(_cmp_row(v, row))
    only_d = [_db_row(t) for ts in by_pair.values() for t in ts]
    return {"equal": equal, "different": different, "only_in_file": only_f, "only_in_db": only_d}


def _import_ime(s: Session, parsed: Parsed, res: _Result, file_name: str, sha: str,
                user: str, save) -> None:
    from orechain.collectors import ime
    from orechain.dataadmin import imecodes
    from orechain.mapping.apply import map_ime_row
    from orechain.mapping.rules import load_rules
    out = res.out
    codes = imecodes.lookup(s)
    rules = load_rules(s, "ime")
    id2code = dict(s.execute(select(Product.id, Product.code)).all())
    outside: Counter = Counter()
    chain: list[tuple[int, str, dict, dict]] = []     # (row, ref, raw, vals)
    for row, ref, cells in parsed.rows:
        try:
            raw = ime_raw(cells)
        except ValueError as exc:
            res.error(row, str(exc))
            continue
        cat = codes.get(imecodes.code_of(raw.get("Symbol")) or "")
        if cat is None:
            outside[raw.get("GoodsName") or raw.get("Symbol") or "?"] += 1
            out["skipped"] += 1
            continue
        raw["Category"] = cat
        vals = ime.convert_row(raw)
        if vals is None:
            res.error(row, f"تاریخ معامله نامعتبر است: «{raw.get('date')}»")
            continue
        if not vals["goods_name"]:
            res.error(row, "نام کالا خالی است")
            continue
        chain.append((row, ref, raw, vals))
    out["outside_chain"] = [{"goods_name": g, "rows": n, "reason": OUTSIDE}
                            for g, n in outside.most_common()]
    if outside:
        out["warnings"].append(f"{sum(outside.values())} سطر {OUTSIDE} است (کالایی که در "
                               f"زنجیرهٔ آهن و فولاد پایش نمی‌شود، مثل آلومینیوم، مس یا سیمان) و "
                               f"وارد نشد.")
    since = _last_ime_reset(s)
    days: dict[tuple[date, str], list] = defaultdict(list)
    for item in chain:
        days[(item[3]["gdate"], group_of(item[3]["category"]))].append(item)
    to_insert: list[tuple[int, str, dict, dict]] = []
    status_of: dict[int, str] = {}
    out["days"], out["compare"] = [], []
    checks: list[str] = []
    for (g, grp), items in sorted(days.items()):
        jd = jdate_str(g)
        stored = list(s.scalars(select(ImeTrade).where(ImeTrade.gdate == g, _in_group(grp))))
        from_file = any(t.import_id is not None for t in stored)
        from_api = any(t.import_id is None for t in stored) or _covered(s, grp, g, since)
        if not (from_file or from_api):
            to_insert.extend(items)
            for it in items:
                status_of[it[0]] = "new"
            out["days"].append({"date": jd, "group": grp, "action": "insert", "rows": len(items)})
            continue
        origin = "file" if from_file and not any(t.import_id is None for t in stored) else "api"
        cmp = compare_day([(it[0], it[3]) for it in items], stored)
        eq_rows = {it[0] for it in items}
        for d in cmp["different"]:
            status_of[d["file"]["row"]] = "different"
            eq_rows.discard(d["file"]["row"])
        for d in cmp["only_in_file"]:
            status_of[d["row"]] = "only_in_file"
            eq_rows.discard(d["row"])
        for r in eq_rows:
            status_of[r] = "equal"
        out["unchanged"] += cmp["equal"]
        out["skipped"] += len(items) - cmp["equal"]
        msg = ("این روز پیش‌تر از سامانهٔ بورس کالا جمع‌آوری شده است" if origin == "api" else
               "این روز پیش‌تر از فایل دیگری وارد شده است")
        msg += ("؛ فایل فقط با داده‌های ذخیره‌شده مقایسه شد و چیزی وارد یا جایگزین نشد. برای "
                "وارد کردن فایل دیگری برای این روز، اول در «منابع داده» بورس کالا را با "
                "«پشتیبان و پاک کردن» خالی کنید.")
        out["days"].append({"date": jd, "group": grp, "action": "compare", "origin": origin,
                            "rows": len(items), "message_fa": msg})
        out["compare"].append({"date": jd, "group": grp, "origin": origin,
                               "file_rows": len(items), "db_rows": len(stored), **cmp})
        checks.append(f"{jd} {grp} ({origin}): equal {cmp['equal']}, different "
                      f"{len(cmp['different'])}, only in file {len(cmp['only_in_file'])}, only "
                      f"in db {len(cmp['only_in_db'])}")
    if out["compare"]:
        out["warnings"].append("برای روزهایی که داده دارند چیزی وارد نشد؛ نتیجهٔ مقایسه در "
                               "بخش «مقایسه» آمده است. برای جایگزینی، اول در «منابع داده» بورس "
                               "کالا را با «پشتیبان و پاک کردن» خالی کنید.")
    unmapped = 0
    by_product: dict[str, dict] = {}
    for row, ref, raw, vals in chain:
        pid, bench = map_ime_row(rules, vals["goods_name"], vals["category"], vals["currency"],
                                 vals["producer"], vals["contract_type"], vals["talar"])
        unmapped += pid is None
        bp = by_product.setdefault(id2code.get(pid) or "-", {"rows": 0, "benchmark_trades": 0,
                                                              "benchmark_tons": 0.0})
        bp["rows"] += 1
        if bench and (vals["qty"] or 0) > 0 and vals["price_avg"]:
            bp["benchmark_trades"] += 1
            bp["benchmark_tons"] += vals["qty"]
        res.preview({"row": row, "date": vals["jdate"], "symbol": vals["symbol"],
                     "goods_name": vals["goods_name"], "producer": vals["producer"],
                     "contract_type": vals["contract_type"], "settlement": vals["settlement"],
                     "qty": vals["qty"], "price_avg": vals["price_avg"],
                     "category": vals["category"],
                     "product": id2code.get(pid), "is_benchmark": bool(bench),
                     "status": status_of.get(row)})
    if unmapped:
        out["warnings"].append(f"{unmapped} سطر زنجیره به محصولی نگاشت نشد (قاعدهٔ نگاشت ندارد).")
    out["chain_rows"] = len(chain)
    out["products"] = dict(sorted(by_product.items()))
    if res.dry_run:
        out["inserted"] = len(to_insert)
        return
    if not chain:
        raise DataAdminError("هیچ سطری از زنجیرهٔ آهن و فولاد در این فایل نیست؛ چیزی ذخیره نشد.")
    doc, imp = save()
    raws = [it[2] for it in to_insert]
    if raws:
        stats = ime.upsert_trades(s, raws, rules, doc.id)
        out["inserted"], out["updated"] = stats["inserted"], stats["updated"]
        out["unchanged"] += stats["unchanged"]
        for key, (row, ref, _, _) in zip(ime.assign_report_keys(raws), to_insert):
            s.execute(update(ImeTrade).where(ImeTrade.report_pk == key)
                      .values(import_id=imp.id, row_ref=ref))
    for line in checks:
        s.add(AuditLog(username=user, action="ime.file_check",
                       detail=f"{file_name} sha256={sha[:16]}: {line}"[:4000],
                       at=datetime.now(UTC)))


# --- FX ------------------------------------------------------------------------------------

FX_HEADERS = {"date": "date", "تاریخ": "date", "روز": "date", "free": "free", "آزاد": "free",
              "دلار آزاد": "free", "بازار آزاد": "free", "nima": "nima", "نیما": "nima",
              "دلار نیما": "nima"}
FX_NEED = "ستون‌های لازم: date (تاریخ شمسی) و دست‌کم یکی از free (دلار آزاد) یا nima (ریال)."


def _import_fx(s: Session, parsed: Parsed, res: _Result, file_name: str, sha: str, user: str,
               save) -> None:
    from orechain.core.jalali import jym
    out = res.out
    good: list[tuple[int, str, date, str, float]] = []
    seen: set[tuple[date, str]] = set()
    for row, ref, cells in parsed.rows:
        try:
            g = _jday(cells.get("date"))
            vals = {k: _num(cells.get(k), "free" if k == "free" else "nima")
                    for k in ("free", "nima") if k in cells}
            vals = {k: v for k, v in vals.items() if v is not None}
            if not vals:
                raise ValueError("نه نرخ آزاد دارد نه نیما")
            for k, v in vals.items():
                if v <= 0:
                    raise ValueError(f"نرخ {k} باید بزرگ‌تر از صفر باشد")
                if (g, k) in seen:
                    raise ValueError(f"تاریخ {jdate_str(g)} برای {k} در این فایل تکراری است")
        except ValueError as exc:
            res.error(row, str(exc))
            continue
        for k, v in vals.items():
            seen.add((g, k))
            good.append((row, ref, g, k, v))
    existing = {(r.gdate, r.kind): r for r in s.scalars(select(FxRate).where(
        FxRate.gdate.in_({g for _, _, g, _, _ in good})))} if good else {}
    imp = None
    if not res.dry_run and good:
        _, imp = save()
    for row, ref, g, kind, v in good:
        obj = existing.get((g, kind))
        if obj is None:
            status = "new"
            if imp is not None:
                jy, jm = jym(g)
                s.add(FxRate(gdate=g, kind=kind, jdate=jdate_str(g), jyear=jy, jmonth=jm,
                             close=v, import_id=imp.id, row_ref=ref))
            out["inserted"] += 1
        elif obj.close == v:
            status = "unchanged"
            out["unchanged"] += 1
        else:
            status = "updated"
            out["updated"] += 1
            if imp is not None:
                obj.close, obj.open, obj.high, obj.low = v, None, None, None
                obj.import_id, obj.row_ref = imp.id, ref
        res.preview({"row": row, "date": jdate_str(g), "kind": kind, "value": v,
                     "old_value": obj.close if obj is not None else None, "status": status})
    if out["updated"]:
        out["warnings"].append(f"{out['updated']} نرخ با مقدار فایل جایگزین می‌شود (مقدار پیشین "
                               f"در «preview» آمده است).")
    if not res.dry_run and not good:
        raise DataAdminError("هیچ سطر قابل‌استفاده‌ای در فایل نیست؛ چیزی ذخیره نشد.")


# --- Codal company months ---------------------------------------------------------------------

CODAL_HEADERS = {"company": "company", "ticker": "company", "شرکت": "company", "نماد": "company",
                 "month": "month", "ماه": "month", "product": "product", "محصول": "product",
                 "market": "market", "بازار": "market", "tonnage": "tonnage",
                 "مقدار فروش": "tonnage", "فروش (تن)": "tonnage", "amount_rial": "amount_rial",
                 "مبلغ فروش": "amount_rial", "مبلغ (ریال)": "amount_rial",
                 "prod_tonnage": "prod_tonnage", "تولید (تن)": "prod_tonnage",
                 "مقدار تولید": "prod_tonnage", "note": "note", "توضیح": "note"}
CODAL_NEED = ("ستون‌های لازم: company، month، product، market و دست‌کم یکی از tonnage، "
              "amount_rial یا prod_tonnage (قالب را از «دریافت قالب» بگیرید).")
MARKETS = {"domestic": "domestic", "داخلی": "domestic", "فروش داخلی": "domestic",
           "export": "export", "صادراتی": "export", "صادرات": "export",
           "فروش صادراتی": "export"}


def _import_codal(s: Session, parsed: Parsed, res: _Result, file_name: str, sha: str,
                  user: str, save) -> None:
    out = res.out
    companies = {normalize_fa(c.ticker): c for c in s.scalars(select(Company))}
    prods = list(s.scalars(select(Product)))
    by_code = {p.code: p for p in prods}
    by_name = {normalize_fa(p.name_fa): p for p in prods}
    by_id = {p.id: p for p in prods}
    from orechain.mapping.rules import load_rules, match
    rules = load_rules(s, "codal")
    good, seen = [], set()
    for row, ref, cells in parsed.rows:
        try:
            tick = normalize_fa(cells.get("company"))
            comp = companies.get(tick)
            if comp is None:
                raise ValueError(f"شرکتی با نماد «{cells.get('company')}» ثبت نشده است")
            try:
                y, m = parse_ym(str(cells.get("month") or ""))
            except ValueError:
                raise ValueError(f"ماه نامعتبر است: «{cells.get('month')}» (قالب: 1405/08)") from None
            if not 1350 <= y <= 1500:
                raise ValueError(f"سال ماه نامعتبر است: «{cells.get('month')}»")
            raw_name = " ".join(str(cells.get("product") or "").split())
            prod = by_code.get(raw_name) or by_name.get(normalize_fa(raw_name))
            if prod is None:   # as written in the Codal report: the codal mapping rules
                hit = match(rules, name=raw_name, category="PAS", company_id=comp.id)
                prod = by_id.get(hit[0]) if hit else None
            if prod is None:
                raise ValueError(f"محصول «{raw_name}» نه کد محصول است، نه نام فارسی آن، نه نامی "
                                 f"که قاعدهٔ نگاشت کدال بشناسد")
            market = MARKETS.get(normalize_fa(cells.get("market")).lower())
            if market is None:
                raise ValueError(f"بازار باید domestic یا export باشد: «{cells.get('market')}»")
            tons = _num(cells.get("tonnage"), "tonnage")
            amount = _num(cells.get("amount_rial"), "amount_rial")
            prod_t = _num(cells.get("prod_tonnage"), "prod_tonnage")
            if tons is None and amount is None and prod_t is None:
                raise ValueError("نه مقدار فروش دارد، نه مبلغ، نه تولید")
            key = (comp.id, raw_name, market, y, m)
            if key in seen:
                raise ValueError("همین شرکت، محصول، بازار و ماه در این فایل تکراری است")
            seen.add(key)
        except ValueError as exc:
            res.error(row, str(exc))
            continue
        note = cells.get("note")
        good.append({"row": row, "ref": ref, "company": comp, "product": prod,
                     "raw_name": raw_name[:255], "market": market, "jyear": y, "jmonth": m,
                     "sales_qty": tons, "sales_amount": amount / 1e6 if amount is not None else None,
                     "prod_qty": prod_t,
                     "rate": amount / tons if amount and tons else None,
                     "note": str(note).strip() if note not in (None, "") else None})
    imp = None
    if not res.dry_run and good:
        _, imp = save()
    replaced = 0
    for g in good:
        c = g["company"]
        q = select(CompanyMonth).where(CompanyMonth.company_id == c.id,
                                       CompanyMonth.jyear == g["jyear"],
                                       CompanyMonth.jmonth == g["jmonth"],
                                       CompanyMonth.market == g["market"])
        rows = list(s.scalars(q))
        same = next((r for r in rows if r.raw_name == g["raw_name"]), None)
        collected = [r for r in rows if r.import_id is None and r is not same
                     and r.product_id == g["product"].id]
        note = "ورود از فایل" + (f": {g['note']}" if g["note"] else "")
        vals = {"product_id": g["product"].id, "prod_qty": g["prod_qty"],
                "sales_qty": g["sales_qty"], "sales_amount": g["sales_amount"],
                "rate": g["rate"], "check_note": note[:2000]}
        if same is None:
            status = "new"
            out["inserted"] += 1
        elif same.import_id is not None and all(getattr(same, k) == v for k, v in vals.items()):
            status = "unchanged"
            out["unchanged"] += 1
        else:
            status = "updated"
            out["updated"] += 1
        replaced += len(collected) + (1 if same is not None and same.import_id is None else 0)
        res.preview({"row": g["row"], "company": c.ticker, "month": format_ym(g["jyear"], g["jmonth"]),
                     "product": g["product"].code, "raw_name": g["raw_name"],
                     "market": g["market"], "tonnage": g["sales_qty"],
                     "amount_rial": g["sales_amount"] * 1e6 if g["sales_amount"] is not None else None,
                     "prod_tonnage": g["prod_qty"], "rate": g["rate"], "status": status,
                     "replaces_codal_rows": len(collected) + (1 if same is not None
                                                              and same.import_id is None else 0)})
        if imp is None or status == "unchanged":
            continue
        for r in collected:
            s.delete(r)
        if same is None:
            same = CompanyMonth(company_id=c.id, raw_name=g["raw_name"], market=g["market"],
                                jyear=g["jyear"], jmonth=g["jmonth"])
            s.add(same)
        for k, v in vals.items():
            setattr(same, k, v)
        same.derivation, same.letter_id = None, None
        same.import_id, same.row_ref = imp.id, g["ref"]
    out["replaced_codal_rows"] = replaced
    if replaced:
        out["warnings"].append(f"{replaced} ردیف جمع‌آوری‌شده از کدال (همان شرکت، محصول، بازار و "
                               f"ماه) با ردیف‌های فایل جایگزین می‌شود.")
    if not res.dry_run and not good:
        raise DataAdminError("هیچ سطر قابل‌استفاده‌ای در فایل نیست؛ چیزی ذخیره نشد.")


# --- entry point ---------------------------------------------------------------------------

SPEC = {
    "ime": (IME_HEADERS, IME_REQUIRED, IME_NEED, (), _import_ime),
    "fx": (FX_HEADERS, ("date",), FX_NEED, ("free", "nima"), _import_fx),
    "codal": (CODAL_HEADERS, ("company", "month", "product", "market"), CODAL_NEED,
              ("tonnage", "amount_rial", "prod_tonnage"), _import_codal),
}


def duplicate_of(session: Session, source: str, sha: str) -> DataImport | None:
    return session.scalar(select(DataImport).where(DataImport.source == source,
                                                   DataImport.sha256 == sha))


def import_file(source: str, content: bytes, file_name: str, username: str,
                dry_run: bool = True) -> dict:
    """Dry run (default) or apply one own file. Raises ``DataAdminError`` (Persian)."""
    if source not in IMPORT_SOURCES:
        raise DataAdminError(f"ورود فایل برای «{source}» پشتیبانی نمی‌شود؛ مقدارهای مجاز: "
                             f"{', '.join(IMPORT_SOURCES)} (قیمت‌های دستی و جهانی صفحهٔ خودشان "
                             f"را دارند).")
    file_name = (file_name or "file").replace("\\", "/").rsplit("/", 1)[-1][:255]
    sha = hashlib.sha256(content or b"").hexdigest()
    aliases, required, need, any_of, fn = SPEC[source]
    session = get_sessionmaker()()
    try:
        dup = duplicate_of(session, source, sha)
        if dup is not None:
            raise DataAdminError(
                f"این فایل قبلاً وارد شده است (ورود شمارهٔ {dup.id}، "
                f"{format_jdate(clock.tehran_date(dup.imported_at.replace(tzinfo=dup.imported_at.tzinfo or UTC)))}، "
                f"به‌دست {dup.imported_by})؛ چیزی تغییر نکرد.", 409)
        sheets = _book(content, file_name)
        parsed = _parse(source, sheets, aliases, required, need, any_of)
        res = _Result(source, dry_run, file_name, sha, parsed)
        saved: dict = {}

        def save():
            if "imp" not in saved:
                from orechain.core.rawstore import save_raw
                doc = save_raw(session, RAW[source], file_name, content)
                imp = DataImport(source=source, file_name=file_name, sha256=sha,
                                 raw_document_id=doc.id, layout=parsed.layout,
                                 imported_by=username, imported_at=datetime.now(UTC),
                                 rows=len(parsed.rows))
                session.add(imp)
                session.flush()
                saved.update(doc=doc, imp=imp)
            return saved["doc"], saved["imp"]

        fn(session, parsed, res, file_name, sha, username, save)
        out = res.out
        if dry_run:
            session.rollback()
            return out
        doc, imp = save()
        for k in ("inserted", "updated", "unchanged", "skipped"):
            setattr(imp, k, int(out[k]))
        out["import_id"] = imp.id
        session.add(AuditLog(username=username, action=f"data.import.{source}",
                             detail=(f"{file_name} sha256={sha[:16]} import={imp.id}: inserted "
                                     f"{out['inserted']}, updated {out['updated']}, unchanged "
                                     f"{out['unchanged']}, skipped {out['skipped']}")[:4000],
                             at=datetime.now(UTC)))
        session.commit()
    except BaseException:
        session.rollback()
        raise
    finally:
        session.close()
    from orechain.metrics.common import invalidate_cache
    invalidate_cache()
    return out


def list_imports(session: Session, source: str | None = None, limit: int = 50) -> list[dict]:
    q = select(DataImport).order_by(DataImport.id.desc()).limit(limit)
    if source:
        q = q.where(DataImport.source == source)
    return [import_dict(i) for i in session.scalars(q)]


def import_dict(i: DataImport) -> dict:
    return {"id": i.id, "source": i.source, "file_name": i.file_name, "sha256": i.sha256,
            "layout": i.layout, "imported_by": i.imported_by, "imported_at": iso_utc(i.imported_at),
            "rows": i.rows, "inserted": i.inserted, "updated": i.updated,
            "unchanged": i.unchanged, "skipped": i.skipped}


__all__ = ["import_file", "list_imports", "import_dict", "compare_day", "ime_raw", "group_of",
           "IME_HEADERS", "duplicate_of"]
