"""Re-collect jobs: request files in ``<data>/jobs/``, run by the scheduler process.

``POST /api/admin/data/recollect`` and ``python -m orechain data recollect`` only write a
request file ``<data>/jobs/<id>.json`` (status ``queued``). The scheduler process picks the
oldest due job at the end of each tick and works on it for at most
``ORECHAIN_JOBS_SLICE_SECONDS`` (300), saving its progress in the same file, so the regular
jobs keep their slots; the next tick continues it. ``python -m orechain data jobs --run``
does the same in the foreground (it takes the scheduler lock, so the two never overlap).

What a job runs (the existing collectors and their rules: User-Agent
``orechain-monitor/0.1``, at least 1 s between requests, no retry around a refusal):

- ``ime``: Jalali month windows from ``from`` (default 1387/01) to today, newest first, for
  the collector's groups (steel 1-1, iron ore 1-49, sponge iron 1-97), each window fetched
  again (``--force``) through ``collectors.ime.process_window``. One request per window; a
  failed or too large month is split into weeks once, as the collector does.
- ``codal``: rounds of the Codal backfill: the first round lists every tracked company's
  letters (from ``from``, default all), then each round fetches at most
  ``ORECHAIN_CODAL_MAX_REPORTS_PER_RUN`` (30) report pages and parses them. Between rounds
  the job waits ``ORECHAIN_JOBS_CODAL_ROUND_HOURS`` (12) hours (``next_try_at``); inside a
  Codal cool-down it sends nothing and waits for its end.
- ``fx``: the whole TGJU history of the free and NIMA dollar (days before ``from`` are
  not stored).
- ``global``: World Bank, FRED and ECB, whole history (``globaldata.collectors``).

A 401/403/429/451 or an answer that is not data stops the job (status ``stopped``, the
reason in ``message``); nothing is retried. ``cancel`` writes ``<id>.cancel``; a running job
stops after its current request, a queued one never starts. Status: ``queued``,
``running``, ``done``, ``stopped`` (refused, not data, or cancelled), ``failed`` (an error
of this program; see the scheduler log).
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import time
import traceback
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path

import httpx

from orechain.core import clock
from orechain.core.jalali import format_jdate, format_ym, iter_windows, parse_ym, to_gregorian
from orechain.dataadmin import NAMES_FA, RECOLLECT_SOURCES, DataAdminError

log = logging.getLogger("orechain.dataadmin.jobs")

STATUSES = ("queued", "running", "done", "stopped", "failed")
ACTIVE = ("queued", "running")
LIST_LIMIT = 20
KEEP_FINISHED = 200
USER_AGENT = "orechain-monitor/0.1"
REFUSAL_CODES = (401, 403, 429, 451)
MIN_INTERVAL_S = 1.0
DEFAULT_FROM = {"ime": "1387/01", "codal": None, "fx": None, "global": None}
UNITS = {"ime": "window", "codal": "letter", "fx": "series", "global": "source"}
CANCEL_MESSAGE = "به درخواست کاربر متوقف شد (درخواست در جریان تمام می‌شود)."


class JobStop(Exception):
    """Stop the job: refusal, not-data answer or cancel. ``str(exc)`` goes to ``message``."""


# --- files ------------------------------------------------------------------------------

def jobs_dir(data_dir: Path | None = None) -> Path:
    if data_dir is None:
        from orechain.core.config import get_settings
        data_dir = get_settings().data_dir
    return Path(data_dir) / "jobs"


def _path(job_id: str, data_dir: Path | None = None) -> Path:
    if not job_id or "/" in job_id or "\\" in job_id or job_id.startswith("."):
        raise DataAdminError("شناسهٔ کار نامعتبر است.", 404)
    return jobs_dir(data_dir) / f"{job_id}.json"


def _cancel_path(job_id: str, data_dir: Path | None = None) -> Path:
    return _path(job_id, data_dir).with_suffix(".cancel")


def _write(job: dict, data_dir: Path | None = None) -> None:
    p = _path(job["id"], data_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, p)


def _read(p: Path) -> dict | None:
    try:
        job = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return job if isinstance(job, dict) and job.get("id") else None


def cancelled(job_id: str, data_dir: Path | None = None) -> bool:
    return _cancel_path(job_id, data_dir).is_file()


def effective(job: dict, data_dir: Path | None = None) -> dict:
    """The job as the API shows it: internal keys dropped, a pending cancel shown as stopped."""
    out = {k: v for k, v in job.items() if not k.startswith("_")}
    if out.get("status") in ACTIVE and cancelled(job["id"], data_dir):
        out["status"] = "stopped"
        out["message"] = CANCEL_MESSAGE
        out["next_try_at"] = None
    return out


def _all(data_dir: Path | None = None) -> list[dict]:
    d = jobs_dir(data_dir)
    if not d.is_dir():
        return []
    jobs = [j for j in (_read(p) for p in d.glob("*.json")) if j]
    jobs.sort(key=lambda j: (j.get("requested_at") or "", j.get("_seq") or 0, j["id"]),
              reverse=True)
    return jobs


def list_jobs(limit: int = LIST_LIMIT, data_dir: Path | None = None) -> list[dict]:
    """Newest first."""
    return [effective(j, data_dir) for j in _all(data_dir)[:limit]]


def get(job_id: str, data_dir: Path | None = None) -> dict:
    job = _read(_path(job_id, data_dir))
    if job is None:
        raise DataAdminError(f"کاری با شناسهٔ «{job_id}» وجود ندارد.", 404)
    return job


def active(source: str | None = None, data_dir: Path | None = None) -> dict | None:
    """The queued or running (not cancelled) job of ``source`` (any source for None)."""
    for job in _all(data_dir):
        if job.get("status") in ACTIVE and (source is None or job.get("source") == source) \
                and not cancelled(job["id"], data_dir):
            return effective(job, data_dir)
    return None


def _stamp(now: datetime) -> str:
    return clock.tehran(now).strftime("%Y%m%d-%H%M%S")


def queue(source: str, from_ym: str | None, user: str, data_dir: Path | None = None) -> dict:
    """Write a request file; 409 while a job of that source is queued or running."""
    if source not in RECOLLECT_SOURCES:
        raise DataAdminError(f"جمع‌آوری دوباره برای «{source}» ممکن نیست؛ مقدارهای مجاز: "
                             f"{', '.join(RECOLLECT_SOURCES)}.")
    if from_ym is not None and str(from_ym).strip():
        try:
            from_ym = format_ym(*parse_ym(str(from_ym)))
        except ValueError:
            raise DataAdminError(f"ماه شروع نامعتبر است: «{from_ym}» (قالب درست: 1400/01)."
                                 ) from None
        if to_gregorian(f"{from_ym}/01") > clock.tehran_date():
            raise DataAdminError("ماه شروع نباید بعد از امروز باشد.")
    else:
        from_ym = DEFAULT_FROM[source]
    running = active(source, data_dir)
    if running is not None:
        raise DataAdminError(f"برای {NAMES_FA[source]} کار «{running['id']}» در صف یا در حال "
                             f"اجراست؛ صبر کنید یا آن را لغو کنید.", 409)
    now = clock.now()
    base = f"{source}-{_stamp(now)}"
    job_id, n = base, 1
    while _path(job_id, data_dir).exists():
        n += 1
        job_id = f"{base}-{n}"
    job = {"id": job_id, "source": source, "from": from_ym, "status": "queued",
           "progress": {"done": 0, "total": None, "unit": UNITS[source]}, "rows": 0,
           "started_at": None, "finished_at": None,
           "message": _queued_message(source), "next_try_at": None,
           "requested_by": user, "requested_at": clock.iso(now), "_seq": time.time_ns()}
    _write(job, data_dir)
    _prune(data_dir)
    return effective(job, data_dir)


def _queued_message(source: str) -> str:
    msg = "در صف؛ برنامهٔ زمان‌بندی (scheduler) آن را در نوبت بعدی خود شروع می‌کند."
    if source == "codal":
        msg += (" کدال در هر دور فقط چند ده گزارش می‌دهد و بین دورها صبر می‌کند؛ "
                "تاریخچهٔ کامل کدال چند روز طول می‌کشد.")
    return msg


def cancel(job_id: str, user: str, data_dir: Path | None = None) -> dict:
    job = get(job_id, data_dir)
    if job.get("status") in ACTIVE:
        p = _cancel_path(job_id, data_dir)
        p.write_text(json.dumps({"by": user, "at": clock.iso(clock.now())}), encoding="utf-8")
    return effective(job, data_dir)


def _prune(data_dir: Path | None = None) -> None:
    finished = [j for j in _all(data_dir) if j.get("status") not in ACTIVE]
    for j in finished[KEEP_FINISHED:]:
        for p in (_path(j["id"], data_dir), _cancel_path(j["id"], data_dir)):
            p.unlink(missing_ok=True)


# --- HTTP for jobs (no retries) ---------------------------------------------------------

class _Paced:
    def __init__(self, transport: httpx.BaseTransport | None, headers: dict):
        self.client = httpx.Client(headers={"User-Agent": USER_AGENT, **headers},
                                   timeout=httpx.Timeout(120.0), follow_redirects=True,
                                   transport=transport)
        self._last = 0.0
        self.requests = 0

    def _wait(self) -> None:
        wait = MIN_INTERVAL_S - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)

    def close(self) -> None:
        self.client.close()


class ImeJobHttp(_Paced):
    """Stands in for ``collectors.ime._Http`` in a job: one request, no retries; a refusal
    or a not-data answer raises ``SourceRefused`` (the collector records and re-raises it),
    other errors ``RuntimeError`` (the collector splits a month into weeks once)."""

    def __init__(self, transport: httpx.BaseTransport | None = None):
        super().__init__(transport, {"Accept": "application/json",
                                     "Content-Type": "application/json; charset=utf-8"})

    def post(self, method: str, body: dict) -> bytes:
        from orechain.collectors import ime
        self._wait()
        payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
        try:
            self.requests += 1
            resp = self.client.post(ime.BASE_URL + method, content=payload)
        except httpx.HTTPError as exc:
            raise RuntimeError(f"{type(exc).__name__}: {exc}") from None
        finally:
            self._last = time.monotonic()
        if resp.status_code in REFUSAL_CODES:
            raise ime.SourceRefused(f"HTTP {resp.status_code} from IME {method}")
        if resp.status_code != 200:
            raise RuntimeError(f"HTTP {resp.status_code} from IME {method}")
        try:
            ime.decode_response(resp.content)
        except Exception:  # noqa: BLE001 - any undecodable answer is "not data"
            kind = resp.headers.get("content-type", "?")
            raise ime.SourceRefused(f"not-data answer from IME {method} ({kind})") from None
        return resp.content


class FxJobHttp(_Paced):
    """Stands in for ``collectors.fx_tgju._Http`` in a job (no retries)."""

    def __init__(self, transport: httpx.BaseTransport | None = None):
        super().__init__(transport, {"Accept": "application/json"})

    def get(self, url: str, params: dict) -> httpx.Response:
        self._wait()
        try:
            self.requests += 1
            resp = self.client.get(url, params=params)
        except httpx.HTTPError as exc:
            raise JobStop(f"TGJU: {type(exc).__name__}: {exc}") from None
        finally:
            self._last = time.monotonic()
        if resp.status_code in REFUSAL_CODES:
            raise JobStop(f"refused: HTTP {resp.status_code} from TGJU")
        if resp.status_code != 200:
            raise JobStop(f"HTTP {resp.status_code} from TGJU")
        try:
            doc = resp.json()
        except ValueError:
            doc = None
        if not isinstance(doc, dict) or not isinstance(doc.get("data"), list):
            raise JobStop("not-data answer from TGJU "
                          f"({resp.headers.get('content-type', '?')})")
        return resp


# --- runners ----------------------------------------------------------------------------

class _Ctx:
    def __init__(self, job: dict, deadline: float, transport, data_dir: Path | None,
                 save: Callable[[], None]):
        self.job, self.deadline, self.transport, self.data_dir = job, deadline, transport, data_dir
        self.save = save

    def check_cancel(self) -> None:
        if cancelled(self.job["id"], self.data_dir):
            raise JobStop(CANCEL_MESSAGE)

    def out_of_time(self) -> bool:
        return time.monotonic() >= self.deadline


def _run_ime(ctx: _Ctx) -> bool:
    """Returns True when the job is finished."""
    from orechain.collectors import ime
    from orechain.core.db import session_scope
    from orechain.mapping.rules import load_rules
    job = ctx.job
    if "_windows" not in job:
        start = f"{job['from'] or DEFAULT_FROM['ime']}/01"
        today = format_jdate(clock.tehran_date())
        windows = list(iter_windows(start, today, "month"))[::-1]
        groups = ime.parse_groups(None)
        job["_windows"] = [[f, t, m, c] for f, t in windows for m, c in groups]
        job["_cursor"] = 0
        job["progress"]["total"] = len(job["_windows"])
        job["to"] = today
    with session_scope() as s:
        rules = load_rules(s, "ime")
    http = ImeJobHttp(ctx.transport)
    run_ctx = ime._Ctx(http, rules, force=True)
    failed = job.get("_failed", 0)
    try:
        while job["_cursor"] < len(job["_windows"]):
            ctx.check_cancel()
            if ctx.out_of_time():
                return False
            f, t, m, c = job["_windows"][job["_cursor"]]
            before = run_ctx.totals["rows"]
            try:
                status = ime.process_window(run_ctx, m, c, f, t)
            except ime.SourceRefused as exc:
                raise JobStop(f"refused: {exc}") from None
            job["rows"] += run_ctx.totals["rows"] - before
            failed += status == "failed"
            job["_failed"] = failed
            job["_cursor"] += 1
            job["progress"]["done"] = job["_cursor"]
            job["message"] = (f"پنجرهٔ {f} تا {t} گروه {m}-{c}: {status}"
                              + (f"؛ {failed} پنجره ناموفق" if failed else ""))
            ctx.save()
    finally:
        http.close()
    job["message"] = (f"تمام شد: {job['progress']['total']} پنجره، {job['rows']} ردیف"
                      + (f"؛ {failed} پنجره ناموفق ماند (در collector_run ثبت است)"
                         if failed else "") + ".")
    return True


def _run_fx(ctx: _Ctx) -> bool:
    from datetime import UTC

    from orechain.collectors import fx_tgju
    from orechain.core.db import session_scope
    from orechain.core.rawstore import save_raw
    from orechain.models import CollectorRun
    job = ctx.job
    kinds = list(fx_tgju.SERIES.items())
    job["progress"]["total"] = len(kinds)
    job.setdefault("_cursor", 0)
    since = to_gregorian(f"{job['from']}/01") if job.get("from") else None
    http = FxJobHttp(ctx.transport)
    try:
        while job["_cursor"] < len(kinds):
            ctx.check_cancel()
            kind, slug = kinds[job["_cursor"]]
            with session_scope() as s:
                run = CollectorRun(collector=fx_tgju.COLLECTOR, window=f"{kind}:full",
                                   status="running", rows=0, started_at=datetime.now(UTC))
                s.add(run)
                s.flush()
                run_id = run.id
            try:
                pages = fx_tgju.fetch_series(http, slug, full=True)
            except JobStop as exc:
                with session_scope() as s:
                    r = s.get(CollectorRun, run_id)
                    r.status, r.error, r.finished_at = "failed", str(exc)[:2000], datetime.now(UTC)
                raise
            with session_scope() as s:
                rows = []
                for key, content, data in pages:
                    save_raw(s, "tgju", key, content)
                    rows.extend(fx_tgju.parse_rows(data)[0])
                rows, _ = fx_tgju._dedupe(rows)
                if since is not None:
                    rows = [r for r in rows if r.gdate >= since]
                stats = fx_tgju.upsert_rates(s, kind, rows)
                r = s.get(CollectorRun, run_id)
                r.status = "ok" if rows else "empty"
                r.rows, r.finished_at = len(rows), datetime.now(UTC)
                r.error = None if rows else "no parseable rows"
            job["rows"] += len(rows)
            job["_cursor"] += 1
            job["progress"]["done"] = job["_cursor"]
            job["message"] = (f"{kind}: {len(rows)} روز، تازه {stats['inserted']}، تغییر "
                              f"{stats['updated']}، بی‌تغییر {stats['unchanged']}")
            ctx.save()
    finally:
        http.close()
    job["message"] = f"تمام شد: {job['rows']} روز نرخ دلار آزاد و نیما."
    return True


def _run_global(ctx: _Ctx) -> bool:
    from orechain.globaldata import collectors as gc
    job = ctx.job
    srcs = list(gc.SOURCES)
    job["progress"]["total"] = len(srcs)
    job.setdefault("_cursor", 0)
    http = gc.Http(ctx.transport)
    try:
        while job["_cursor"] < len(srcs):
            ctx.check_cancel()
            src = srcs[job["_cursor"]]
            rep = gc.collect_source(src, full=True, http=http)
            if rep.status in ("refused", "failed"):
                raise JobStop(f"{src}: {rep.error}")
            job["rows"] += rep.new + rep.revised
            job["_cursor"] += 1
            job["progress"]["done"] = job["_cursor"]
            job["message"] = f"{src}: " + "؛ ".join(rep.lines)[:500]
            ctx.save()
    finally:
        http.close()
    from orechain.metrics.common import invalidate_cache
    invalidate_cache()
    job["message"] = f"تمام شد: {job['rows']} مقدار تازه یا بازبینی‌شده از سه منبع جهانی."
    return True


def codal_round_hours() -> float:
    try:
        return max(0.0, float(os.environ.get("ORECHAIN_JOBS_CODAL_ROUND_HOURS") or 12))
    except ValueError:
        return 12.0


def _codal_progress(job: dict) -> tuple[int, int]:
    from sqlalchemy import func, or_, select

    from orechain.core.db import session_scope
    from orechain.models import CodalLetter
    q = select(func.count()).select_from(CodalLetter)
    if job.get("from"):
        y, m = parse_ym(job["from"])
        q = q.where(CodalLetter.jyear * 100 + CodalLetter.jmonth >= y * 100 + m)
    with session_scope() as s:
        total = s.scalar(q) or 0
        done = s.scalar(q.where(or_(CodalLetter.raw_document_id.is_not(None),
                                    CodalLetter.parse_status == "deferred",
                                    CodalLetter.url.is_(None)))) or 0
    return int(done), int(total)


def _run_codal(ctx: _Ctx, client_factory=None) -> bool:
    from sqlalchemy import select

    from orechain.collectors import codal_report as cr
    from orechain.collectors import codal_search as cs
    from orechain.core.db import session_scope
    from orechain.models import Company
    job = ctx.job
    now = clock.now()
    until = cr.cooldown_until(now)
    if until is not None:
        job["next_try_at"] = clock.iso(until)
        job["message"] = (f"کدال در دورهٔ استراحت ۲۴ ساعته است (تا {clock.iso(until)})؛ تا آن "
                          f"زمان هیچ درخواستی فرستاده نمی‌شود و کار بعد از آن ادامه می‌یابد. "
                          f"تاریخچهٔ کامل کدال چند روز طول می‌کشد.")
        return False
    ctx.check_cancel()
    since = parse_ym(job["from"]) if job.get("from") else None
    factory = client_factory or (lambda: cr.CodalClient(transport=ctx.transport))
    rounds = job.get("_rounds", 0) + 1
    with session_scope() as s, factory() as client:
        try:
            if not job.get("_listed"):
                companies = sorted(s.scalars(select(Company).where(Company.tracked.is_(True))),
                                   key=lambda c: (c.ticker != cr.PRIORITY_TICKER, c.id))
                for company in companies:
                    ctx.check_cancel()
                    cs.collect_company(s, client, company, None, since)
                job["_listed"] = True
            res = cr.fetch_queue(s, client)
        except cr.CodalBlocked as exc:
            until = cr.cooldown_until()
            raise JobStop(f"refused: {exc}; Codal cool-down until "
                          f"{clock.iso(until) if until else '-'}") from None
    _codal_parse()
    job["_rounds"] = rounds
    done, total = _codal_progress(job)
    job["progress"].update(done=done, total=total)
    job["rows"] = done
    if res.remaining == 0:
        job["next_try_at"] = None
        job["message"] = f"تمام شد در {rounds} دور: {done} نامه از {total} گرفته و پردازش شد."
        return True
    nxt = clock.now() + timedelta(hours=codal_round_hours())
    job["next_try_at"] = clock.iso(nxt)
    job["message"] = (f"دور {rounds}: {res.fetched} گزارش گرفته شد، {res.remaining} نامه در "
                      f"صف است. دور بعد پس از {clock.iso(nxt)}؛ کدال در هر دور حداکثر "
                      f"{cr.load_config().max_reports_per_run} گزارش می‌دهد، پس تاریخچهٔ کامل "
                      f"کدال چند روز طول می‌کشد.")
    return False


def _codal_parse() -> None:
    from orechain.parsers import codal as codal_parser
    codal_parser.run(argparse.Namespace(ticker=None, reparse=False))


RUNNERS: dict[str, Callable[[_Ctx], bool]] = {"ime": _run_ime, "fx": _run_fx,
                                              "global": _run_global, "codal": _run_codal}


def _due(job: dict, now: datetime) -> bool:
    if job.get("status") == "queued":
        return True
    if job.get("status") != "running":
        return False
    nxt = job.get("next_try_at")
    return not nxt or clock.parse_iso(nxt) <= now


def next_due(data_dir: Path | None = None) -> dict | None:
    """The oldest due job (queued, or running and past its ``next_try_at``)."""
    now = clock.now()
    for job in reversed(_all(data_dir)):
        if _due(job, now):
            return job
    return None


def run_slice(job: dict, transport: httpx.BaseTransport | None = None,
              slice_seconds: float | None = None, data_dir: Path | None = None) -> dict:
    """Work on one job until it finishes, stops or its time slice ends. Returns the job."""
    if slice_seconds is None:
        try:
            slice_seconds = float(os.environ.get("ORECHAIN_JOBS_SLICE_SECONDS") or 300)
        except ValueError:
            slice_seconds = 300.0
    job = get(job["id"], data_dir)  # fresh copy
    now = clock.now()
    if cancelled(job["id"], data_dir):
        return _finish(job, "stopped", CANCEL_MESSAGE, data_dir)
    if job["status"] == "queued":
        job["status"], job["started_at"] = "running", clock.iso(now)
    job["next_try_at"] = None
    _write(job, data_dir)
    ctx = _Ctx(job, time.monotonic() + slice_seconds, transport, data_dir,
               lambda: _write(job, data_dir))
    log.info("re-collect %s (%s from %s): working", job["id"], job["source"], job["from"])
    try:
        finished = RUNNERS[job["source"]](ctx)
    except JobStop as exc:
        log.warning("re-collect %s stopped: %s", job["id"], exc)
        return _finish(job, "stopped", str(exc)[:1000], data_dir)
    except Exception as exc:  # noqa: BLE001 - recorded on the job, never retried
        log.error("re-collect %s failed:\n%s", job["id"], traceback.format_exc().rstrip())
        return _finish(job, "failed", f"{type(exc).__name__}: {exc}"[:1000], data_dir)
    if finished:
        return _finish(job, "done", job.get("message"), data_dir)
    _write(job, data_dir)
    return job


def _finish(job: dict, status: str, message: str | None, data_dir: Path | None) -> dict:
    job["status"], job["message"] = status, message
    job["finished_at"] = clock.iso(clock.now())
    job["next_try_at"] = None
    _write(job, data_dir)
    _cancel_path(job["id"], data_dir).unlink(missing_ok=True)
    if status in ("done", "stopped") and job.get("source") in ("ime", "codal", "fx"):
        from orechain.metrics.common import invalidate_cache
        invalidate_cache()
    log.info("re-collect %s: %s - %s", job["id"], status, message)
    return job


def run_pending(transport: httpx.BaseTransport | None = None,
                slice_seconds: float | None = None, data_dir: Path | None = None
                ) -> dict | None:
    """The scheduler's hook: one slice of the oldest due job, if any."""
    job = next_due(data_dir)
    if job is None:
        return None
    return run_slice(job, transport, slice_seconds, data_dir)


__all__ = ["queue", "list_jobs", "get", "cancel", "active", "run_slice", "run_pending",
           "next_due", "JobStop", "ImeJobHttp", "FxJobHttp", "STATUSES"]
