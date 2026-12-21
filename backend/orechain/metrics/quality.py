"""Data quality for ``GET /api/quality``: health per source, completeness, Codal backfill.

Pure functions of a database session and the date (plus two files in the data dir: the
latest audit result and Codal's ``codal_state.json``). Nothing here sends a request.

Completeness (``completeness``):
- IME, one row per benchmark product: months from its first month with a usable benchmark
  trade of its headline settlement group (the same trades ``/api/series/prices`` averages
  by default; a month with only the other group's lots is missing) to the current month if
  it has trades, else the last ended month. A product without trades in the last
  ``INACTIVE_MONTHS`` (12) months is inactive (``active: false``, e.g. scrap after 1394):
  its range ends at its last month with trades.
- Codal, one row per company with resolved months: first resolved month to the last
  ended month.
- FX (free and NIMA dollar), counted in trading days (``unit: "day"``): for every Jalali
  year the expected weekdays are the weekdays that carry a rate in at least
  ``FX_WEEKDAY_SHARE`` (50 %) of that year's weeks (Saturday–Friday weeks with any rate;
  a year with fewer than ``FX_MIN_WEEKS`` (8) such weeks borrows the neighbouring year's
  pattern). In 1404–1405 both series run Saturday–Thursday. Expected days run from the
  first rate to yesterday (Tehran). A month is missing when it has rates on fewer than
  ``FX_DAY_SHARE`` (60 %) of its expected days (public holidays alone stay above that).
``missing`` lists at most ``MISSING_MAX`` (24) months, most recent first.

Health (``sources``), one entry per source of ``metrics.freshness.ORDER``; issue levels are
``warn`` or ``fail``:
- ``stale``: data older than the freshness threshold (IME 7 days, free dollar 4, Codal 70
  after the period end, …): warn, fail beyond ``STALE_FAIL_FACTOR`` (3) × the threshold.
  Also warn when the collector has not finished a run without error for
  ``STOPPED_HOURS`` (IME 50 h: two daily runs; TGJU and Codal 26 h: a whole day's runs).
- ``run_failed``: the latest run failed (IME: the latest window; TGJU: per series; Codal:
  per step search / report / parse), or the audit's re-fetch was refused or stopped.
- ``cooldown``: Codal's cool-down (``codal_state.json``) is active; nothing is fetched
  from Codal until it ends.
- ``format``: IME — the newest window of a category group within ``FORMAT_WINDOW_DAYS``
  (45) days returned zero rows on trading days although the group had trades before, or
  recent windows failed to decode (fail from ``FORMAT_FAIL_RUNS`` (3)); TGJU — the latest
  run of a series found no parseable rows or could not decode the answer (fail); Codal —
  ``CODAL_FORMAT_BAD`` (3) or more of the newest ``CODAL_FORMAT_SAMPLE`` (10) fetched
  letters need review or failed to parse (warn).
- ``gap``: completeness rows with missing months in the last ``GAP_RECENT_MONTHS`` (12)
  months; tracked Codal companies without any resolved month.
- ``identity``: a company whose Codal name or symbol differs from the seed (fail), or
  whose data is in use without a confirmed name (warn).
- Audit checks with status warn or fail become issues of their source (reparse →
  ``parser_drift``, refetch / fx_refetch → ``refetch_diff``, outliers / fx_gap →
  ``outlier``, rate → ``rate_mismatch``, unmapped, thin, identity, amendments / letters →
  ``gap``, fx_columns → ``format``); the audit's identity check only when it found a
  mismatch, since identity is also checked live on every request.
A source's status is ``empty`` without data, else the worst issue level or ``ok``.
``overall`` is the worst status of all sources; an empty collected source (IME, Codal,
FX) counts as fail, an empty manual source (bazaar, global, national) is ignored.
"""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from orechain.core import clock
from orechain.core.jalali import jdate_str, jym, to_gregorian
from orechain.metrics.common import current_ym, month_grid, prev_ym, products
from orechain.metrics.freshness import NAMES, ORDER, THRESHOLD_DAYS, freshness
from orechain.metrics.prices import ime_monthly
from orechain.models import CodalLetter, CollectorRun, Company, CompanyMonth, FxRate

