"""Collection scheduler: ``python -m orechain scheduler [--once] [--job NAME] [--status]``.

A separate long-running process (never started from the web server). Every tick
(default 60 s) it walks the jobs in order and runs each one that is due, one at a
time, by calling the existing collector functions in-process:

    fx     dollar rates (TGJU free market + NIMA)    orechain.collectors.fx_tgju:run
    ime    IME trades, trailing window, --force      orechain.collectors.ime:run
    codal  Codal search + report fetch, then parse + resolve
                                                     orechain.collectors.codal_search:run,
                                                     orechain.parsers.codal:run
    map    re-apply mapping rules                    orechain.mapping.apply:run
    audit  data audit (read-only; re-fetches a few   orechain.audit:run
           recent IME windows and 30 TGJU days)
    global free global sources: FRED and ECB every   orechain.globaldata.collectors:
           day, the World Bank Pink Sheet monthly      run_scheduled

Times are Tehran local time (Asia/Tehran; Iran has had no DST since 2022). A job is
due when its most recent slot has passed and the job has not been attempted since
that slot. After downtime the job therefore runs once (not once per missed slot),
and a restart does not re-run jobs that already ran for the current slot. ``map``
is also due whenever ``ime`` or ``codal`` succeeded after map's last attempt.

State lives in ``<data>/scheduler_state.json``; when a job has no entry yet, its last
attempt is taken from the newest ``collector_run`` row of its collectors, so a first
start after manual runs does not repeat them.

Automatic collection can be switched off per source (``PUT /api/admin/data/sources/{source}``,
stored in ``<data>/settings.json``). The switch is read before each run: a due job whose
source (fx, ime, codal, global) is off is not run, logged ``skipped: off`` and recorded as
attempted for that slot. While ime or fx is off, ``audit`` re-fetches nothing
(``--refetch 0``). ``--job NAME`` runs the job even when its source is off (with a warning);
``--once`` skips it like the loop.

Re-collect jobs (``orechain.dataadmin.jobs``): after the due jobs of a tick, the loop works on
the oldest due request in ``<data>/jobs/`` for at most ``ORECHAIN_JOBS_SLICE_SECONDS``
(300) and continues it at the next tick; ``--once`` gives it one slice too.

A failing job (non-zero return or exception) is logged with the error and is retried
at its next slot; it never stops the other jobs or the loop. Log:
``<data>/logs/scheduler.log`` (UTF-8, rotated at 5 MB, 5 files kept). Collector
output printed to stdout/stderr is captured into the log.

A lock file ``<data>/scheduler.lock`` (JSON with the PID) prevents two scheduler
processes; a lock whose PID is no longer running (on Linux: or is not an ``orechain``
process, i.e. a reused PID) is treated as stale and replaced. SIGTERM (systemd stop)
ends the loop, even mid-job, removes the lock and exits 0.
``--once`` and ``--job`` take the same lock.

Configuration (environment or ``.env``; times ``HH:MM`` comma separated):

    ORECHAIN_SCHED_JOBS=fx,ime,codal,map,audit    enabled jobs for the loop
    ORECHAIN_SCHED_TICK_SECONDS=60
    ORECHAIN_SCHED_FX_TIMES=09:30,13:30,17:30
    ORECHAIN_SCHED_IME_TIMES=19:00
    ORECHAIN_SCHED_IME_DAYS=sat,sun,mon,tue,wed   trading days
    ORECHAIN_SCHED_IME_LOOKBACK_DAYS=7            window = today-6 .. today
    ORECHAIN_SCHED_IME_CATS=                      blank = collector default (1-1,1-49,1-97)
    ORECHAIN_SCHED_CODAL_TIMES=08:30,20:30
    ORECHAIN_SCHED_MAP_TIMES=22:00
    ORECHAIN_SCHED_AUDIT_TIMES=23:00
    ORECHAIN_SCHED_AUDIT_REFETCH=5                IME windows to re-fetch (0 = no network)
    ORECHAIN_SCHED_GLOBAL_TIMES=21:00
    ORECHAIN_SCHED_GLOBAL_SOURCES=worldbank,fred,ecb
    ORECHAIN_SCHED_GLOBAL_WB_FROM_DAY=3           World Bank: from this day of the month
                                                  until a run of the month got a new file
    ORECHAIN_JOBS_SLICE_SECONDS=300               re-collect work per tick
    ORECHAIN_JOBS_CODAL_ROUND_HOURS=12            wait between rounds of a Codal re-collect
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import logging
import logging.handlers
import os
import socket
import sys
import time as _time
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta, timezone, tzinfo
from pathlib import Path

from orechain.core.config import ROOT_DIR, get_settings, parse_env_file

log = logging.getLogger("orechain.scheduler")


IRST = timezone(timedelta(hours=3, minutes=30), "IRST")


def _tehran(key: str = "Asia/Tehran") -> tzinfo:
    """Asia/Tehran from the tz database, or fixed UTC+03:30 (Iran has had no DST since
    2022) when there is no tz database or it is too old to know that (an outdated
    system tzdata would still apply +04:30 in summer and shift every slot by an hour)."""
    try:
        from zoneinfo import ZoneInfo
        zone = ZoneInfo(key)
        if datetime(2024, 7, 1, 12, tzinfo=zone).utcoffset() != IRST.utcoffset(None):
            return IRST
        return zone
    except Exception:
        return IRST


TEHRAN = _tehran()
JOB_ORDER = ("fx", "ime", "codal", "map", "audit", "global")
GLOBAL_SOURCES = ("worldbank", "fred", "ecb")
_DAY_NAMES = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
LOOKBACK_DAYS_FOR_SLOTS = 8


# --- configuration -----------------------------------------------------------

@dataclass(frozen=True)
class Job:
    name: str
    times: tuple[time, ...]
    days: frozenset[int] | None = None          # Python weekdays; None = every day
    after: tuple[str, ...] = ()                  # also due when one of these succeeded since
    collectors: tuple[str, ...] = ()             # collector_run names for the initial state


@dataclass(frozen=True)
class SchedulerConfig:
    jobs: dict[str, Job]
    enabled: tuple[str, ...]
    tick_seconds: int = 60
    ime_lookback_days: int = 7
    ime_cats: tuple[str, ...] | None = None
    audit_refetch: int = 5
    data_dir: Path = field(default_factory=lambda: get_settings().data_dir)
    global_sources: tuple[str, ...] = GLOBAL_SOURCES
    global_wb_from_day: int = 3

    @property
    def state_path(self) -> Path:
        return self.data_dir / "scheduler_state.json"

    @property
    def lock_path(self) -> Path:
        return self.data_dir / "scheduler.lock"

    @property
    def log_path(self) -> Path:
        return self.data_dir / "logs" / "scheduler.log"


def parse_times(text: str) -> tuple[time, ...]:
    out = []
    for part in text.replace(" ", "").split(","):
        if not part:
            continue
        hh, _, mm = part.partition(":")
        out.append(time(int(hh), int(mm or 0)))
    if not out:
        raise ValueError(f"no times in {text!r}")
    return tuple(sorted(set(out)))


def parse_days(text: str) -> frozenset[int] | None:
    text = text.strip().lower()
    if not text or text in {"all", "*"}:
        return None
    try:
        return frozenset(_DAY_NAMES[d.strip()[:3]] for d in text.split(",") if d.strip())
    except KeyError as exc:
        raise ValueError(f"unknown weekday {exc.args[0]!r} (use sat,sun,mon,...)") from None


def load_config(env: dict[str, str] | None = None, data_dir: Path | None = None,
                env_file: Path | None = ROOT_DIR / ".env") -> SchedulerConfig:
    merged = parse_env_file(env_file) if env_file else {}
    merged.update(os.environ if env is None else env)

    def get(key: str, default: str) -> str:
        value = merged.get(f"ORECHAIN_SCHED_{key}")
        return default if value is None or not value.strip() else value.strip()

    jobs = {
        "fx": Job("fx", parse_times(get("FX_TIMES", "09:30,13:30,17:30")),
                  collectors=("fx_tgju",)),
        "ime": Job("ime", parse_times(get("IME_TIMES", "19:00")),
                   days=parse_days(get("IME_DAYS", "sat,sun,mon,tue,wed")),
                   collectors=("ime",)),
        "codal": Job("codal", parse_times(get("CODAL_TIMES", "08:30,20:30")),
                     collectors=("codal_search", "codal_parse")),
        "map": Job("map", parse_times(get("MAP_TIMES", "22:00")), after=("ime", "codal")),
        "audit": Job("audit", parse_times(get("AUDIT_TIMES", "23:00"))),
        "global": Job("global", parse_times(get("GLOBAL_TIMES", "21:00")),
                      collectors=("global_worldbank", "global_fred", "global_ecb")),
    }
    enabled = tuple(j.strip() for j in get("JOBS", ",".join(JOB_ORDER)).split(",") if j.strip())
    unknown = [j for j in enabled if j not in jobs]
    if unknown:
        raise ValueError(f"ORECHAIN_SCHED_JOBS: unknown job(s) {unknown}; known: {list(jobs)}")
    cats = get("IME_CATS", "")
    gsrc = tuple(x.strip() for x in get("GLOBAL_SOURCES", ",".join(GLOBAL_SOURCES)).split(",")
                 if x.strip())
    bad_src = [x for x in gsrc if x not in GLOBAL_SOURCES]
    if bad_src:
        raise ValueError(f"ORECHAIN_SCHED_GLOBAL_SOURCES: unknown source(s) {bad_src}; known: "
                         f"{list(GLOBAL_SOURCES)}")
    return SchedulerConfig(
        jobs=jobs,
        enabled=tuple(j for j in JOB_ORDER if j in enabled),
        tick_seconds=max(5, int(get("TICK_SECONDS", "60"))),
        ime_lookback_days=max(1, int(get("IME_LOOKBACK_DAYS", "7"))),
        ime_cats=tuple(c.strip() for c in cats.split(",") if c.strip()) or None,
        audit_refetch=max(0, int(get("AUDIT_REFETCH", "5"))),
        data_dir=data_dir or get_settings().data_dir,
        global_sources=gsrc,
        global_wb_from_day=min(28, max(1, int(get("GLOBAL_WB_FROM_DAY", "3")))),
    )


# --- due-time logic (pure) -----------------------------------------------------

def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return _aware(datetime.fromisoformat(value))
    except ValueError:
        return None


def latest_slot(job: Job, now: datetime) -> datetime | None:
    """The most recent scheduled time at or before ``now`` (Tehran), within 8 days."""
    local = _aware(now).astimezone(TEHRAN)
    for back in range(LOOKBACK_DAYS_FOR_SLOTS):
        day = local.date() - timedelta(days=back)
        if job.days is not None and day.weekday() not in job.days:
            continue
        for t in sorted(job.times, reverse=True):
            slot = datetime.combine(day, t, tzinfo=TEHRAN)
            if slot <= local:
                return slot
    return None


def next_slot(job: Job, now: datetime) -> datetime | None:
    local = _aware(now).astimezone(TEHRAN)
    for ahead in range(LOOKBACK_DAYS_FOR_SLOTS):
        day = local.date() + timedelta(days=ahead)
        if job.days is not None and day.weekday() not in job.days:
            continue
        for t in sorted(job.times):
            slot = datetime.combine(day, t, tzinfo=TEHRAN)
            if slot > local:
                return slot
    return None


def is_due(job: Job, now: datetime, state: dict) -> tuple[bool, str]:
    """Return ``(due, reason)``. ``state`` maps job name -> its state dict."""
    js = state.get(job.name) or {}
    last = _parse_dt(js.get("last_attempt"))
    slot = latest_slot(job, now)
    if slot is not None and (last is None or last < slot):
        late = _aware(now) - slot
        kind = "catch-up for" if late > timedelta(minutes=15) else "slot"
        return True, f"{kind} {slot.strftime('%Y-%m-%d %H:%M')} Tehran"
    for dep in job.after:
        dep_ok = _parse_dt((state.get(dep) or {}).get("last_success"))
        if dep_ok is not None and (last is None or last < dep_ok):
            return True, f"after successful {dep}"
    return False, ""


# --- state file ----------------------------------------------------------------

def load_state(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        log.warning("state file %s unreadable (%s); starting from history", path, exc)
        return {}


def save_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True),
                   encoding="utf-8")
    os.replace(tmp, path)


def seed_state_from_history(state: dict, jobs: dict[str, Job]) -> dict:
    """For jobs without state, use the newest ``collector_run`` of their collectors."""
    missing = [j for j in jobs.values() if j.name not in state and j.collectors]
    if not missing:
        return state
    try:
        from sqlalchemy import func, select

        from orechain.core.db import session_scope
        from orechain.models import CollectorRun
        with session_scope() as s:
            for job in missing:
                last = s.scalar(select(func.max(CollectorRun.started_at)).where(
                    CollectorRun.collector.in_(job.collectors)))
                last_ok = s.scalar(select(func.max(CollectorRun.started_at)).where(
                    CollectorRun.collector.in_(job.collectors),
                    CollectorRun.status.in_(("ok", "empty"))))
                if last is not None:
                    state[job.name] = {"last_attempt": _aware(last).isoformat(),
                                       "last_status": "history"}
                    if last_ok is not None:
                        state[job.name]["last_success"] = _aware(last_ok).isoformat()
                    log.info("%s: no scheduler state; last collector_run %s", job.name,
                             _aware(last).isoformat())
    except Exception as exc:  # DB not initialised yet etc.
        log.warning("could not read collector_run history: %s", exc)
    return state


# --- jobs ----------------------------------------------------------------------

Runner = Callable[[SchedulerConfig, datetime], int | None]


def _job_fx(cfg: SchedulerConfig, now: datetime) -> int | None:
    from orechain.collectors import fx_tgju
    return fx_tgju.run(argparse.Namespace(full=False))


def ime_window(cfg: SchedulerConfig, now: datetime) -> tuple[str, str]:
    from orechain.core.jalali import jdate_str
    today = _aware(now).astimezone(TEHRAN).date()
    return jdate_str(today - timedelta(days=cfg.ime_lookback_days - 1)), jdate_str(today)


def _job_ime(cfg: SchedulerConfig, now: datetime) -> int | None:
    from orechain.collectors import ime
    date_from, date_to = ime_window(cfg, now)
    return ime.run(argparse.Namespace(date_from=date_from, date_to=date_to,
                                      cats=list(cfg.ime_cats) if cfg.ime_cats else None,
                                      force=True))


def _job_codal(cfg: SchedulerConfig, now: datetime) -> int | None:
    from orechain.collectors import codal_search
    from orechain.parsers import codal as codal_parser
    rc_search = codal_search.run(argparse.Namespace(ticker=None, max_pages=None, since=None))
    if rc_search:
        log.warning("codal search returned %s; parsing what is already fetched", rc_search)
    rc_parse = codal_parser.run(argparse.Namespace(ticker=None, reparse=False))
    return int(rc_search or 0) or int(rc_parse or 0)


def _job_map(cfg: SchedulerConfig, now: datetime) -> int | None:
    from orechain.mapping import apply
    return apply.run(argparse.Namespace(source=None))


def _job_audit(cfg: SchedulerConfig, now: datetime) -> int | None:
    from orechain import audit
    refetch = cfg.audit_refetch
    off = [s for s in ("ime", "fx") if not source_on(s, cfg)]
    if refetch and off:
        log.info("audit: automatic collection of %s is off; nothing is re-fetched (refetch 0)",
                 ",".join(off))
        refetch = 0
    return audit.run(argparse.Namespace(source=None, refetch=refetch))


def _job_global(cfg: SchedulerConfig, now: datetime) -> int | None:
    from orechain.globaldata import collectors
    today = _aware(now).astimezone(TEHRAN).date()
    return collectors.run_scheduled(cfg.global_sources, cfg.global_wb_from_day, today)


RUNNERS: dict[str, Runner] = {"fx": _job_fx, "ime": _job_ime, "codal": _job_codal,
                              "map": _job_map, "audit": _job_audit, "global": _job_global}


def source_on(source: str, cfg: SchedulerConfig) -> bool:
    """The automatic-collection switch of a source (``<data>/settings.json``)."""
    from orechain.dataadmin import switches
    return switches.is_auto(source, cfg.data_dir)


def job_off(name: str, cfg: SchedulerConfig) -> str | None:
    """The source whose switch is off for job ``name``, or None (map/audit never are)."""
    from orechain.dataadmin import JOB_SOURCE
    src = JOB_SOURCE.get(name)
    if src is None:
        return None
    try:
        return None if source_on(src, cfg) else src
    except Exception as exc:  # noqa: BLE001 - an unreadable switch must not stop collection
        log.warning("%s: could not read the auto switch (%s); running", name, exc)
        return None


def skip_off(name: str, state: dict, now: datetime) -> None:
    """Record a due job skipped because its source is off (attempted for this slot)."""
    js = state.setdefault(name, {})
    js["last_attempt"] = _aware(now).isoformat()
    js["last_status"] = "skipped: off"
    log.info("%s: skipped: off (automatic collection of this source is switched off)", name)


class StopRequested(BaseException):
    """Raised by the SIGTERM handler so the loop (even mid-job) stops and frees the lock."""


def _on_sigterm(signum, frame) -> None:
    raise StopRequested(signum)


def install_signal_handlers():
    """SIGTERM (systemd stop, ``kill``) → ``StopRequested``; returns the previous handler."""
    import signal
    return signal.signal(signal.SIGTERM, _on_sigterm)


class _LogStream(io.TextIOBase):
    """File-like object that sends each printed line to a logger."""

    def __init__(self, logger: logging.Logger, level: int):
        self.logger, self.level, self.buf = logger, level, ""

    def writable(self) -> bool:
        return True

    def write(self, s: str) -> int:
        self.buf += s
        while "\n" in self.buf:
            line, self.buf = self.buf.split("\n", 1)
            if line.strip():
                self.logger.log(self.level, line.rstrip())
        return len(s)

    def flush(self) -> None:
        if self.buf.strip():
            self.logger.log(self.level, self.buf.rstrip())
        self.buf = ""


def run_job(name: str, cfg: SchedulerConfig, state: dict, now: datetime | None = None,
            runners: dict[str, Runner] | None = None,
            clock: Callable[[], datetime] | None = None) -> bool:
    """Run one job, isolate its failure, record the outcome in ``state``. Returns success."""
    runners = runners or RUNNERS
    clock = clock or (lambda: datetime.now(UTC))
    started = now or clock()
    jlog = logging.getLogger(f"orechain.scheduler.{name}")
    log.info("%s: start", name)
    t0 = _time.monotonic()
    error: str | None = None
    out, err = _LogStream(jlog, logging.INFO), _LogStream(jlog, logging.WARNING)
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = runners[name](cfg, started)
        if rc:
            error = f"returned {rc}"
    except (KeyboardInterrupt, StopRequested):
        raise
    except BaseException as exc:  # noqa: BLE001 - one job must never stop the loop
        error = f"{type(exc).__name__}: {exc}"
        jlog.error("traceback:\n%s", traceback.format_exc().rstrip())
    finally:
        out.flush()
        err.flush()
    finished = clock()
    js = state.setdefault(name, {})
    js["last_attempt"] = _aware(finished).isoformat()
    js["last_started"] = _aware(started).isoformat()
    js["last_seconds"] = round(_time.monotonic() - t0, 1)
    if error is None:
        js["last_status"] = "ok"
        js["last_success"] = js["last_attempt"]
        js.pop("last_error", None)
        log.info("%s: ok (%.1fs)", name, js["last_seconds"])
        return True
    js["last_status"] = "failed"
    js["last_error"] = error[:2000]
    log.error("%s: FAILED (%.1fs): %s - retried at the next slot", name, js["last_seconds"],
              error)
    return False


def tick(cfg: SchedulerConfig, state: dict, now: datetime,
         runners: dict[str, Runner] | None = None,
         clock: Callable[[], datetime] | None = None,
         recollect: Callable[[SchedulerConfig], object] | None = None) -> dict[str, bool]:
    """Run every enabled job that is due (in order). Saves state after each job.

    ``clock`` gives the current time between jobs (the loop passes the real clock, so a
    long job's finish time is recorded); without it every job sees ``now``. A due job whose
    source is switched off is skipped (``skipped: off``; not in the results). ``recollect``
    (the loop passes ``run_recollect``) then gets one slice of re-collect work.
    """
    clock = clock or (lambda: now)
    results: dict[str, bool] = {}
    for name in cfg.enabled:
        current = clock()
        due, reason = is_due(cfg.jobs[name], current, state)
        if not due:
            continue
        if job_off(name, cfg):
            skip_off(name, state, current)
            save_state(cfg.state_path, state)
            continue
        log.info("%s: due (%s)", name, reason)
        results[name] = run_job(name, cfg, state, current, runners, clock)
        save_state(cfg.state_path, state)
    if recollect is not None:
        try:
            recollect(cfg)
        except (KeyboardInterrupt, StopRequested):
            raise
        except Exception:  # noqa: BLE001 - a broken job file must not stop the loop
            log.exception("re-collect slice failed; continuing")
    return results


def run_recollect(cfg: SchedulerConfig, transport=None) -> dict | None:
    """One slice of the oldest due re-collect job (``orechain.dataadmin.jobs``), with its
    printed output captured into the log like a job's."""
    from orechain.dataadmin import jobs
    if jobs.next_due(cfg.data_dir) is None:
        return None
    jlog = logging.getLogger("orechain.scheduler.recollect")
    out, err = _LogStream(jlog, logging.INFO), _LogStream(jlog, logging.WARNING)
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            return jobs.run_pending(transport=transport, data_dir=cfg.data_dir)
    finally:
        out.flush()
        err.flush()


# --- lock ----------------------------------------------------------------------

class LockHeld(RuntimeError):
    def __init__(self, pid: int | None, path: Path):
        super().__init__(f"another scheduler is running (pid {pid}, lock {path})")
        self.pid = pid


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = wintypes.HANDLE
        handle = kernel32.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
        if not handle:
            return ctypes.get_last_error() == 5  # access denied: exists, not ours
        try:
            code = wintypes.DWORD()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return True
            return code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)  # POSIX only; on Windows os.kill would terminate the process
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def lock_owner_alive(pid: int) -> bool:
    """``pid_alive``, and on Linux also that the process is an ``orechain scheduler`` one.

    After a reboot or a container restart a stale lock's PID is often reused by an
    unrelated process; without this check the scheduler would refuse to start for good.
    The arguments are compared one by one: a process merely running from a folder named
    orechain (``/opt/orechain/...``, such as the web server) is not the lock's owner.
    """
    if not pid_alive(pid):
        return False
    try:
        cmdline = Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:  # no /proc (Windows, macOS) or not readable: trust pid_alive
        return True
    args = cmdline.split(b"\0")
    is_orechain = any(a == b"orechain" or a.endswith(b"/orechain") for a in args)
    return is_orechain and b"scheduler" in args


