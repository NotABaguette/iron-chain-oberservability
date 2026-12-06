"""Fetch Codal monthly-report pages and store them raw — staying under Codal's limit by design.

A letter's ``Url`` (``/Reports/Decision.aspx?LetterSerial=…``) redirects to the
report page (``/Reports/MonthlyActivity.aspx?…``). The page is saved as-is in the
raw store (source ``codal``, key ``letter/<tracing_no>``), the letter gets
``raw_document_id`` and ``parse_status='pending'``.

Politeness (environment, defaults in brackets):
    ORECHAIN_CODAL_MIN_INTERVAL          seconds between report-page fetches [12], plus
                                         up to 25 % random jitter
    ORECHAIN_CODAL_MAX_REPORTS_PER_RUN   report pages per run [30]
    ORECHAIN_CODAL_COOLDOWN_HOURS        pause after a refusal [24]
Search calls are at least ``SEARCH_INTERVAL`` (5 s) apart.

Refusal: a captcha page, ``IsAttacker: true`` or repeated HTTP 429 (or a 403)
raises ``CodalBlocked``; the run stops at once, a ``collector_run`` is recorded as
``failed`` with an error starting ``captcha`` or ``rate_limited``, and a cool-down
is written to ``<data_dir>/codal_state.json``. Every later run that starts inside
the cool-down exits before sending a single request. There is deliberately no way
to override the cool-down, and nothing ever tries to get past a captcha.

Codal's own error pages («خطای ناشناخته…») are never stored; the letter is marked
for a later retry and tried at most once per run, after fresh letters.
"""
from __future__ import annotations

import json
import logging
import os
import random
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from orechain.models import CodalLetter, CollectorRun, Company

log = logging.getLogger(__name__)

USER_AGENT = "orechain-monitor/0.1"
SEARCH_URL = "https://search.codal.ir/api/search/v2/q"
REPORT_BASE = "https://www.codal.ir"
RAW_SOURCE = "codal"
SEARCH_INTERVAL = 5.0       # seconds between search calls (minimum)
JITTER = 0.25               # up to +25 % random extra wait
MAX_TRIES = 3               # network errors / 5xx only
BACKOFF_START = 30.0        # seconds, doubled per retry
MAX_429 = 2                 # second 429 in a run => rate_limited
MAX_FAILED_LETTERS = 5      # this many letters failing in a row => stop the run
PRIORITY_TICKER = "فخوز"
ERROR_PAGE_NOTE = "Codal error page; fetch again later"


# --- configuration and state ---------------------------------------------

@dataclass(frozen=True)
class CodalConfig:
    min_interval: float = 12.0
    max_reports_per_run: int = 30
    cooldown_hours: float = 24.0
    search_interval: float = SEARCH_INTERVAL


def load_config() -> CodalConfig:
    env = os.environ.get
    return CodalConfig(
        min_interval=max(float(env("ORECHAIN_CODAL_MIN_INTERVAL") or 12), 0.0),
        max_reports_per_run=max(int(env("ORECHAIN_CODAL_MAX_REPORTS_PER_RUN") or 30), 0),
        cooldown_hours=max(float(env("ORECHAIN_CODAL_COOLDOWN_HOURS") or 24), 0.0),
    )


def state_path() -> Path:
    from orechain.core.config import get_settings
    return get_settings().data_dir / "codal_state.json"


def load_state() -> dict:
    p = state_path()
    if not p.is_file():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        log.warning("unreadable %s; treating as empty", p)
        return {}


def save_state(state: dict) -> None:
    p = state_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)


def cooldown_until(now: datetime | None = None) -> datetime | None:
    """End of the active cool-down, or None when there is none."""
    text = load_state().get("cooldown_until")
    if not text:
        return None
    try:
        until = datetime.fromisoformat(text)
    except ValueError:
        return None
    return until if until > (now or datetime.now(UTC)) else None


