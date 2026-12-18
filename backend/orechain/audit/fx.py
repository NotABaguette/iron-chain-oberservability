"""TGJU checks: re-fetch of the last 30 days, column order, free-vs-NIMA plausibility.

- ``fx_refetch``: both series (free, NIMA) fetched once each with the collector's recent
  request (``fetch_series(full=False)``, 60 rows); rows of the last ``REFETCH_DAYS`` (30)
  days compared with ``fx_rate``: ``revised`` (another open/low/high/close), ``missed``
  (a day upstream that is not stored) and ``removed`` (a stored day inside the upstream
  range that is no longer there). warn on any difference.
- ``fx_columns``: ``fx_tgju.check_column_order`` on the newest stored page of each
  series: on every row whose four prices differ, low ≤ min(open, close) and
  high ≥ max(open, close). ok when every such row agrees, warn below 100 % or when no
  series has a row to check, fail below ``COLUMNS_FAIL_SHARE`` (95 %) — the columns have
  probably moved. A page whose rows all carry one value (NIMA usually does) cannot be
  checked and does not count against the result.
- ``fx_gap``: free ÷ NIMA − 1 (monthly means, percent) must lie in ``GAP_BAND``
  (−10 % … +120 %). Over 2018–2026 it stayed between −1 % and +70 %; a value outside the
  band means swapped or mislabelled series or a unit slip (toman vs rial gives about
  −90 % or +900 %). warn on any month outside.
"""
from __future__ import annotations

import json
from collections import Counter
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from orechain.audit.base import NetworkStop, fmt, result, same, skipped
from orechain.audit.net import TgjuOnce, fetch_tgju_recent
from orechain.collectors import fx_tgju
from orechain.core.rawstore import load_raw
from orechain.metrics.common import fx_monthly
from orechain.models import FxRate, RawDocument

SOURCE = "fx"
REFETCH_DAYS = 30
COLUMNS_FAIL_SHARE = 0.95
GAP_BAND = (-10.0, 120.0)
KIND_NAMES = {"free": "دلار آزاد", "nima": "دلار نیما"}
_FIELDS = ("open", "low", "high", "close")


def compare_series(session: Session, kind: str, data: list, today: date) -> tuple[Counter, list]:
    rows, _ = fx_tgju.parse_rows(data)
    since = today - timedelta(days=REFETCH_DAYS)
    rows = [r for r in rows if r.gdate >= since]
    c: Counter = Counter(rows=len(rows), revised=0, missed=0, removed=0)
    samples: list[dict] = []
    if not rows:
        return c, samples
    lo, hi = rows[0].gdate, rows[-1].gdate
    stored = {r.gdate: r for r in session.scalars(select(FxRate).where(
        FxRate.kind == kind, FxRate.gdate >= lo, FxRate.gdate <= hi))}
    up = {r.gdate: r for r in rows}
    for g, r in up.items():
        s = stored.get(g)
        if s is None:
            c["missed"] += 1
            samples.append({"kind": kind, "type": "missed", "date": r.jdate, "upstream": r.close})
            continue
        diff = [f for f in _FIELDS if not same(getattr(s, f), getattr(r, f))]
        if diff:
            c["revised"] += 1
            samples.append({"kind": kind, "type": "revised", "date": r.jdate, "fields": diff,
                            "stored": getattr(s, diff[0]), "upstream": getattr(r, diff[0])})
    for g, s in stored.items():
        if g not in up:
            c["removed"] += 1
            samples.append({"kind": kind, "type": "removed", "date": s.jdate, "stored": s.close})
    return c, samples


def check_refetch(session: Session, enabled: bool, today: date, transport=None) -> dict:
    params = {"days": REFETCH_DAYS, "rows_requested": fx_tgju.RECENT_LENGTH,
              "min_interval_s": fx_tgju.MIN_INTERVAL_S, "user_agent": fx_tgju.USER_AGENT}
    if not enabled:
        return skipped(SOURCE, "fx_refetch", "disabled", params=params)
    counts: Counter = Counter(series=0, rows=0, revised=0, missed=0, removed=0)
    samples: list[dict] = []
    http = TgjuOnce(transport)
    stop: NetworkStop | None = None
    try:
        for kind, slug in fx_tgju.SERIES.items():
            try:
                data = fetch_tgju_recent(http, slug)
            except NetworkStop as exc:
                stop = exc
                break
            c, s = compare_series(session, kind, data, today)
            counts["series"] += 1
            counts.update(c)
            samples.extend(s)
    finally:
        http.close()
    counts["requests"] = http.requests
    diffs = counts["revised"] + counts["missed"] + counts["removed"]
    counts["diff_rows"] = diffs
    if stop is not None:
        return skipped(SOURCE, "fx_refetch", stop.kind, stop.reason, dict(counts), samples, params)
    if diffs:
        return result(SOURCE, "fx_refetch", "warn",
                      f"بازگیری {REFETCH_DAYS} روز اخیر از TGJU: {counts['revised']} روز با نرخ "
                      f"دیگر، {counts['missed']} روز ذخیره‌نشده و {counts['removed']} روز حذف‌شده "
                      f"در منبع. داده ذخیره‌شده تغییر داده نشد.", dict(counts), samples, params)
    return result(SOURCE, "fx_refetch", "ok",
                  f"{fmt(counts['rows'])} نرخ روزانهٔ {REFETCH_DAYS} روز اخیر (آزاد و نیما) با "
                  f"داده ذخیره‌شده یکسان است.", dict(counts), samples, params)