MISSING_MAX = 24
INACTIVE_MONTHS = 12
GAP_RECENT_MONTHS = 12
FX_DAY_SHARE = 0.6
FX_WEEKDAY_SHARE = 0.5
FX_MIN_WEEKS = 8
CODAL_FORMAT_START = "1397/03"
STALE_FAIL_FACTOR = 3
STOPPED_HOURS = {"ime": 50, "fx": 26, "codal": 26}
FORMAT_WINDOW_DAYS = 45
FORMAT_FAIL_RUNS = 3
CODAL_FORMAT_SAMPLE = 10
CODAL_FORMAT_BAD = 3

COLLECTORS = {"ime": ("ime",), "fx": ("fx_tgju",),
              "codal": ("codal_search", "codal_report", "codal_parse")}
COLLECTED = ("ime", "codal", "fx")
FX_NAMES = {"free": "دلار آزاد", "nima": "دلار نیما"}
STEP_NAMES = {"codal_search": "جست‌وجوی نامه‌ها", "codal_report": "گرفتن گزارش‌ها",
              "codal_parse": "خواندن گزارش‌ها"}
AUDIT_CODES = {"reparse": "parser_drift", "refetch": "refetch_diff", "fx_refetch": "refetch_diff",
               "outliers": "outlier", "fx_gap": "outlier", "unmapped": "unmapped", "thin": "thin",
               "rate": "rate_mismatch", "identity": "identity", "amendments": "gap",
               "letters": "gap", "fx_columns": "format"}
_RANK = {"ok": 0, "warn": 1, "fail": 2}
_FORMAT_ERR = re.compile(r"JSONDecodeError|UnicodeDecodeError|ValueError|KeyError|TooLarge|"
                         r"unexpected|no parseable", re.I)
_BLOCK_ERR = re.compile(r"^(refused|blocked)|captcha", re.I)
_IME_WINDOW = re.compile(r"^(\d+)-(\d+):(\d{4}/\d{2}/\d{2})-(\d{4}/\d{2}/\d{2})$")


def _now() -> datetime:
    return clock.now()  # the app clock, so ORECHAIN_NOW applies


def tehran_today(now: datetime | None = None) -> date:
    return clock.tehran_date(now or _now())