def enter_cooldown(reason: str, hours: float | None = None) -> datetime:
    hours = load_config().cooldown_hours if hours is None else hours
    until = datetime.now(UTC) + timedelta(hours=hours)
    state = load_state()
    state["cooldown_until"] = until.isoformat()
    state["cooldown_reason"] = reason[:500]
    state["cooldown_started"] = datetime.now(UTC).isoformat()
    save_state(state)
    log.error("Codal refused the client; cool-down until %s: %s", until.isoformat(), reason)
    return until


def is_fully_listed(ticker: str) -> bool:
    return bool(load_state().get("fully_listed", {}).get(ticker))


def mark_fully_listed(ticker: str) -> None:
    state = load_state()
    state.setdefault("fully_listed", {})[ticker] = datetime.now(UTC).isoformat()
    save_state(state)


# --- errors ----------------------------------------------------------------

class CodalBlocked(RuntimeError):
    """Codal refused the client. ``kind`` is ``captcha`` or ``rate_limited``."""

    def __init__(self, kind: str, detail: str):
        super().__init__(f"{kind}: {detail}")
        self.kind = kind


class CodalErrorPage(RuntimeError):
    """Codal answered with its generic error page (server-side failure)."""


_ERROR_MARKERS = ("خطای ناشناخته", "عملیات با اشکال مواجه گردید")


def is_error_page(html: str) -> bool:
    """Codal's server-side failure pages (no data; worth fetching again later)."""
    from orechain.parsers.codal.detect import extract_datasource
    return any(m in html for m in _ERROR_MARKERS) and extract_datasource(html) is None


def is_captcha_page(resp: httpx.Response) -> bool:
    if "captcha" in str(resp.url).lower():
        return True
    if "html" not in resp.headers.get("content-type", ""):
        return False
    text = resp.text
    if "var datasource" in text:
        return False
    low = text[:300_000].lower()
    return "captcha" in low or "کد امنیتی" in text


# --- client ------------------------------------------------------------------

class CodalClient:
    """Plain, paced HTTP client for codal.ir (private to the Codal collectors)."""

    def __init__(self, config: CodalConfig | None = None, *,
                 transport: httpx.BaseTransport | None = None,
                 sleep: Callable[[float], None] = time.sleep, timeout: float = 90.0):
        self.cfg = config or load_config()
        self.sleep = sleep
        self._last: dict[str, float] = {}
        self.count_429 = 0
        self.requests = 0
        self.reports = 0
        self._http = httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=timeout,
                                  follow_redirects=True, transport=transport)

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> CodalClient:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _wait(self, kind: str) -> None:
        base = self.cfg.search_interval if kind == "search" else self.cfg.min_interval
        last = self._last.get(kind)
        if last is None:
            return
        target = last + base * (1 + random.uniform(0, JITTER))
        delay = target - time.monotonic()
        if delay > 0:
            self.sleep(delay)

    def get(self, url: str, kind: str, params: dict | None = None) -> httpx.Response:
        backoff = BACKOFF_START
        last_error = ""
        for attempt in range(1, MAX_TRIES + 1):
            self._wait(kind)
            try:
                resp = self._http.get(url, params=params)
            except httpx.HTTPError as exc:
                last_error, resp = f"{type(exc).__name__}: {exc}", None
            finally:
                self._last[kind] = time.monotonic()
                self.requests += 1
            if resp is not None:
                if resp.status_code == 429:
                    self.count_429 += 1
                    if self.count_429 >= MAX_429:
                        raise CodalBlocked("rate_limited",
                                           f"HTTP 429 x{self.count_429} at {resp.url}")
                    last_error = "HTTP 429"
                    backoff = max(backoff, 120.0)
                elif resp.status_code == 403:
                    raise CodalBlocked("rate_limited", f"HTTP 403 at {resp.url}")
                elif resp.status_code >= 500:
                    last_error = f"HTTP {resp.status_code}"
                else:
                    resp.raise_for_status()
                    if is_captcha_page(resp):
                        raise CodalBlocked("captcha", f"captcha page at {resp.url}")
                    if "/error.aspx" in resp.url.path.lower() or (
                            "html" in resp.headers.get("content-type", "")
                            and is_error_page(resp.text)):
                        raise CodalErrorPage(f"Codal error page for {url}")
                    return resp
            log.warning("codal request failed (%s), try %d/%d: %s", last_error, attempt,
                        MAX_TRIES, url)
            if attempt < MAX_TRIES:
                self.sleep(backoff)
                backoff *= 2
        raise RuntimeError(f"giving up after {MAX_TRIES} tries: {last_error} at {url}")

    def search_page(self, ticker: str, page: int) -> dict:
        resp = self.get(SEARCH_URL, "search", params={
            "Symbol": ticker, "LetterCode": "ن-۳۰", "PageNumber": page, "search": "true"})
        data = resp.json()
        if data.get("IsAttacker"):
            raise CodalBlocked("captcha", f"search answered IsAttacker=true "
                                          f"(ticker {ticker}, page {page})")
        return data

    def report_page(self, path: str) -> httpx.Response:
        self.reports += 1
        return self.get(REPORT_BASE + path, "report")


