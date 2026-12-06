"""Free-market USD and NIMA rates from TGJU (unofficial JSON endpoint, no key).

    GET https://api.tgju.org/v1/market/indicator/summary-table-data/<slug>?start=S&length=N
    -> {"recordsTotal": 4021, "data": [[c0, c1, c2, c3, change_html, pct_html, "2026/12/05", "1405/09/14"], ...]}

Rows are newest first, values in rial with thousands separators.

Column order (verified on the full history, Dec 2026): ``c0=open, c1=low, c2=high, c3=close``.
On every row where the four differ, ``c1 <= min(c0, c3)`` and ``c2 >= max(c0, c3)``, and the
change column equals ``c3`` minus the previous row's ``c3`` -- so c3 is the close.
``check_column_order`` re-tests this on every fetch and the run prints the result.

Series: ``price_dollar_rl`` -> ``fx_rate.kind='free'``, ``nima_sell_usd`` -> ``kind='nima'``.
Upsert key: (gdate, kind). Rows with an unparseable date or close are skipped; prices that
are zero/negative are stored as NULL, never as 0.
"""
from __future__ import annotations

import argparse
import sys
import time
from dataclasses import dataclass
from datetime import UTC, date, datetime

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from orechain.core.db import session_scope
from orechain.core.jalali import jdate_str, jym
from orechain.core.rawstore import save_raw
from orechain.core.textnorm import to_number
from orechain.models import CollectorRun, FxRate

BASE_URL = "https://api.tgju.org/v1/market/indicator/summary-table-data/"
SERIES = {"free": "price_dollar_rl", "nima": "nima_sell_usd"}
COLLECTOR = "fx_tgju"
USER_AGENT = "orechain-monitor/0.1"
RECENT_LENGTH = 60      # rows per series without --full (~2-3 months of trading days)
PAGE_LENGTH = 5000      # the endpoint returns the whole history (~4000 rows) in one page
MIN_INTERVAL_S = 1.0
RETRIES = 4


class SourceRefused(RuntimeError):
    """The source answered with 401/403/451 -- stop, do not try to work around it."""


# --- HTTP (private to this module) -------------------------------------------

class _Http:
    def __init__(self) -> None:
        self.client = httpx.Client(
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            timeout=httpx.Timeout(60.0), follow_redirects=True)
        self._last = 0.0

    def get(self, url: str, params: dict) -> httpx.Response:
        delay = 2.0
        for attempt in range(1, RETRIES + 1):
            wait = MIN_INTERVAL_S - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            try:
                resp = self.client.get(url, params=params)
            except httpx.HTTPError as exc:
                err: str = f"{type(exc).__name__}: {exc}"
            else:
                if resp.status_code in (401, 403, 451):
                    raise SourceRefused(f"HTTP {resp.status_code} from {url}")
                if resp.status_code == 200:
                    return resp
                err = f"HTTP {resp.status_code}"
            if attempt == RETRIES:
                raise RuntimeError(f"{url}: {err} after {RETRIES} attempts")
            time.sleep(delay)
            delay *= 2
        raise AssertionError("unreachable")

    def close(self) -> None:
        self.client.close()


# --- parsing -------------------------------------------------------------------

@dataclass(frozen=True)
class FxRow:
    gdate: date
    jdate: str
    open: float | None
    low: float | None
    high: float | None
    close: float


def _price(text) -> float | None:
    try:
        v = to_number(text)
    except ValueError:
        return None
    return v if v is not None and v > 0 else None


def _gdate(text) -> date | None:
    try:
        y, m, d = (int(p) for p in str(text).strip().replace("-", "/").split("/"))
        return date(y, m, d)
    except (ValueError, TypeError):
        return None


def parse_rows(data: list) -> tuple[list[FxRow], int]:
    """TGJU ``data`` array -> (rows, skipped). Columns: open, low, high, close, ..., gdate, jdate.

    ``jdate`` is computed from the Gregorian date (the source's Jalali column agrees with it).
    Duplicate dates keep the first (newest-listed) row.
    """
    out: dict[date, FxRow] = {}
    skipped = 0
    for raw in data:
        if not isinstance(raw, (list, tuple)) or len(raw) < 7:
            skipped += 1
            continue
        g = _gdate(raw[6])
        close = _price(raw[3])
        if g is None or close is None:
            skipped += 1
            continue
        if g in out:
            continue
        out[g] = FxRow(gdate=g, jdate=jdate_str(g), open=_price(raw[0]), low=_price(raw[1]),
                       high=_price(raw[2]), close=close)
    return sorted(out.values(), key=lambda r: r.gdate), skipped


def check_column_order(rows: list[FxRow]) -> dict[str, int]:
    """Count rows consistent with (open, low, high, close) among rows where values differ."""
    varied = consistent = 0
    for r in rows:
        if None in (r.open, r.low, r.high):
            continue
        if len({r.open, r.low, r.high, r.close}) == 1:
            continue
        varied += 1
        if r.low <= min(r.open, r.close) and r.high >= max(r.open, r.close):
            consistent += 1
    return {"varied": varied, "consistent": consistent}


