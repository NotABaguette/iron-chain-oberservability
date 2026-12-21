"""IME checks: parser drift, upstream revisions, outliers, unmapped share, thin months.

Thresholds (also written into each check's ``params``):

- ``reparse``: ``REPARSE_NEWEST`` newest windows of the raw store plus ``REPARSE_SPREAD``
  windows spread evenly over the rest of history (only windows that some stored trade
  was last written from). Each is decoded with the collector's own
  ``decode_response`` / ``assign_report_keys`` / ``convert_row`` and compared field by
  field (everything the collector stores except the mapping) with the ``ime_trade`` rows
  of that document. A row last written by a *newer* document is skipped (an upstream
  revision, not drift). warn on any difference, fail above ``REPARSE_FAIL_PCT`` % of rows.
- ``refetch``: up to N most recent windows of the raw store (by window dates; windows of
  the same category group that overlap an already chosen one are skipped), fetched once
  each with the collector's request code; ``revised`` = same key, different values,
  ``missed`` = upstream row not stored, ``removed`` = stored row (same category group and
  dates) no longer upstream. warn on any difference.
- ``outliers``: a benchmark trade whose price is more than ``OUTLIER_FACTOR`` (3) times,
  or less than 1/3 of, the median that day of the product's trades of the same settlement
  group (cash-paid / credit allowed / unlabelled, ``core.settlement``); when there are fewer
  than ``OUTLIER_MIN_TRADES`` (3) such trades that day the month's median is used; with
  fewer than 3 in the month the trade is not judged. warn on any.
- ``unmapped``: share of traded rows (qty > 0) without a product, per month for the last
  ``UNMAPPED_MONTHS`` (12) months; warn when a month's unmapped tonnage exceeds
  ``UNMAPPED_WARN_PCT`` (5 %).
- ``thin``: a month with 1 or 2 benchmark trades of the product's headline settlement group
  (fewer than ``THIN_MIN_TRADES`` = 3: the trades its headline figure rests on), over the
  last ``THIN_MONTHS`` (24) ended months from the product's first month (months without
  any trade are gaps, see ``metrics.quality``). warn when a thin month falls in the last 12
  months.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import date

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from orechain.audit.base import NetworkStop, fmt, plain, result, same, skipped
from orechain.audit.net import ImeOnce, fetch_ime_window
from orechain.collectors import ime as ime_collector
from orechain.core.jalali import to_gregorian
from orechain.core.rawstore import load_raw
from orechain.metrics.common import current_ym, product_maps, prev_ym
from orechain.core import settlement as stl
from orechain.metrics.prices import _is_rial, mark_headline
from orechain.models import ImeTrade, RawDocument

SOURCE = "ime"
REPARSE_NEWEST = 20
REPARSE_SPREAD = 20
REPARSE_FAIL_PCT = 5.0
OUTLIER_FACTOR = 3.0
OUTLIER_MIN_TRADES = 3
UNMAPPED_MONTHS = 12
UNMAPPED_WARN_PCT = 5.0
THIN_MIN_TRADES = 3
THIN_MONTHS = 24

# Everything the collector stores for a trade, except the mapping (product, benchmark),
# which follows the mapping rules and is checked elsewhere.
PARSE_FIELDS = tuple(f for f in ime_collector._COMPARE
                     if f not in ("product_id", "is_benchmark")) + ("settlement",)
_KEY_RE = re.compile(r"^" + re.escape(ime_collector.TRADES_METHOD)
                     + r":(\d+)-(\d+):(\d{4}/\d{2}/\d{2})-(\d{4}/\d{2}/\d{2})$")


# --- raw-store windows -----------------------------------------------------------

def parse_window(natural_key: str) -> tuple[int, int, str, str] | None:
    """``GetAmareMoamelatList:1-49:1405/08/01-1405/08/30`` → ``(1, 49, from, to)``."""
    m = _KEY_RE.match(natural_key or "")
    if not m:
        return None
    return int(m.group(1)), int(m.group(2)), m.group(3), m.group(4)


def parse_rows(rows: list[dict]) -> dict[int, dict]:
    """Collector conversion of one response: ``report_pk`` → stored column values."""
    keys = ime_collector.assign_report_keys(rows)
    out: dict[int, dict] = {}
    for raw, key in zip(rows, keys):
        vals = ime_collector.convert_row(raw)
        if vals is not None:
            out[key] = vals
    return out


def _diff_fields(trade: ImeTrade, vals: dict) -> list[str]:
    return [f for f in PARSE_FIELDS if not same(getattr(trade, f), vals.get(f))]


def _trades_by_pk(session: Session, keys: list[int]) -> dict[int, ImeTrade]:
    out: dict[int, ImeTrade] = {}
    for i in range(0, len(keys), 500):
        for t in session.scalars(select(ImeTrade).where(ImeTrade.report_pk.in_(keys[i:i + 500]))):
            out[t.report_pk] = t
    return out


def _sample_row(window: str, kind: str, t: ImeTrade | None, vals: dict | None,
                fields: list[str] | None = None) -> dict:
    src = vals or {}
    row = {"window": window, "type": kind,
           "date": (t.jdate if t is not None else src.get("jdate")),
           "symbol": (t.symbol if t is not None else src.get("symbol")),
           "goods_name": (t.goods_name if t is not None else src.get("goods_name")),
           "report_pk": t.report_pk if t is not None else None}
    if fields:
        f = fields[0]
        row.update(field=f, fields=fields, stored=plain(getattr(t, f)), upstream=plain(src.get(f)))
    return row


# --- reparse ------------------------------------------------------------------------

def _sample_docs(session: Session) -> list[RawDocument]:
    written = {i for (i,) in session.execute(
        select(ImeTrade.raw_document_id).where(ImeTrade.raw_document_id.is_not(None)).distinct())}
    docs = []
    for d in session.scalars(select(RawDocument).where(RawDocument.source == "ime")):
        w = parse_window(d.natural_key)
        if w is not None and d.id in written:
            docs.append((w[3], w[2], d.id, d))
    docs.sort(reverse=True)
    newest = [d for *_, d in docs[:REPARSE_NEWEST]]
    rest = [d for *_, d in docs[REPARSE_NEWEST:]]
    if len(rest) <= REPARSE_SPREAD:
        spread = rest
    else:
        step = (len(rest) - 1) / (REPARSE_SPREAD - 1)
        spread = [rest[round(i * step)] for i in range(REPARSE_SPREAD)]
    return newest + spread


def check_reparse(session: Session) -> dict:
    params = {"newest_windows": REPARSE_NEWEST, "spread_windows": REPARSE_SPREAD,
              "fail_pct": REPARSE_FAIL_PCT, "fields": list(PARSE_FIELDS)}
    docs = _sample_docs(session)
    if not docs:
        return skipped(SOURCE, "reparse", "no_window", params=params)
    counts = Counter(windows=0, rows=0, diff_rows=0, changed=0, missing=0, lost=0,
                     superseded=0, unreadable=0)
    samples: list[dict] = []
    fields_hit: Counter = Counter()
    for doc in docs:
        counts["windows"] += 1
        win = doc.natural_key.split(":", 1)[1]
        try:
            parsed = parse_rows(ime_collector.decode_response(load_raw(doc)))
        except Exception as exc:  # corrupt or missing file
            counts["unreadable"] += 1
            samples.append({"window": win, "type": "unreadable", "error": str(exc)[:200]})
            continue
        own = {t.report_pk: t for t in session.scalars(
            select(ImeTrade).where(ImeTrade.raw_document_id == doc.id))}
        stored = _trades_by_pk(session, list(parsed))
        counts["rows"] += len(parsed)
        for pk, t in own.items():
            if pk not in parsed:
                counts["lost"] += 1
                samples.append(_sample_row(win, "lost", t, None))
        for pk, vals in parsed.items():
            t = stored.get(pk)
            if t is None:
                counts["missing"] += 1
                samples.append(_sample_row(win, "missing", None, vals))
                continue
            if t.raw_document_id is not None and t.raw_document_id > doc.id:
                counts["superseded"] += 1  # rewritten later from a newer response
                continue
            diff = _diff_fields(t, vals)
            if diff:
                counts["changed"] += 1
                fields_hit.update(diff)
                samples.append(_sample_row(win, "changed", t, vals, diff))
    counts["diff_rows"] = counts["changed"] + counts["missing"] + counts["lost"]
    pct = counts["diff_rows"] / counts["rows"] * 100 if counts["rows"] else 0.0
    if counts["diff_rows"] == 0 and not counts["unreadable"]:
        status = "ok"
        msg = (f"{counts['windows']} پاسخ ذخیره‌شده دوباره با کد خود گردآورنده خوانده شد؛ "
               f"{fmt(counts['rows'])} ردیف با جدول معاملات یکسان است.")
    else:
        status = "fail" if pct > REPARSE_FAIL_PCT else "warn"
        msg = (f"بازخوانی {counts['windows']} پاسخ ذخیره‌شده: {fmt(counts['diff_rows'])} ردیف از "
               f"{fmt(counts['rows'])} با جدول معاملات فرق دارد (تغییر {counts['changed']}، "
               f"ذخیره‌نشده {counts['missing']}، گم‌شده {counts['lost']})؛ شاید کد خواندن "
               f"پاسخ تغییر کرده است.")
        if counts["unreadable"]:
            msg += f" {counts['unreadable']} فایل خام خوانده نشد."
    out = result(SOURCE, "reparse", status, msg, dict(counts), samples, params)
    if fields_hit:
        out["fields"] = dict(fields_hit)
    return out


# --- refetch ------------------------------------------------------------------------

def recent_windows(session: Session, n: int) -> list[tuple[int, int, str, str]]:
    """Up to ``n`` most recent raw-store windows, no two overlapping in one category group."""
    seen = set()
    cands = []
    for (key,) in session.execute(select(RawDocument.natural_key).where(RawDocument.source == "ime")):
        w = parse_window(key)
        if w is not None and w not in seen:
            seen.add(w)
            cands.append(w)
    cands.sort(key=lambda w: (to_gregorian(w[3]), to_gregorian(w[2])), reverse=True)
    chosen: list[tuple[int, int, str, str]] = []
    for w in cands:
        if len(chosen) >= n:
            break
        f, t = to_gregorian(w[2]), to_gregorian(w[3])
        if any(c[:2] == w[:2] and not (t < to_gregorian(c[2]) or f > to_gregorian(c[3]))
               for c in chosen):
            continue
        chosen.append(w)
    return chosen


def _stored_window(session: Session, main: int, cat: int, date_from: str, date_to: str
                   ) -> dict[int, ImeTrade]:
    q = select(ImeTrade).where(ImeTrade.category.like(f"{main}-{cat}-%"),
                               ImeTrade.gdate >= to_gregorian(date_from),
                               ImeTrade.gdate <= to_gregorian(date_to))
    return {t.report_pk: t for t in session.scalars(q)}


def compare_window(session: Session, window: tuple[int, int, str, str], rows: list[dict]
                   ) -> tuple[Counter, list[dict]]:
    main, cat, date_from, date_to = window
    win = f"{main}-{cat}:{date_from}-{date_to}"
    upstream = parse_rows(rows)
    stored = _stored_window(session, main, cat, date_from, date_to)
    extra = [k for k in upstream if k not in stored]
    stored.update(_trades_by_pk(session, extra))
    c: Counter = Counter(rows=len(upstream), revised=0, missed=0, removed=0)
    samples: list[dict] = []
    for pk, vals in upstream.items():
        t = stored.get(pk)
        if t is None:
            c["missed"] += 1
            samples.append(_sample_row(win, "missed", None, vals))
            continue
        diff = _diff_fields(t, vals)
        if diff:
            c["revised"] += 1
            samples.append(_sample_row(win, "revised", t, vals, diff))
    for pk, t in stored.items():
        if pk not in upstream:
            c["removed"] += 1
            samples.append(_sample_row(win, "removed", t, None))
    return c, samples


def check_refetch(session: Session, n: int, transport=None) -> dict:
    params = {"max_windows": n, "min_interval_s": ime_collector.MIN_INTERVAL_S,
              "user_agent": ime_collector.USER_AGENT}
    if n <= 0:
        return skipped(SOURCE, "refetch", "disabled", params=params)
    windows = recent_windows(session, n)
    if not windows:
        return skipped(SOURCE, "refetch", "no_window", params=params)
    counts: Counter = Counter(windows=0, rows=0, revised=0, missed=0, removed=0)
    samples: list[dict] = []
    stop: NetworkStop | None = None
    http = ImeOnce(transport)
    try:
        for w in windows:
            try:
                rows = fetch_ime_window(http, *w)
            except NetworkStop as exc:
                stop = exc
                break
            c, s = compare_window(session, w, rows)
            counts["windows"] += 1
            counts.update(c)
            samples.extend(s)
    finally:
        http.close()
    counts["requests"] = http.requests
    diffs = counts["revised"] + counts["missed"] + counts["removed"]
    counts["diff_rows"] = diffs
    wins = ", ".join(f"{m}-{c}:{f}-{t}" for m, c, f, t in windows[:counts["windows"]])
    if stop is not None:
        detail = stop.reason
        if counts["windows"]:
            detail += (f"؛ پیش از توقف {counts['windows']} بازه مقایسه شد و "
                       f"{diffs} ردیف تفاوت داشت")
        return skipped(SOURCE, "refetch", stop.kind, detail, dict(counts), samples, params)
    if diffs == 0:
        return result(SOURCE, "refetch", "ok",
                      f"{counts['windows']} بازهٔ اخیر دوباره از بورس کالا گرفته شد ({wins})؛ "
                      f"{fmt(counts['rows'])} ردیف با داده ذخیره‌شده یکسان است.",
                      dict(counts), samples, params)
    return result(SOURCE, "refetch", "warn",
                  f"بازگیری {counts['windows']} بازهٔ اخیر ({wins}): {counts['revised']} معامله "
                  f"در منبع اصلاح شده، {counts['missed']} معامله ذخیره نشده و "
                  f"{counts['removed']} معامله دیگر در منبع نیست. داده ذخیره‌شده تغییر داده "
                  f"نشد؛ گردآوری دوباره آن بازه‌ها (collect ime --force) اصلاحش می‌کند.",
                  dict(counts), samples, params)


# --- outliers -----------------------------------------------------------------------

def benchmark_trades(session: Session) -> pd.DataFrame:
    """Benchmark trades as the price metrics use them, with identifying columns, the
    settlement group and whether the trade counts in the headline figure."""
    id2code, by_code = product_maps(session)
    rows = session.execute(select(
        ImeTrade.product_id, ImeTrade.jdate, ImeTrade.jyear, ImeTrade.jmonth, ImeTrade.price_avg,
        ImeTrade.qty, ImeTrade.currency, ImeTrade.goods_name, ImeTrade.producer, ImeTrade.symbol,
        ImeTrade.contract_type, ImeTrade.report_pk, ImeTrade.settlement).where(
        ImeTrade.is_benchmark.is_(True), ImeTrade.product_id.is_not(None), ImeTrade.qty > 0,
        ImeTrade.price_avg > 0)).all()
    recs = [(id2code[r[0]], r[1], f"{r[2]:04d}/{r[3]:02d}", float(r[4]), float(r[5]), r[7],
             r[8], r[9], r[10], r[11], stl.group_of(r[12]))
            for r in rows if r[0] in id2code and _is_rial(r[6])]
    df = pd.DataFrame(recs, columns=["product", "jdate", "ym", "price", "qty", "goods_name",
                                     "producer", "symbol", "contract_type", "report_pk",
                                     "settlement"])
    df["headline"] = mark_headline(df, by_code)
    return df


def find_outliers(df: pd.DataFrame) -> pd.DataFrame:
    """Rows of ``benchmark_trades`` outside [median/3, median×3]; adds median, basis, ratio."""
    if df.empty:
        return df.assign(median=[], basis=[], ratio=[])
    d = df.copy()
    if "settlement" not in d:
        d["settlement"] = stl.UNKNOWN
    gd = d.groupby(["product", "settlement", "jdate"])["price"]
    gm = d.groupby(["product", "settlement", "ym"])["price"]
    d["dmed"], d["dn"] = gd.transform("median"), gd.transform("size")
    d["mmed"], d["mn"] = gm.transform("median"), gm.transform("size")
    use_day = d["dn"] >= OUTLIER_MIN_TRADES
    use_month = ~use_day & (d["mn"] >= OUTLIER_MIN_TRADES)
    d["median"] = d["dmed"].where(use_day, d["mmed"].where(use_month))
    d["basis"] = ["day" if a else ("month" if b else None) for a, b in zip(use_day, use_month)]
    d["ratio"] = d["price"] / d["median"]
    hit = d[(d["ratio"] > OUTLIER_FACTOR) | (d["ratio"] < 1 / OUTLIER_FACTOR)]
    out = hit.drop(columns=["dmed", "dn", "mmed", "mn"])
    out.attrs["unjudged"] = int(d["median"].isna().sum())
    out.attrs["checked"] = int(len(d))
    return out


def check_outliers(session: Session, today: date) -> dict:
    params = {"factor": OUTLIER_FACTOR, "min_trades_for_median": OUTLIER_MIN_TRADES}
    df = benchmark_trades(session)
    if df.empty:
        return result(SOURCE, "outliers", "ok", "معامله شاخصی برای بررسی نیست.", {"checked": 0},
                      params=params)
    out = find_outliers(df)
    since = prev_ym(current_ym(today), 11)
    recent = out[out["ym"] >= since]
    counts = {"checked": out.attrs.get("checked", len(df)), "outliers": int(len(out)),
              "outliers_12m": int(len(recent)), "unjudged": out.attrs.get("unjudged", 0)}
    by_product = {p: int(n) for p, n in out.groupby("product").size().items()}
    samples = [{"date": r.jdate, "product": r.product, "goods_name": r.goods_name,
                "producer": r.producer, "symbol": r.symbol, "contract_type": r.contract_type,
                "settlement": r.settlement, "qty": r.qty, "price": round(r.price),
                "median": round(r.median),
                "basis": r.basis, "ratio": round(r.ratio, 3), "report_pk": int(r.report_pk)}
               for r in out.sort_values(["jdate", "ratio"], ascending=[False, True])
               .itertuples()]
    if out.empty:
        return result(SOURCE, "outliers", "ok",
                      f"در {fmt(counts['checked'])} معامله شاخص، قیمتی بیش از 3 برابر یا کمتر از "
                      f"یک‌سوم میانه روز (یا ماه) دیده نشد.", counts, samples, params,
                      by_product=by_product)
    _, by_code = product_maps(session)
    names = "، ".join(f"{by_code.get(p, {}).get('name_fa', p)} {n}"
                     for p, n in sorted(by_product.items(), key=lambda x: -x[1]))
    return result(SOURCE, "outliers", "warn",
                  f"{counts['outliers']} معامله شاخص بیش از 3 برابر یا کمتر از یک‌سوم میانه روز "
                  f"(یا ماه) است ({names})؛ {counts['outliers_12m']} مورد در 12 ماه اخیر. "
                  f"احتمالاً واحد یا نگاشت کالا (مثلاً عیار یا نوع دیگر) اشتباه است.",
                  counts, samples, params, by_product=by_product)


# --- unmapped -----------------------------------------------------------------------

def check_unmapped(session: Session, today: date) -> dict:
    params = {"months": UNMAPPED_MONTHS, "warn_pct_of_tonnage": UNMAPPED_WARN_PCT}
    end = current_ym(today)
    start = prev_ym(end, UNMAPPED_MONTHS - 1)
    sy, sm = int(start[:4]), int(start[5:7])
    rows = session.execute(select(
        ImeTrade.jyear, ImeTrade.jmonth, ImeTrade.product_id, ImeTrade.qty, ImeTrade.goods_name,
        ImeTrade.category, ImeTrade.jdate).where(
        ImeTrade.qty > 0, (ImeTrade.jyear * 100 + ImeTrade.jmonth) >= sy * 100 + sm)).all()
    per: dict[str, list[float]] = defaultdict(lambda: [0, 0, 0.0, 0.0])
    names: dict[tuple, list] = {}
    for y, m, pid, qty, name, cat, jd in rows:
        key = f"{y:04d}/{m:02d}"
        if key > end:
            continue
        p = per[key]
        p[0] += 1
        p[2] += float(qty)
        if pid is None:
            p[1] += 1
            p[3] += float(qty)
            n = names.setdefault((name, cat), [0, 0.0, jd])
            n[0] += 1
            n[1] += float(qty)
            n[2] = max(n[2], jd)
    by_month = []
    for key in sorted(per):
        rows_, un_rows, qty_, un_qty = per[key]
        by_month.append({"ym": key, "rows": rows_, "unmapped_rows": un_rows,
                         "unmapped_qty": round(un_qty, 1),
                         "unmapped_qty_pct": round(un_qty / qty_ * 100, 2) if qty_ else 0.0,
                         "unmapped_rows_pct": round(un_rows / rows_ * 100, 2) if rows_ else 0.0})
    worst = max(by_month, key=lambda r: r["unmapped_qty_pct"], default=None)
    counts = {"months": len(by_month), "rows": sum(r["rows"] for r in by_month),
              "unmapped_rows": sum(r["unmapped_rows"] for r in by_month),
              "max_month_pct": worst["unmapped_qty_pct"] if worst else 0.0}
    samples = [{"goods_name": n, "category": c, "rows": v[0], "qty": round(v[1], 1),
                "last_date": v[2]} for (n, c), v in sorted(names.items(), key=lambda x: -x[1][1])]
    over = [r for r in by_month if r["unmapped_qty_pct"] > UNMAPPED_WARN_PCT]
    if over:
        msg = (f"در {len(over)} ماه از {len(by_month)} ماه اخیر بیش از {UNMAPPED_WARN_PCT:g}٪ "
               f"تناژ معاملات به کالایی نگاشت نشده است (بیشترین {worst['unmapped_qty_pct']}٪ در "
               f"{worst['ym']}). قاعدهٔ نگاشت برای این نام‌ها لازم است.")
        status = "warn"
    else:
        msg = (f"در {len(by_month)} ماه اخیر {fmt(counts['unmapped_rows'])} ردیف از "
               f"{fmt(counts['rows'])} معامله بدون کالا ماند (بیشترین سهم تناژ در یک ماه "
               f"{counts['max_month_pct']}٪).")
        status = "ok"
    return result(SOURCE, "unmapped", status, msg, counts, samples, params, by_month=by_month)


# --- thin ---------------------------------------------------------------------------

def check_thin(session: Session, today: date) -> dict:
    params = {"min_trades": THIN_MIN_TRADES, "months": THIN_MONTHS, "warn_within_months": 12}
    df = benchmark_trades(session)
    df = df[df["headline"].astype(bool)] if not df.empty else df
    last = prev_ym(current_ym(today))
    start = prev_ym(last, THIN_MONTHS - 1)
    recent_from = prev_ym(last, 11)
    if df.empty:
        return result(SOURCE, "thin", "ok", "معامله شاخصی برای بررسی نیست.", {"products": 0},
                      params=params)
    _, by_code = product_maps(session)
    first = df.groupby("product")["ym"].min().to_dict()
    win = df[(df["ym"] >= start) & (df["ym"] <= last)]
    if win.empty:
        g = pd.DataFrame(columns=["product", "ym", "trades", "qty"])
    else:
        g = win.groupby(["product", "ym"]).agg(trades=("price", "size"),
                                               qty=("qty", "sum")).reset_index()
    thin = g[g["trades"] < THIN_MIN_TRADES]
    thin = thin[pd.Series([m >= first.get(p, m) for p, m in zip(thin["product"], thin["ym"])],
                          index=thin.index, dtype=bool)]
    by_product = {p: int(n) for p, n in thin.groupby("product").size().items()}
    recent = thin[thin["ym"] >= recent_from]
    counts = {"products": int(df["product"].nunique()), "thin_months": int(len(thin)),
              "thin_months_12m": int(len(recent))}
    samples = [{"product": r.product, "name_fa": by_code.get(r.product, {}).get("name_fa"),
                "ym": r.ym, "trades": int(r.trades), "qty": round(float(r.qty), 1)}
               for r in thin.sort_values(["ym", "product"], ascending=[False, True]).itertuples()]
    if thin.empty:
        return result(SOURCE, "thin", "ok",
                      f"در {THIN_MONTHS} ماه اخیر هر کالای شاخص در هر ماهی که معامله داشته "
                      f"دست‌کم {THIN_MIN_TRADES} معامله شاخص داشته است.", counts, samples, params)
    names = "، ".join(f"{by_code.get(p, {}).get('name_fa', p)} {n}"
                      for p, n in sorted(by_product.items(), key=lambda x: -x[1]))
    status = "warn" if not recent.empty else "ok"
    return result(SOURCE, "thin", status,
                  f"{counts['thin_months']} ماه با کمتر از {THIN_MIN_TRADES} معامله شاخص در "
                  f"{THIN_MONTHS} ماه اخیر ({names})؛ {counts['thin_months_12m']} مورد در 12 ماه "
                  f"اخیر. قیمت آن ماه‌ها به یکی دو معامله تکیه دارد.",
                  counts, samples, params, by_product=by_product)


__all__ = ["check_reparse", "check_refetch", "check_outliers", "check_unmapped", "check_thin",
           "parse_window", "parse_rows", "recent_windows", "compare_window", "find_outliers",
           "benchmark_trades"]