# --- run log -----------------------------------------------------------------

def _run_start(session: Session, collector: str, window: str | None) -> CollectorRun:
    run = CollectorRun(collector=collector, window=window, status="running", rows=0,
                       started_at=datetime.now(UTC))
    session.add(run)
    session.commit()
    return run


def _run_finish(session: Session, run: CollectorRun, status: str, rows: int,
                error: str | None = None) -> None:
    run.status, run.rows, run.error = status, rows, error
    run.finished_at = datetime.now(UTC)
    session.commit()


def record_block(session: Session, run: CollectorRun, rows: int, exc: CodalBlocked) -> datetime:
    """Close ``run`` as failed with ``captcha…``/``rate_limited…`` and start the cool-down."""
    session.rollback()
    until = enter_cooldown(str(exc))
    _run_finish(session, run, "failed", rows, f"{exc} (cool-down until {until.isoformat()})")
    return until


# --- queue -------------------------------------------------------------------

def _is_error_retry(letter: CodalLetter) -> bool:
    note = letter.parse_note or ""
    return letter.parse_status == "failed" and (
        note.startswith(ERROR_PAGE_NOTE) or note.startswith("stored page is Codal's error page"))


def build_queue(session: Session, ticker: str | None = None) -> list[CodalLetter]:
    """Letters without a stored page, most valuable first.

    Fresh letters before earlier Codal-error ones; within each: فخوز first, canonical
    before superseded, newest period first, newest publish first.
    """
    q = (select(CodalLetter, Company.ticker).join(Company, Company.id == CodalLetter.company_id)
         .where(CodalLetter.raw_document_id.is_(None), CodalLetter.parse_status != "deferred",
                CodalLetter.url.is_not(None)))
    if ticker:
        q = q.where(Company.ticker == ticker)
    rows = session.execute(q).all()

    def key(row):
        lt, t = row
        return (_is_error_retry(lt), t != PRIORITY_TICKER, lt.superseded_by is not None,
                -((lt.jyear or 0) * 100 + (lt.jmonth or 0)), _neg(lt.publish_dt),
                -lt.tracing_no)
    return [lt for lt, _ in sorted(rows, key=key)]


def _neg(text: str | None) -> tuple:
    return tuple(-ord(ch) for ch in (text or ""))


def queued_per_ticker(session: Session) -> dict[str, int]:
    rows = session.execute(
        select(Company.ticker).join(CodalLetter, CodalLetter.company_id == Company.id)
        .where(CodalLetter.raw_document_id.is_(None), CodalLetter.parse_status != "deferred",
               CodalLetter.url.is_not(None))).scalars().all()
    return dict(Counter(rows))


# --- report fetching -----------------------------------------------------------