# --- storage -------------------------------------------------------------------

def upsert_rates(session: Session, kind: str, rows: list[FxRow]) -> dict[str, int]:
    existing = {r.gdate: r for r in session.scalars(select(FxRate).where(FxRate.kind == kind))}
    stats = {"inserted": 0, "updated": 0, "unchanged": 0}
    for row in rows:
        jy, jm = jym(row.gdate)
        values = {"jdate": row.jdate, "jyear": jy, "jmonth": jm, "open": row.open,
                  "high": row.high, "low": row.low, "close": row.close}
        obj = existing.get(row.gdate)
        if obj is None:
            session.add(FxRate(gdate=row.gdate, kind=kind, **values))
            stats["inserted"] += 1
            continue
        changed = False
        for k, v in values.items():
            if getattr(obj, k) != v:
                setattr(obj, k, v)
                changed = True
        stats["updated" if changed else "unchanged"] += 1
    session.flush()
    return stats


# --- fetch ----------------------------------------------------------------------

def fetch_series(http: _Http, slug: str, full: bool) -> list[tuple[str, bytes, list]]:
    """Return [(natural_key, raw_bytes, data_rows)] pages for one series."""
    url = BASE_URL + slug
    if not full:
        resp = http.get(url, {"length": RECENT_LENGTH})
        return [(f"{slug}?length={RECENT_LENGTH}", resp.content, resp.json().get("data") or [])]
    pages, start, seen = [], 0, 0
    while True:
        resp = http.get(url, {"start": start, "length": PAGE_LENGTH})
        doc = resp.json()
        data = doc.get("data") or []
        pages.append((f"{slug}?start={start}&length={PAGE_LENGTH}", resp.content, data))
        seen += len(data)
        total = int(doc.get("recordsTotal") or 0)
        if not data or seen >= total or len(data) < PAGE_LENGTH:
            return pages
        start += len(data)


def _collect_one(http: _Http, kind: str, slug: str, full: bool) -> int:
    window = f"{kind}:{'full' if full else 'recent'}"
    started = datetime.now(UTC)
    with session_scope() as s:
        run = CollectorRun(collector=COLLECTOR, window=window, status="running", rows=0,
                           started_at=started)
        s.add(run)
        s.flush()
        run_id = run.id
    try:
        pages = fetch_series(http, slug, full)
        with session_scope() as s:
            rows: list[FxRow] = []
            skipped = 0
            for key, content, data in pages:
                save_raw(s, "tgju", key, content)
                parsed, sk = parse_rows(data)
                rows.extend(parsed)
                skipped += sk
            rows, _ = _dedupe(rows)
            stats = upsert_rates(s, kind, rows)
            order = check_column_order(rows)
            run = s.get(CollectorRun, run_id)
            run.status = "ok" if rows else "empty"
            run.rows = len(rows)
            run.error = None if rows else "no parseable rows"
            run.finished_at = datetime.now(UTC)
        first = rows[0].jdate if rows else "-"
        last = rows[-1].jdate if rows else "-"
        print(f"{kind} ({slug}): {len(rows)} rows {first}..{last}, skipped {skipped}, "
              f"inserted {stats['inserted']}, updated {stats['updated']}, "
              f"unchanged {stats['unchanged']}; column check (open,low,high,close): "
              f"{order['consistent']}/{order['varied']} varied rows consistent")
        return 0 if rows else 1
    except SourceRefused:
        _fail(run_id, "refused: " + str(sys.exc_info()[1]))
        raise
    except Exception as exc:  # record and move on to the next series
        _fail(run_id, f"{type(exc).__name__}: {exc}")
        print(f"{kind} ({slug}): FAILED {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


def _dedupe(rows: list[FxRow]) -> tuple[list[FxRow], int]:
    out: dict[date, FxRow] = {}
    for r in rows:
        out.setdefault(r.gdate, r)
    return sorted(out.values(), key=lambda r: r.gdate), len(rows) - len(out)


def _fail(run_id: int, error: str) -> None:
    with session_scope() as s:
        run = s.get(CollectorRun, run_id)
        run.status = "failed"
        run.error = error[:2000]
        run.finished_at = datetime.now(UTC)


def run(args: argparse.Namespace) -> int:
    full = bool(getattr(args, "full", False))
    http = _Http()
    rc = 0
    try:
        for kind, slug in SERIES.items():
            try:
                rc |= _collect_one(http, kind, slug, full)
            except SourceRefused as exc:
                print(f"TGJU refused the request ({exc}); stopping this source.", file=sys.stderr)
                return 1
    finally:
        http.close()
    return rc


__all__ = ["run", "parse_rows", "check_column_order", "upsert_rates", "FxRow", "SERIES"]