class SchedulerLock:
    """Exclusive lock file holding ``{"pid", "host", "started"}``; stale locks are replaced."""

    FRESH_UNREADABLE_SECONDS = 60

    def __init__(self, path: Path, is_alive: Callable[[int], bool] = lock_owner_alive):
        self.path, self.is_alive, self.held = path, is_alive, False

    def _read(self) -> dict | None:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def acquire(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        for _ in range(3):
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                info = self._read()
                pid = info.get("pid") if isinstance(info, dict) else None
                if pid is None:
                    try:
                        age = _time.time() - self.path.stat().st_mtime
                    except FileNotFoundError:
                        continue
                    if age < self.FRESH_UNREADABLE_SECONDS:  # being written right now
                        raise LockHeld(None, self.path) from None
                elif int(pid) != os.getpid() and self.is_alive(int(pid)):
                    raise LockHeld(int(pid), self.path) from None
                elif int(pid) == os.getpid() and self.held:
                    return
                log.warning("removing stale scheduler lock %s (pid %s not running)",
                            self.path, pid)
                with contextlib.suppress(FileNotFoundError):
                    self.path.unlink()
                continue
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"pid": os.getpid(), "host": socket.gethostname(),
                           "started": datetime.now(UTC).isoformat()}, f)
            self.held = True
            return
        raise LockHeld(None, self.path)

    def release(self) -> None:
        if not self.held:
            return
        info = self._read()
        if isinstance(info, dict) and info.get("pid") == os.getpid():
            with contextlib.suppress(FileNotFoundError):
                self.path.unlink()
        self.held = False

    def __enter__(self) -> SchedulerLock:
        self.acquire()
        return self

    def __exit__(self, *exc) -> None:
        self.release()