def fetch_letter(session: Session, client: CodalClient, letter: CodalLetter) -> bool:
    """Fetch one letter's report page, save it raw, mark pending. Commits.

    Returns False (letter marked for a later retry) on a Codal error page.
    """
    from orechain.core.rawstore import save_raw
    try:
        resp = client.report_page(letter.url)
    except CodalErrorPage:
        letter.parse_status = "failed"
        letter.parse_note = ERROR_PAGE_NOTE
        session.commit()
        return False
    doc = save_raw(session, RAW_SOURCE, f"letter/{letter.tracing_no}", resp.content)
    letter.raw_document_id = doc.id
    letter.parse_status = "pending"
    letter.parse_note = None
    session.commit()
    return True


@dataclass
class FetchResult:
    fetched: int = 0
    error_pages: int = 0
    remaining: int = 0
    stopped: str | None = None   # "cap" | "errors" | None


def fetch_queue(session: Session, client: CodalClient, ticker: str | None = None,
                cap: int | None = None) -> FetchResult:
    """Fetch report pages from the queue, at most ``cap`` pages (config default).

    Raises ``CodalBlocked`` after recording the run and the cool-down.
    """
    cap = client.cfg.max_reports_per_run if cap is None else cap
    queue = build_queue(session, ticker)
    res = FetchResult(remaining=len(queue))
    if not queue:
        return res
    run = _run_start(session, "codal_report", ticker or "all")
    streak = 0
    failed: list[str] = []
    try:
        for i, letter in enumerate(queue):
            if client.reports >= cap:
                res.stopped = "cap"
                break
            try:
                ok = fetch_letter(session, client, letter)
            except CodalBlocked:
                raise
            except Exception as exc:  # one letter failing after retries is skipped
                session.rollback()
                ok = False
                failed.append(f"{letter.tracing_no}: {exc}")
                log.warning("letter %s not fetched: %s", letter.tracing_no, exc)
            if ok:
                res.fetched += 1
                streak = 0
                log.info("fetched letter %s (%s)", letter.tracing_no, letter.period_end)
            else:
                res.error_pages += 1
                streak += 1
                if streak >= MAX_FAILED_LETTERS:
                    res.stopped = "errors"
                    break
    except CodalBlocked as exc:
        res.remaining = len(build_queue(session, ticker))
        record_block(session, run, res.fetched, exc)
        raise
    res.remaining = len(build_queue(session, ticker))
    note = f"{res.fetched} fetched, {res.error_pages} not fetched, {res.remaining} remain queued"
    if res.stopped == "cap":
        note = f"per-run cap {cap} reached; " + note
    elif res.stopped == "errors":
        note = f"stopped after {streak} failures in a row; " + note
    if failed:
        note += "; " + "; ".join(failed[:10])
    status = "failed" if res.stopped == "errors" else ("ok" if res.fetched else "empty")
    _run_finish(session, run, status, res.fetched, note)
    return res


# --- status for the API / scheduler ------------------------------------------------

def status(session: Session) -> dict:
    """Cool-down, queue per ticker and the last run of each Codal collector."""
    state = load_state()
    until = cooldown_until()
    last_runs = {}
    for name in ("codal_search", "codal_report", "codal_parse"):
        r = session.scalar(select(CollectorRun).where(CollectorRun.collector == name)
                           .order_by(CollectorRun.started_at.desc(), CollectorRun.id.desc())
                           .limit(1))
        if r is not None:
            last_runs[name] = {"status": r.status, "window": r.window, "rows": r.rows,
                               "error": r.error,
                               "started_at": r.started_at.isoformat() if r.started_at else None,
                               "finished_at": r.finished_at.isoformat() if r.finished_at else None}
    cfg = load_config()
    return {
        "cooldown_until": until.isoformat() if until else None,
        "cooldown_reason": state.get("cooldown_reason") if until else None,
        "queued": queued_per_ticker(session),
        "fully_listed": sorted(state.get("fully_listed", {})),
        "last_runs": last_runs,
        "config": {"min_interval": cfg.min_interval, "max_reports_per_run": cfg.max_reports_per_run,
                   "cooldown_hours": cfg.cooldown_hours, "search_interval": cfg.search_interval},
    }