def iso_z(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def issue(level: str, code: str, message_fa: str, detail: dict | None = None) -> dict:
    return {"level": level, "code": code, "message_fa": message_fa, "detail": detail or {}}


def _worst(levels) -> str:
    out = "ok"
    for lv in levels:
        if _RANK.get(lv, 0) > _RANK[out]:
            out = lv
    return out


def _row(source: str, key: str, name_fa: str, grid: list[str], present: set[str], **extra
         ) -> dict:
    missing = [m for m in grid if m not in present]
    expected, have = len(grid), len(grid) - len(missing)
    return {"source": source, "key": key, "name_fa": name_fa,
            "first": grid[0] if grid else None, "last": grid[-1] if grid else None,
            "expected": expected, "present": have,
            "pct": round(100.0 * have / expected, 1) if expected else None,
            "missing": missing[::-1][:MISSING_MAX], "missing_count": len(missing),
            "unit": "month", **extra}


# --- completeness ------------------------------------------------------------------

def ime_completeness(session: Session, today: date) -> list[dict]:
    m = ime_monthly(session)
    if m.empty:
        return []
    cur = current_ym(today)
    ended = prev_ym(cur)
    active_from = prev_ym(cur, INACTIVE_MONTHS - 1)
    by_product = m.groupby("product")["ym"].apply(set).to_dict()
    out = []
    for p in products(session):
        months = by_product.get(p["code"])
        if not months:
            continue
        first, last_data = min(months), max(months)
        active = last_data >= active_from
        last = max(ended, last_data) if active else last_data
        out.append(_row("ime", p["code"], p["name_fa"], month_grid(first, last), months,
                        active=active))
    return out


def _resolved_months(session: Session) -> dict[int, set[str]]:
    out: dict[int, set[str]] = defaultdict(set)
    for cid, y, mo in session.execute(select(CompanyMonth.company_id, CompanyMonth.jyear,
                                             CompanyMonth.jmonth).distinct()):
        out[cid].add(f"{y:04d}/{mo:02d}")
    return out


def codal_completeness(session: Session, today: date) -> list[dict]:
    ended = prev_ym(current_ym(today))
    resolved = _resolved_months(session)
    out = []
    for c in session.scalars(select(Company).order_by(Company.id)):
        months = resolved.get(c.id)
        if not months:
            continue
        first = min(months)
        grid = month_grid(first, max(ended, max(months)))
        out.append(_row("codal", c.ticker, c.name_fa, grid, months, active=True))
    return out


def _week(d: date) -> int:
    """Index of the Saturday–Friday week holding ``d``."""
    return (d.toordinal() + 1) // 7  # ordinal 1 (0001-01-01) is a Monday


def weekday_patterns(days: list[date]) -> dict[int, set[int]]:
    """Jalali year → expected weekdays (``date.weekday()`` numbers) from the data itself."""
    per_year: dict[int, list[date]] = defaultdict(list)
    for d in days:
        per_year[jym(d)[0]].append(d)
    raw: dict[int, set[int] | None] = {}
    for y, ds in per_year.items():
        weeks: dict[int, set[int]] = defaultdict(set)
        for d in ds:
            weeks[_week(d)].add(d.weekday())
        if len(weeks) < FX_MIN_WEEKS:
            raw[y] = None
            continue
        share = Counter(wd for wds in weeks.values() for wd in wds)
        raw[y] = {wd for wd, n in share.items() if n >= FX_WEEKDAY_SHARE * len(weeks)}
    years = sorted(raw)
    out: dict[int, set[int]] = {}
    for i, y in enumerate(years):
        pat = raw[y]
        if pat is None:  # too few weeks: borrow the nearest year with a pattern
            for j in sorted(range(len(years)), key=lambda j: (abs(j - i), j > i)):
                if raw[years[j]] is not None:
                    pat = raw[years[j]]
                    break
        out[y] = pat if pat else {d.weekday() for d in per_year[y]}
    return out


def fx_days(session: Session, kind: str, today: date) -> dict | None:
    """Expected vs present trading days per month for one FX series."""
    days = sorted({g for (g,) in session.execute(
        select(FxRate.gdate).where(FxRate.kind == kind, FxRate.close.is_not(None),
                                   FxRate.close > 0))})
    days = [date.fromisoformat(d) if isinstance(d, str) else d for d in days]
    if not days:
        return None
    pats = weekday_patterns(days)
    have = set(days)
    end = today - timedelta(days=1)
    first = days[0]
    months: dict[str, list[int]] = {}
    d = first
    last_pat = pats[max(pats)]
    while d <= max(end, days[-1]):
        y, mo = jym(d)
        key = f"{y:04d}/{mo:02d}"
        rec = months.setdefault(key, [0, 0, 0])  # expected, present on expected days, any day
        if d in have:
            rec[2] += 1
        if d.weekday() in pats.get(y, last_pat):
            rec[0] += 1
            rec[1] += d in have
        d += timedelta(days=1)
    return {"first": jdate_str(first), "last": jdate_str(days[-1]), "patterns": pats,
            "months": months}


def fx_completeness(session: Session, today: date) -> list[dict]:
    out = []
    for kind in ("free", "nima"):
        info = fx_days(session, kind, today)
        if info is None:
            continue
        months = info["months"]
        grid = list(months)
        missing = [k for k, (exp, pres, _) in months.items() if exp and pres < FX_DAY_SHARE * exp]
        exp_total = sum(v[0] for v in months.values())
        pres_total = sum(v[1] for v in months.values())
        cur_year = max(info["patterns"])
        weekdays = sorted(info["patterns"][cur_year], key=lambda wd: (wd - 5) % 7)
        out.append({
            "source": "fx", "key": kind, "name_fa": FX_NAMES[kind],
            "first": grid[0], "last": grid[-1], "expected": exp_total, "present": pres_total,
            "pct": round(100.0 * pres_total / exp_total, 1) if exp_total else None,
            "missing": missing[::-1][:MISSING_MAX], "missing_count": len(missing),
            "unit": "day", "active": True,
            "weekdays": weekdays,  # date.weekday(): 5 = Saturday … 3 = Thursday
            "months": [{"ym": k, "expected": v[0], "present": v[1], "days": v[2]}
                       for k, v in list(months.items())[-12:]][::-1]})
    return out


def completeness(session: Session, today: date) -> list[dict]:
    return (ime_completeness(session, today) + codal_completeness(session, today)
            + fx_completeness(session, today))


# --- codal backfill ------------------------------------------------------------------

def codal_backfill(session: Session, today: date, identities: list[dict] | None = None
                   ) -> list[dict]:
    from orechain.audit.codal import company_identity
    from orechain.core.textnorm import normalize_fa
    ended = prev_ym(current_ym(today))
    resolved = _resolved_months(session)
    letters: dict[int, list[CodalLetter]] = defaultdict(list)
    for lt in session.scalars(select(CodalLetter)):
        letters[lt.company_id].append(lt)
    ident = {normalize_fa(r["ticker"]): r for r in
             (identities if identities is not None else company_identity(session, 1))}
    out = []
    for c in session.scalars(select(Company).order_by(Company.id)):
        lts = letters.get(c.id, [])
        months = resolved.get(c.id, set())
        letter_months = sorted(f"{lt.jyear:04d}/{lt.jmonth:02d}" for lt in lts
                               if lt.period_months == 1 and lt.jyear
                               and lt.parse_status != "deferred")
        if months:
            first, basis = min(months), "resolved"
        elif letter_months:
            first, basis = letter_months[0], "letters"
        else:
            first, basis = None, "assumed"
        start = first or CODAL_FORMAT_START
        expected = len(month_grid(start, ended)) if start <= ended else 0
        st = Counter()
        for lt in lts:
            if lt.raw_document_id is None and lt.parse_status != "deferred" and lt.url:
                st["queued"] += 1
            elif lt.parse_status in ("failed", "needs_review", "deferred", "parsed", "pending"):
                st[lt.parse_status] += 1
        idr = ident.get(normalize_fa(c.ticker), {})
        out.append({"ticker": c.ticker, "name_fa": c.name_fa, "first": first,
                    "expected": expected, "resolved": len(months), "queued": st["queued"],
                    "failed": st["failed"], "needs_review": st["needs_review"],
                    "identity": idr.get("identity", "unknown"),
                    "codal_name": idr.get("codal_name"),
                    "tracked": bool(c.tracked), "letters": len(lts), "deferred": st["deferred"],
                    "last": max(months) if months else None, "first_basis": basis})
    return out


# --- runs ----------------------------------------------------------------------------

def _finished_runs(session: Session, collectors: tuple[str, ...]) -> list[CollectorRun]:
    return list(session.scalars(
        select(CollectorRun).where(CollectorRun.collector.in_(collectors),
                                   CollectorRun.status != "running")
        .order_by(CollectorRun.started_at, CollectorRun.id)))


def _run_at(r: CollectorRun) -> datetime | None:
    return _aware(r.finished_at or r.started_at)


def _run_ref(r: CollectorRun | None) -> dict | None:
    if r is None:
        return None
    return {"at": iso_z(_run_at(r)), "status": r.status, "rows": r.rows or 0,
            "collector": r.collector, "window": r.window}


def _latest_by(runs: list[CollectorRun], key) -> dict:
    out = {}
    for r in runs:
        out[key(r)] = r  # runs are in start order: the last one wins
    return out


def _run_issues(source: str, runs: list[CollectorRun], now: datetime,
                cooldown: dict | None) -> list[dict]:
    out = []
    if source == "ime":
        latest = {"": runs[-1]} if runs else {}
    elif source == "fx":
        latest = _latest_by(runs, lambda r: (r.window or "").split(":")[0])
    else:
        latest = _latest_by(runs, lambda r: r.collector)
    for key, r in latest.items():
        if r.status != "failed":
            continue
        err = (r.error or "").strip()
        if source in ("ime", "fx") and _FORMAT_ERR.search(err) and not _BLOCK_ERR.search(err):
            continue  # reported as a format issue
        what = {"ime": "آخرین اجرای گردآورنده بورس کالا",
                "fx": f"آخرین گرفتن {FX_NAMES.get(key, key)}",
                "codal": f"آخرین «{STEP_NAMES.get(key, key)}» کدال"}[source]
        why = ("منبع درخواست را نپذیرفت یا کپچا نشان داد؛ گردآورنده متوقف شد و دوباره تلاش "
               "نمی‌کند تا مالک بررسی کند" if _BLOCK_ERR.search(err) else "با خطا تمام شد")
        out.append(issue("warn", "run_failed",
                         f"{what} ({jdate_str(_run_at(r).date())}) {why}.",
                         {"collector": r.collector, "window": r.window, "at": iso_z(_run_at(r)),
                          "error": err[:300]}))
    ok_runs = [r for r in runs if r.status in ("ok", "empty")]
    last_ok = _run_at(ok_runs[-1]) if ok_runs else None
    limit = STOPPED_HOURS.get(source)
    if limit and not (source == "codal" and cooldown):
        if last_ok is None:
            out.append(issue("warn", "stale", "هیچ اجرای موفقی از گردآورنده ثبت نشده است.",
                             {"kind": "collector", "last_success": None,
                              "threshold_hours": limit}))
        else:
            hours = (now - last_ok).total_seconds() / 3600
            if hours > limit:
                out.append(issue("warn", "stale",
                                 f"گردآورنده از {jdate_str(last_ok.date())} ({int(hours)} ساعت پیش) "
                                 f"اجرای موفقی نداشته است (آستانه {limit} ساعت)؛ زمان‌بند را "
                                 f"بررسی کنید.",
                                 {"kind": "collector", "last_success": iso_z(last_ok),
                                  "hours": round(hours, 1), "threshold_hours": limit}))
    return out


# --- format ----------------------------------------------------------------------------

def _ime_format(runs: list[CollectorRun], today: date) -> list[dict]:
    latest = _latest_by(runs, lambda r: r.window)
    groups: dict[str, list[tuple[date, CollectorRun]]] = defaultdict(list)
    for win, r in latest.items():
        m = _IME_WINDOW.match(win or "")
        if not m:
            continue
        try:
            end = to_gregorian(m.group(4))
        except ValueError:
            continue
        groups[f"{m.group(1)}-{m.group(2)}"].append((end, r))
    since = today - timedelta(days=FORMAT_WINDOW_DAYS)
    zero, decode, recent_groups = [], [], 0
    for g, items in sorted(groups.items()):
        items.sort(key=lambda x: x[0])
        recent = [x for x in items if x[0] >= since]
        if not recent:
            continue
        recent_groups += 1
        end, newest = recent[-1]
        had_rows = any((r.rows or 0) > 0 for e, r in items if e < end)
        if newest.status == "empty" and had_rows:
            zero.append({"group": g, "window": newest.window, "at": iso_z(_run_at(newest))})
        for _, r in recent:
            err = r.error or ""
            if r.status == "failed" and _FORMAT_ERR.search(err) and not _BLOCK_ERR.search(err):
                decode.append({"window": r.window, "error": err[:200]})
    out = []
    if zero:
        level = "fail" if len(zero) == recent_groups else "warn"
        out.append(issue(level, "format",
                         f"تازه‌ترین بازهٔ {len(zero)} گروه کالایی در روزهای کاری معامله‌ای "
                         f"برنگرداند، در حالی که پیش‌تر داشت ({'، '.join(z['group'] for z in zero)})؛ "
                         f"شاید قالب پاسخ بورس عوض شده یا تعطیلی طولانی بوده است.",
                         {"windows": zero}))
    if decode:
        level = "fail" if len(decode) >= FORMAT_FAIL_RUNS else "warn"
        out.append(issue(level, "format",
                         f"پاسخ {len(decode)} بازهٔ اخیر بورس کالا خوانده نشد؛ شاید قالب پاسخ عوض "
                         f"شده است.", {"windows": decode[:10]}))
    return out


def _fx_format(runs: list[CollectorRun]) -> list[dict]:
    out = []
    latest = _latest_by(runs, lambda r: (r.window or "").split(":")[0])
    for kind, r in latest.items():
        err = r.error or ""
        bad = r.status == "empty" or (r.status == "failed" and _FORMAT_ERR.search(err)
                                       and not _BLOCK_ERR.search(err))
        if bad:
            out.append(issue("fail", "format",
                             f"آخرین صفحهٔ {FX_NAMES.get(kind, kind)} در TGJU ردیف قابل خواندنی "
                             f"نداشت؛ شاید قالب جدول عوض شده است.",
                             {"window": r.window, "at": iso_z(_run_at(r)), "error": err[:300]}))
    return out


def _codal_format(session: Session) -> list[dict]:
    rows = session.execute(
        select(CodalLetter.tracing_no, CodalLetter.parse_status, CodalLetter.publish_dt,
               CodalLetter.parse_note)
        .where(CodalLetter.raw_document_id.is_not(None))
        .order_by(CodalLetter.publish_dt.desc(), CodalLetter.tracing_no.desc())
        .limit(CODAL_FORMAT_SAMPLE)).all()
    bad = [r for r in rows if r.parse_status in ("needs_review", "failed")]
    if len(bad) < CODAL_FORMAT_BAD:
        return []
    return [issue("warn", "format",
                  f"{len(bad)} گزارش از {len(rows)} گزارش تازهٔ کدال خوانده نشد یا نیاز به بازبینی "
                  f"دارد؛ شاید قالب گزارش ماهانه عوض شده است.",
                  {"letters": [{"tracing_no": r.tracing_no, "status": r.parse_status,
                                "publish_dt": r.publish_dt, "note": (r.parse_note or "")[:200]}
                               for r in bad]})]


# --- other issue sources -----------------------------------------------------------------

def _stale_issue(f: dict, today: date) -> list[dict]:
    if f["status"] != "stale" or not f["last_date"]:
        return []
    src = f["source"]
    age = (today - to_gregorian(f["last_date"])).days
    thr = THRESHOLD_DAYS[src]
    level = "fail" if age > STALE_FAIL_FACTOR * thr else "warn"
    basis = ("پایان آخرین دورهٔ ثبت‌شده" if src in ("codal", "national") else "آخرین داده")
    return [issue(level, "stale",
                  f"{basis} {NAMES[src]} {f['last_date']} است، {age} روز پیش (آستانه {thr} روز).",
                  {"kind": "data", "last_date": f["last_date"], "age_days": age,
                   "threshold_days": thr})]


def _gap_issues(source: str, rows: list[dict], today: date) -> list[dict]:
    since = prev_ym(current_ym(today), GAP_RECENT_MONTHS - 1)
    hit = {}
    for r in rows:
        if r["source"] != source or not r.get("active", True):
            continue
        recent = [m for m in r["missing"] if m >= since]
        if recent:
            hit[r["key"]] = (r["name_fa"], recent)
    if not hit:
        return []
    names = "، ".join(f"{n} ({len(ms)})" for n, ms in hit.values())
    unit = "ماه کم‌داده" if source == "fx" else "ماه بی‌داده"
    return [issue("warn", "gap", f"در {GAP_RECENT_MONTHS} ماه اخیر {unit} هست: {names}.",
                  {"months": {k: ms for k, (_, ms) in hit.items()}})]


def _codal_issues(backfill: list[dict]) -> list[dict]:
    out = []
    mism = [b for b in backfill if b["identity"] == "mismatch"]
    if mism:
        out.append(issue("fail", "identity",
                         "نام یا نماد شرکت در کدال با فهرست شرکت‌ها نمی‌خواند: "
                         + "، ".join(f"{b['ticker']} («{b['codal_name']}»)" for b in mism) + ".",
                         {"tickers": [b["ticker"] for b in mism]}))
    unk = [b for b in backfill if b["identity"] == "unknown" and b["resolved"]]
    if unk:
        out.append(issue("warn", "identity",
                         "دادهٔ این نمادها به کار می‌رود اما نامشان در کدال تأیید نشده است: "
                         + "، ".join(b["ticker"] for b in unk) + ".",
                         {"tickers": [b["ticker"] for b in unk]}))
    none = [b for b in backfill if b["tracked"] and not b["resolved"]]
    if none:
        out.append(issue("warn", "gap",
                         f"{len(none)} شرکت هنوز هیچ ماه گزارش‌شده‌ای ندارد: "
                         + "، ".join(b["ticker"] for b in none) + ".",
                         {"tickers": [b["ticker"] for b in none]}))
    return out


def _audit_issues(source: str, audit: dict | None) -> list[dict]:
    if not audit:
        return []
    out = []
    for c in audit.get("checks") or []:
        if c.get("source") != source:
            continue
        st = c.get("status")
        detail = {"check": c.get("check"), "run_at": c.get("run_at") or audit.get("run_at"),
                  "counts": c.get("counts") or {}}
        if c.get("check") == "identity" and st != "fail":
            continue  # unknown names: the live identity issues above already say so
        if st in ("warn", "fail"):
            code = AUDIT_CODES.get(c.get("check"), "format")
            out.append(issue(st, code, c.get("message_fa") or "", detail))
        elif st == "skipped" and c.get("reason") in ("refused", "error_status", "not_data"):
            out.append(issue("warn", "run_failed", c.get("message_fa") or "",
                             {**detail, "reason": c.get("reason")}))
    return out


def _codal_cooldown(data_dir: Path | None, now: datetime) -> dict | None:
    if data_dir is None:
        from orechain.core.config import get_settings
        data_dir = get_settings().data_dir
    try:
        state = json.loads((Path(data_dir) / "codal_state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    text = (state or {}).get("cooldown_until")
    try:
        until = _aware(datetime.fromisoformat(text)) if text else None
    except ValueError:
        return None
    if until is None or until <= now:
        return None
    return {"until": iso_z(until), "reason": state.get("cooldown_reason"),
            "started": state.get("cooldown_started")}


def _summary(status: str, f: dict, issues: list[dict]) -> str:
    if status == "empty":
        return "هنوز داده‌ای ثبت نشده است."
    lv = Counter(i["level"] for i in issues)
    head = f"آخرین داده {f['last_date']}" if f.get("last_date") else "بدون تاریخ"
    if not issues:
        return f"{head}؛ مشکلی دیده نشد."
    parts = []
    if lv["fail"]:
        parts.append(f"{lv['fail']} خطا")
    if lv["warn"]:
        parts.append(f"{lv['warn']} هشدار")
    return f"{head}؛ {' و '.join(parts)}."


# --- entry point ------------------------------------------------------------------------

def source_health(session: Session, f: dict, today: date, now: datetime, comp: list[dict],
                  backfill: list[dict], audit: dict | None, cooldown: dict | None) -> dict:
    src = f["source"]
    issues = _stale_issue(f, today)
    runs = _finished_runs(session, COLLECTORS[src]) if src in COLLECTORS else []
    if src in COLLECTORS:
        issues += _run_issues(src, runs, now, cooldown)
    if src == "codal" and cooldown:
        issues.append(issue("warn", "cooldown",
                            f"کدال درخواست‌ها را نپذیرفت؛ تا {cooldown['until']} هیچ درخواستی به "
                            f"کدال فرستاده نمی‌شود.", cooldown))
    if src == "ime":
        issues += _ime_format(runs, today)
    elif src == "fx":
        issues += _fx_format(runs)
    elif src == "codal":
        issues += _codal_format(session) + _codal_issues(backfill)
    issues += _gap_issues(src, comp, today)
    issues += _audit_issues(src, audit)
    issues.sort(key=lambda i: -_RANK[i["level"]])
    status = "empty" if f["status"] == "empty" else _worst(i["level"] for i in issues)
    ok_runs = [r for r in runs if r.status in ("ok", "empty")]
    out = {"source": src, "name_fa": f["name_fa"], "status": status, "last_date": f["last_date"],
           "last_run": _run_ref(runs[-1]) if runs else None,
           "last_success": _run_ref(ok_runs[-1]) if ok_runs else None,
           "summary_fa": _summary(status, f, issues), "issues": issues,
           "threshold_days": THRESHOLD_DAYS[src]}
    return out


def quality(session: Session, today: date | None = None, now: datetime | None = None,
            data_dir: Path | None = None) -> dict:
    from orechain.audit import load_latest
    from orechain.audit.codal import company_identity
    now = now or _now()
    today = today or tehran_today(now)
    fresh = freshness(session, today)
    comp = completeness(session, today)
    backfill = codal_backfill(session, today, company_identity(session, 1))
    audit = load_latest(data_dir)
    cooldown = _codal_cooldown(data_dir, now)
    sources = [source_health(session, f, today, now, comp, backfill, audit, cooldown)
               for f in fresh]
    overall = _worst("fail" if s["status"] == "empty" and s["source"] in COLLECTED
                     else ("ok" if s["status"] == "empty" else s["status"]) for s in sources)
    return {"generated_at": iso_z(now), "overall": overall, "today": jdate_str(today),
            "sources": sources, "completeness": comp, "codal_backfill": backfill,
            "audit": audit}


__all__ = ["quality", "completeness", "ime_completeness", "codal_completeness",
           "fx_completeness", "fx_days", "weekday_patterns", "codal_backfill", "source_health",
           "issue", "tehran_today", "ORDER"]