def newest_pages(session: Session) -> dict[str, RawDocument]:
    out: dict[str, RawDocument] = {}
    q = select(RawDocument).where(RawDocument.source == "tgju").order_by(
        RawDocument.fetched_at.desc(), RawDocument.id.desc())
    for doc in session.scalars(q):
        for kind, slug in fx_tgju.SERIES.items():
            if kind not in out and doc.natural_key.split("?", 1)[0] == slug:
                out[kind] = doc
    return out


def check_columns(session: Session) -> dict:
    params = {"fail_below_share": COLUMNS_FAIL_SHARE, "order": "open, low, high, close"}
    pages = newest_pages(session)
    if not pages:
        return skipped(SOURCE, "fx_columns", "no_window", params=params)
    counts: dict = {}
    samples = []
    statuses = []
    for kind in fx_tgju.SERIES:
        doc = pages.get(kind)
        if doc is None:
            continue
        try:
            data = json.loads(load_raw(doc)).get("data") or []
            rows, skipped_rows = fx_tgju.parse_rows(data)
        except Exception as exc:  # unreadable page: that is itself a format problem
            statuses.append("fail")
            samples.append({"kind": kind, "page": doc.natural_key, "error": str(exc)[:200]})
            continue
        order = fx_tgju.check_column_order(rows)
        share = order["consistent"] / order["varied"] if order["varied"] else None
        counts[f"{kind}_rows"] = len(rows)
        counts[f"{kind}_varied"] = order["varied"]
        counts[f"{kind}_consistent"] = order["consistent"]
        samples.append({"kind": kind, "page": doc.natural_key,
                        "fetched_at": doc.fetched_at.isoformat() if doc.fetched_at else None,
                        "rows": len(rows), "skipped": skipped_rows, **order})
        if share is None:
            # NIMA is usually published as one value a day (open = low = high = close):
            # nothing to verify on that page, which is not a problem by itself.
            statuses.append("na")
        elif share < COLUMNS_FAIL_SHARE:
            statuses.append("fail")
        elif share < 1:
            statuses.append("warn")
        else:
            statuses.append("ok")
    if "fail" in statuses:
        status = "fail"
    elif "warn" in statuses or not any(x == "ok" for x in statuses):
        status = "warn"  # no series could be verified at all
    else:
        status = "ok"
    detail = "، ".join(
        f"{KIND_NAMES[s['kind']]} " + (f"{s['consistent']}/{s['varied']}" if s.get("varied")
                                       else "تک‌نرخی، قابل بررسی نیست")
        for s in samples)
    msg = {"ok": "ترتیب ستون‌ها در آخرین صفحهٔ TGJU همان (باز، کمینه، بیشینه، پایانی) است",
           "warn": "ترتیب ستون‌ها در آخرین صفحهٔ TGJU کاملاً تأیید نشد",
           "fail": "ترتیب ستون‌ها در آخرین صفحهٔ TGJU به هم خورده است؛ شاید قالب منبع تغییر کرده"}
    return result(SOURCE, "fx_columns", status, f"{msg[status]} ({detail}).", counts, samples,
                  params)


def gap_months(session: Session) -> list[dict]:
    free, nima = fx_monthly(session, "free"), fx_monthly(session, "nima")
    out = []
    for m in sorted(nima):
        if m in free and nima[m]:
            out.append({"ym": m, "free": round(free[m]), "nima": round(nima[m]),
                        "gap_pct": round((free[m] / nima[m] - 1) * 100, 2)})
    return out


def check_gap(session: Session) -> dict:
    lo, hi = GAP_BAND
    params = {"band_pct": [lo, hi]}
    rows = gap_months(session)
    out = [r for r in rows if not lo <= r["gap_pct"] <= hi]
    gaps = [r["gap_pct"] for r in rows]
    counts = {"months": len(rows), "outside": len(out),
              "min_pct": min(gaps) if gaps else None, "max_pct": max(gaps) if gaps else None}
    if not rows:
        return result(SOURCE, "fx_gap", "ok", "ماهی با هر دو نرخ آزاد و نیما نیست.", counts,
                      params=params)
    if out:
        months = "، ".join(r["ym"] for r in out[-8:])
        return result(SOURCE, "fx_gap", "warn",
                      f"فاصلهٔ دلار آزاد و نیما در {len(out)} ماه بیرون از بازهٔ {lo:g}٪ تا {hi:g}٪ "
                      f"است ({months})؛ شاید دو سری جابه‌جا یا واحد (تومان/ریال) اشتباه است.",
                      counts, sorted(out, key=lambda r: r["ym"], reverse=True), params)
    return result(SOURCE, "fx_gap", "ok",
                  f"فاصلهٔ ماهانهٔ دلار آزاد و نیما در {len(rows)} ماه بین {counts['min_pct']}٪ و "
                  f"{counts['max_pct']}٪ بوده و درون بازهٔ پذیرفتنی ({lo:g}٪ تا {hi:g}٪) است.",
                  counts, sorted(rows, key=lambda r: abs(r["gap_pct"]), reverse=True), params)


__all__ = ["check_refetch", "check_columns", "check_gap", "compare_series", "gap_months",
           "newest_pages"]