# --- logging / entry point -------------------------------------------------------

def setup_logging(log_path: Path, console: bool = True) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    for h in list(root.handlers):
        if getattr(h, "_orechain_scheduler", False):
            root.removeHandler(h)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    fh = logging.handlers.RotatingFileHandler(log_path, maxBytes=5_000_000, backupCount=5,
                                              encoding="utf-8")
    fh.setFormatter(fmt)
    fh._orechain_scheduler = True  # type: ignore[attr-defined]
    root.addHandler(fh)
    if console:
        ch = logging.StreamHandler(sys.__stderr__ or sys.stderr)
        ch.setFormatter(fmt)
        ch._orechain_scheduler = True  # type: ignore[attr-defined]
        root.addHandler(ch)
    root.setLevel(logging.INFO)
    for noisy in ("httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def print_status(cfg: SchedulerConfig, state: dict, now: datetime) -> None:
    for name in JOB_ORDER:
        job = cfg.jobs[name]
        js = state.get(name) or {}
        due, reason = is_due(job, now, state)
        nxt = next_slot(job, now)
        off = job_off(name, cfg)
        print(f"{name:6} enabled={'yes' if name in cfg.enabled else 'no ':3} "
              f"last={js.get('last_attempt', '-')} status={js.get('last_status', '-')} "
              f"due={'yes (' + reason + ')' if due else 'no'} "
              f"next={nxt.strftime('%Y-%m-%d %H:%M') if nxt else '-'} Tehran"
              + (" auto=off" if off else ""))
        if js.get("last_error"):
            print(f"       last_error: {js['last_error']}")
    try:
        from orechain.dataadmin import jobs
        pending = [j for j in jobs.list_jobs(data_dir=cfg.data_dir)
                   if j["status"] in ("queued", "running")]
    except Exception:  # noqa: BLE001 - status output only
        pending = []
    for j in pending:
        p = j.get("progress") or {}
        print(f"recollect {j['id']} {j['status']} {p.get('done')}/{p.get('total')} "
              f"{p.get('unit')} next_try_at={j.get('next_try_at') or '-'}")


def run(args: argparse.Namespace) -> int:
    cfg = load_config()
    once = bool(getattr(args, "once", False))
    only = getattr(args, "job", None)
    if getattr(args, "status", False):
        state = seed_state_from_history(load_state(cfg.state_path), cfg.jobs)
        print_status(cfg, state, datetime.now(UTC))
        return 0
    setup_logging(cfg.log_path)
    lock = SchedulerLock(cfg.lock_path)
    try:
        lock.acquire()
    except LockHeld as exc:
        log.error("%s; not starting", exc)
        return 1
    prev_sigterm = install_signal_handlers()
    try:
        state = seed_state_from_history(load_state(cfg.state_path), cfg.jobs)
        if once or only:
            names = [only] if only else list(cfg.enabled)
            log.info("running once: %s", ", ".join(names))
            ok = True
            for name in names:
                off = job_off(name, cfg)
                if off and not only:
                    skip_off(name, state, datetime.now(UTC))
                    save_state(cfg.state_path, state)
                    continue
                if off:
                    log.warning("%s: automatic collection of %s is off; running because it "
                                "was asked for by name", name, off)
                ok &= run_job(name, cfg, state)
                save_state(cfg.state_path, state)
            if once and not only:
                try:
                    run_recollect(cfg)
                except Exception:  # noqa: BLE001
                    log.exception("re-collect slice failed")
            return 0 if ok else 1
        log.info("scheduler started (pid %s, tick %ss, jobs %s); log %s", os.getpid(),
                 cfg.tick_seconds, ",".join(cfg.enabled), cfg.log_path)
        for name in cfg.enabled:
            job = cfg.jobs[name]
            log.info("  %s at %s%s", name, ",".join(t.strftime("%H:%M") for t in job.times),
                     "" if job.days is None else " on " + ",".join(
                         k for k, v in _DAY_NAMES.items() if v in job.days))
        while True:
            try:
                tick(cfg, state, datetime.now(UTC), clock=lambda: datetime.now(UTC),
                     recollect=run_recollect)
            except Exception:  # noqa: BLE001 - the loop itself must survive (e.g. disk full)
                log.exception("scheduler tick failed; continuing")
            _time.sleep(cfg.tick_seconds)
    except KeyboardInterrupt:
        log.info("scheduler stopped (interrupt)")
        return 130
    except StopRequested:
        log.info("scheduler stopped (SIGTERM)")
        return 0
    finally:
        lock.release()
        if prev_sigterm is not None:
            import signal
            signal.signal(signal.SIGTERM, prev_sigterm)


__all__ = ["run", "Job", "SchedulerConfig", "load_config", "latest_slot", "next_slot",
           "is_due", "tick", "run_job", "SchedulerLock", "LockHeld", "pid_alive",
           "load_state", "save_state", "seed_state_from_history", "RUNNERS", "ime_window",
           "lock_owner_alive", "StopRequested", "install_signal_handlers", "run_recollect",
           "job_off", "skip_off", "source_on"]
