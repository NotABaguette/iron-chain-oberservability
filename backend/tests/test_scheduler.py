"""Scheduler: due-time logic, catch-up, failure isolation, lock. Collectors are stubbed."""
from __future__ import annotations

import argparse
import json
import logging
import os
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from orechain import scheduler as sch
from orechain.scheduler import TEHRAN


def T(y, mo, d, h, mi=0):
    """Tehran wall-clock time (aware)."""
    return datetime(y, mo, d, h, mi, tzinfo=TEHRAN)


# 2026-12-02 is a Wednesday, 2026-12-03 Thursday, 2026-12-05 Saturday.
WED, THU, FRI, SAT = (2026, 12, 2), (2026, 12, 3), (2026, 12, 4), (2026, 12, 5)


@pytest.fixture
def cfg(tmp_path):
    return sch.load_config(env={}, data_dir=tmp_path, env_file=None)


class Stubs:
    """Runner table recording calls; ``behaviour[name]`` is a return value or an exception."""

    def __init__(self, **behaviour):
        self.calls: list[str] = []
        self.behaviour = behaviour

    def runners(self):
        def make(name):
            def runner(cfg, now):
                self.calls.append(name)
                b = self.behaviour.get(name, 0)
                if isinstance(b, BaseException):
                    raise b
                print(f"{name} collected")
                return b
            return runner
        return {n: make(n) for n in sch.JOB_ORDER}


def test_config_defaults_and_env(tmp_path):
    c = sch.load_config(env={}, data_dir=tmp_path, env_file=None)
    assert c.enabled == ("fx", "ime", "codal", "map", "audit", "global")
    assert [t.strftime("%H:%M") for t in c.jobs["fx"].times] == ["09:30", "13:30", "17:30"]
    assert [t.strftime("%H:%M") for t in c.jobs["audit"].times] == ["23:00"]
    assert c.jobs["audit"].days is None and c.audit_refetch == 5
    assert c.jobs["ime"].days == frozenset({5, 6, 0, 1, 2})  # Sat-Wed
    assert c.ime_lookback_days == 7 and c.ime_cats is None
    c = sch.load_config(env={"ORECHAIN_SCHED_FX_TIMES": "08:00, 20:15",
                             "ORECHAIN_SCHED_JOBS": "map,fx",
                             "ORECHAIN_SCHED_IME_DAYS": "all",
                             "ORECHAIN_SCHED_IME_CATS": "1-1,49"},
                        data_dir=tmp_path, env_file=None)
    assert [t.strftime("%H:%M") for t in c.jobs["fx"].times] == ["08:00", "20:15"]
    assert c.enabled == ("fx", "map")  # always run in pipeline order
    assert c.jobs["ime"].days is None and c.ime_cats == ("1-1", "49")
    with pytest.raises(ValueError):
        sch.load_config(env={"ORECHAIN_SCHED_JOBS": "fx,bogus"}, data_dir=tmp_path,
                        env_file=None)


def test_latest_and_next_slot(cfg):
    fx, ime = cfg.jobs["fx"], cfg.jobs["ime"]
    assert sch.latest_slot(fx, T(*WED, 10, 0)) == T(*WED, 9, 30)
    assert sch.latest_slot(fx, T(*WED, 9, 0)) == T(*(2026, 12, 1), 17, 30)  # previous day
    assert sch.next_slot(fx, T(*WED, 10, 0)) == T(*WED, 13, 30)
    # works from a UTC clock: 06:00 UTC = 09:30 Tehran
    assert sch.latest_slot(fx, datetime(2026, 12, 2, 6, 0, tzinfo=UTC)) == T(*WED, 9, 30)
    # IME trades Sat-Wed: on Thursday/Friday the latest slot is Wednesday evening
    assert sch.latest_slot(ime, T(*FRI, 23, 0)) == T(*WED, 19, 0)
    assert sch.next_slot(ime, T(*THU, 8, 0)) == T(*SAT, 19, 0)


def test_due_logic(cfg):
    fx, ime = cfg.jobs["fx"], cfg.jobs["ime"]
    assert sch.is_due(fx, T(*WED, 10, 0), {})[0]  # never run
    state = {"fx": {"last_attempt": T(*WED, 9, 35).isoformat()}}
    assert not sch.is_due(fx, T(*WED, 13, 0), state)[0]
    assert sch.is_due(fx, T(*WED, 13, 31), state)[0]
    state = {"ime": {"last_attempt": T(*WED, 19, 20).isoformat()}}
    assert not sch.is_due(ime, T(*THU, 19, 30), state)[0]  # no trading on Thursday
    assert not sch.is_due(ime, T(*FRI, 19, 30), state)[0]
    assert sch.is_due(ime, T(*SAT, 19, 1), state)[0]
    # naive timestamps (as SQLite returns them) are read as UTC
    state = {"fx": {"last_attempt": "2026-12-02T06:10:00"}}  # 09:40 Tehran
    assert not sch.is_due(fx, T(*WED, 13, 0), state)[0]


def test_map_runs_after_successful_collection(cfg):
    m = cfg.jobs["map"]
    state = {"map": {"last_attempt": T(*WED, 22, 5).isoformat()}}
    assert not sch.is_due(m, T(*THU, 9, 0), state)[0]
    state["codal"] = {"last_success": T(*THU, 8, 40).isoformat()}
    due, reason = sch.is_due(m, T(*THU, 9, 0), state)
    assert due and "codal" in reason
    # a failed collection (no newer last_success) does not trigger it
    state["map"]["last_attempt"] = T(*THU, 9, 0).isoformat()
    state["codal"]["last_attempt"] = T(*THU, 20, 40).isoformat()
    assert not sch.is_due(m, T(*THU, 21, 0), state)[0]


def test_tick_runs_due_jobs_in_order_and_saves_state(cfg):
    stubs = Stubs()
    state: dict = {}
    res = sch.tick(cfg, state, T(*WED, 22, 30), runners=stubs.runners())
    assert stubs.calls == ["fx", "ime", "codal", "map", "audit", "global"]
    assert res == {"fx": True, "ime": True, "codal": True, "map": True, "audit": True,
                   "global": True}
    saved = json.loads(cfg.state_path.read_text(encoding="utf-8"))
    assert saved["ime"]["last_status"] == "ok" and "last_success" in saved["ime"]
    # same moment again (e.g. the next tick a minute later): nothing is due
    stubs.calls.clear()
    assert sch.tick(cfg, state, T(*WED, 22, 31), runners=stubs.runners()) == {}
    assert stubs.calls == []


def test_catch_up_after_downtime_runs_each_job_once(cfg):
    stubs = Stubs()
    state = {n: {"last_attempt": T(*(2026, 11, 28), 23, 0).isoformat(),
                 "last_success": T(*(2026, 11, 28), 23, 0).isoformat()} for n in sch.JOB_ORDER}
    sch.save_state(cfg.state_path, state)
    # "restart" three days later at 12:00: many slots were missed
    state = sch.load_state(cfg.state_path)
    now = T(*(2026, 12, 1), 12, 0)
    sch.tick(cfg, state, now, runners=stubs.runners())
    # each once, not per missed slot
    assert stubs.calls == ["fx", "ime", "codal", "map", "audit", "global"]
    for minute in range(1, 30):
        sch.tick(cfg, state, now + timedelta(minutes=minute), runners=stubs.runners())
    assert stubs.calls == ["fx", "ime", "codal", "map", "audit", "global"]
    # a restart right after does not re-run anything
    state = sch.load_state(cfg.state_path)
    sch.tick(cfg, state, now + timedelta(minutes=31), runners=stubs.runners())
    assert len(stubs.calls) == 6
    # next fx slot (13:30) runs fx only
    sch.tick(cfg, state, T(*(2026, 12, 1), 13, 31), runners=stubs.runners())
    assert stubs.calls[6:] == ["fx"]


def test_failure_is_isolated_and_retried_at_next_slot(cfg, caplog):
    stubs = Stubs(fx=RuntimeError("TGJU down"), ime=1, codal=SystemExit(3))
    state: dict = {}
    with caplog.at_level(logging.INFO):
        res = sch.tick(cfg, state, T(*WED, 20, 0), runners=stubs.runners())
    assert res == {"fx": False, "ime": False, "codal": False, "map": True, "audit": True,
                   "global": True}
    assert stubs.calls == ["fx", "ime", "codal", "map", "audit", "global"]
    assert state["fx"]["last_status"] == "failed"
    assert "RuntimeError: TGJU down" in state["fx"]["last_error"]
    assert state["ime"]["last_error"] == "returned 1"
    assert "SystemExit" in state["codal"]["last_error"]
    assert "last_success" not in state["fx"]
    assert "TGJU down" in caplog.text and "retried at the next slot" in caplog.text
    assert "ime collected" in caplog.text  # printed collector output goes to the log
    # not retried in a tight loop
    stubs.calls.clear()
    sch.tick(cfg, state, T(*WED, 20, 10), runners=stubs.runners())
    assert stubs.calls == []
    # at 22:00 codal's 20:30 slot has passed (retry, fails again); map's own slot runs
    # although the collections failed
    sch.tick(cfg, state, T(*WED, 22, 0), runners=stubs.runners())
    assert stubs.calls == ["codal", "map", "global"]  # global's 21:00 slot has passed too
    # retried at the next slot, and success clears the error
    stubs.behaviour = {}
    stubs.calls.clear()
    sch.tick(cfg, state, T(*THU, 9, 31), runners=stubs.runners())
    assert stubs.calls == ["fx", "codal", "map", "audit"]  # map follows the successful codal
    assert state["fx"]["last_status"] == "ok" and "last_error" not in state["fx"]


def test_state_seeded_from_collector_run_history(db_engine, tmp_settings):
    from orechain.core.db import session_scope
    from orechain.models import CollectorRun
    cfg = sch.load_config(env={}, data_dir=tmp_settings.data_dir, env_file=None)
    started = T(*WED, 9, 40).astimezone(UTC)
    with session_scope() as s:
        s.add(CollectorRun(collector="fx_tgju", window="x", status="ok", rows=1,
                           started_at=started))
        s.add(CollectorRun(collector="codal_parse", window="all", status="failed", rows=0,
                           started_at=started))
    state = sch.seed_state_from_history({}, cfg.jobs)
    assert set(state) == {"fx", "codal"}
    assert not sch.is_due(cfg.jobs["fx"], T(*WED, 13, 0), state)[0]
    assert sch.is_due(cfg.jobs["ime"], T(*WED, 20, 0), state)[0]
    assert "last_success" not in state["codal"]
    # existing state is never overwritten
    assert sch.seed_state_from_history({"fx": {"last_attempt": "x"}}, cfg.jobs)["fx"] == \
        {"last_attempt": "x"}


def test_job_wiring_calls_collectors(cfg, monkeypatch):
    from orechain.collectors import codal_search, fx_tgju, ime
    from orechain.mapping import apply
    from orechain.parsers import codal as codal_parser
    seen: dict[str, argparse.Namespace] = {}

    def rec(name, rc=0):
        def f(args):
            seen[name] = args
            return rc
        return f
    monkeypatch.setattr(fx_tgju, "run", rec("fx"))
    monkeypatch.setattr(ime, "run", rec("ime"))
    monkeypatch.setattr(codal_search, "run", rec("codal_search", 3))  # e.g. cool-down
    monkeypatch.setattr(codal_parser, "run", rec("codal_parse"))
    monkeypatch.setattr(apply, "run", rec("map"))
    now = T(*SAT, 19, 0)
    assert sch.RUNNERS["fx"](cfg, now) == 0 and seen["fx"].full is False
    sch.RUNNERS["ime"](cfg, now)
    a = seen["ime"]
    assert (a.date_from, a.date_to, a.force, a.cats) == ("1405/09/08", "1405/09/14", True, None)
    assert sch.RUNNERS["codal"](cfg, now) == 3
    assert "codal_parse" in seen and seen["codal_parse"].reparse is False  # parse still runs
    sch.RUNNERS["map"](cfg, now)
    assert seen["map"].source is None


def test_audit_job_daily_at_23_and_wiring(tmp_path, monkeypatch):
    import orechain.audit as audit
    cfg = sch.load_config(env={}, data_dir=tmp_path, env_file=None)
    job = cfg.jobs["audit"]
    # every day, Thursday and Friday included
    assert sch.latest_slot(job, T(*FRI, 23, 30)) == T(*FRI, 23, 0)
    assert sch.latest_slot(job, T(*THU, 22, 59)) == T(*WED, 23, 0)
    assert sch.next_slot(job, T(*THU, 8, 0)) == T(*THU, 23, 0)
    state = {"audit": {"last_attempt": T(*WED, 23, 5).isoformat()}}
    assert not sch.is_due(job, T(*THU, 22, 0), state)[0]
    assert sch.is_due(job, T(*THU, 23, 1), state)[0]
    seen = {}
    monkeypatch.setattr(audit, "run", lambda args: seen.setdefault("args", args) and 0)
    assert sch.RUNNERS["audit"](cfg, T(*THU, 23, 0)) == 0
    assert seen["args"].source is None and seen["args"].refetch == 5
    cfg = sch.load_config(env={"ORECHAIN_SCHED_AUDIT_TIMES": "02:15",
                               "ORECHAIN_SCHED_AUDIT_REFETCH": "0",
                               "ORECHAIN_SCHED_JOBS": "audit,fx"},
                          data_dir=tmp_path, env_file=None)
    assert [t.strftime("%H:%M") for t in cfg.jobs["audit"].times] == ["02:15"]
    assert cfg.enabled == ("fx", "audit") and cfg.audit_refetch == 0
    seen.clear()
    sch.RUNNERS["audit"](cfg, T(*THU, 2, 15))
    assert seen["args"].refetch == 0


def test_lock(tmp_path):
    path = tmp_path / "scheduler.lock"
    a = sch.SchedulerLock(path)
    a.acquire()
    assert json.loads(path.read_text(encoding="utf-8"))["pid"] == os.getpid()
    # another process holding it
    path.write_text(json.dumps({"pid": 424242}), encoding="utf-8")
    b = sch.SchedulerLock(path, is_alive=lambda pid: True)
    with pytest.raises(sch.LockHeld) as exc:
        b.acquire()
    assert exc.value.pid == 424242
    # its holder died: stale lock replaced
    c = sch.SchedulerLock(path, is_alive=lambda pid: False)
    c.acquire()
    assert json.loads(path.read_text(encoding="utf-8"))["pid"] == os.getpid()
    c.release()
    assert not path.exists()
    # a freshly created, still empty lock file counts as held
    path.write_text("", encoding="utf-8")
    with pytest.raises(sch.LockHeld):
        sch.SchedulerLock(path).acquire()


def test_pid_alive():
    assert sch.pid_alive(os.getpid())
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    assert not sch.pid_alive(p.pid)


@pytest.fixture
def no_scheduler_handlers():
    yield
    root = logging.getLogger()
    for h in list(root.handlers):
        if getattr(h, "_orechain_scheduler", False):
            root.removeHandler(h)
            h.close()


def test_run_once_single_job(tmp_settings, monkeypatch, no_scheduler_handlers):
    stubs = Stubs(ime=1)
    monkeypatch.setattr(sch, "RUNNERS", stubs.runners())
    monkeypatch.setattr(sch, "seed_state_from_history", lambda state, jobs: state)
    data = tmp_settings.data_dir
    assert sch.run(argparse.Namespace(once=True, job="fx", status=False)) == 0
    assert stubs.calls == ["fx"]
    state = json.loads((data / "scheduler_state.json").read_text(encoding="utf-8"))
    assert state["fx"]["last_status"] == "ok"
    assert not (data / "scheduler.lock").exists()
    log_text = (data / "logs" / "scheduler.log").read_text(encoding="utf-8")
    assert "fx: ok" in log_text
    # --once: all enabled jobs; a failure gives exit code 1 but the rest still run
    stubs.calls.clear()
    assert sch.run(argparse.Namespace(once=True, job=None, status=False)) == 1
    assert stubs.calls == ["fx", "ime", "codal", "map", "audit", "global"]
    # refused while another live scheduler holds the lock
    (data / "scheduler.lock").write_text(json.dumps({"pid": 424242}), encoding="utf-8")
    monkeypatch.setattr(sch, "pid_alive", lambda pid: True)
    monkeypatch.setattr(sch.SchedulerLock.__init__, "__defaults__", (lambda pid: True,))
    stubs.calls.clear()
    assert sch.run(argparse.Namespace(once=True, job="fx", status=False)) == 1
    assert stubs.calls == []


def test_cli_scheduler_options():
    from orechain.cli import build_parser
    p = build_parser()
    a = p.parse_args(["scheduler", "--once", "--job", "fx"])
    assert a.once and a.job == "fx" and not a.status
    a = p.parse_args(["collect", "ime", "--from", "1405/09/01", "--to", "1405/09/07", "--force"])
    assert a.force is True
    assert p.parse_args(["scheduler", "--job", "audit"]).job == "audit"
    with pytest.raises(SystemExit):
        p.parse_args(["scheduler", "--job", "nope"])


def _started(proc: subprocess.Popen) -> subprocess.Popen:
    """Wait until the child has exec'd: until then /proc shows the parent's command line."""
    deadline = time.monotonic() + 10
    while b"time.sleep" not in Path(f"/proc/{proc.pid}/cmdline").read_bytes():
        assert time.monotonic() < deadline, "child process did not start"
        time.sleep(0.01)
    return proc


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="/proc check is Linux-only")
def test_stale_lock_with_reused_pid_is_replaced(tmp_path):
    path = tmp_path / "scheduler.lock"
    sleep = [sys.executable, "-c", "import time; time.sleep(30)"]
    other = _started(subprocess.Popen(sleep))
    # same folder name as an install in /opt/orechain, but not the scheduler (e.g. the web server)
    web = _started(subprocess.Popen(sleep + ["/opt/orechain/backend", "-m", "orechain", "serve"]))
    ours = _started(subprocess.Popen(sleep + ["-m", "orechain", "scheduler"]))
    try:
        assert sch.pid_alive(other.pid)
        assert not sch.lock_owner_alive(web.pid)
        assert not sch.lock_owner_alive(other.pid)  # alive, but not an orechain process
        assert sch.lock_owner_alive(ours.pid)
        path.write_text(json.dumps({"pid": other.pid}), encoding="utf-8")
        lock = sch.SchedulerLock(path)
        lock.acquire()
        assert json.loads(path.read_text(encoding="utf-8"))["pid"] == os.getpid()
        lock.release()
        path.write_text(json.dumps({"pid": ours.pid}), encoding="utf-8")
        with pytest.raises(sch.LockHeld):
            sch.SchedulerLock(path).acquire()
    finally:
        for p in (other, web, ours):
            p.kill()
            p.wait()


def test_tehran_time_zone():
    from datetime import timezone
    assert datetime(2026, 7, 1, tzinfo=TEHRAN).utcoffset() == timedelta(hours=3, minutes=30)
    assert datetime(2026, 1, 1, tzinfo=TEHRAN).utcoffset() == timedelta(hours=3, minutes=30)
    assert sch._tehran("No/Such_Zone") is sch.IRST
    assert isinstance(sch.IRST, timezone)


SIGTERM_CHILD = """
import argparse, sys, time
from orechain import scheduler as sch
def slow(cfg, now):
    print("job started", flush=True)
    sys.__stdout__.write("READY\\n"); sys.__stdout__.flush()
    time.sleep(60)
sch.RUNNERS = {"fx": slow}
sch.seed_state_from_history = lambda state, jobs: state
sys.exit(sch.run(argparse.Namespace(once=False, job=None, status=False)))
"""


@pytest.mark.skipif(os.name == "nt", reason="SIGTERM delivery is POSIX")
def test_sigterm_stops_loop_mid_job_and_frees_lock(tmp_path):
    import signal
    data = tmp_path / "data"
    env = {**os.environ, "ORECHAIN_DATA_DIR": str(data), "ORECHAIN_SCHED_JOBS": "fx",
           "ORECHAIN_SCHED_FX_TIMES": "00:00", "PYTHONIOENCODING": "utf-8"}
    env.pop("ORECHAIN_DATABASE_URL", None)
    p = subprocess.Popen([sys.executable, "-c", SIGTERM_CHILD], env=env, cwd=os.getcwd(),
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        assert p.stdout.readline().strip() == "READY"
        assert (data / "scheduler.lock").exists()
        p.send_signal(signal.SIGTERM)
        assert p.wait(timeout=20) == 0
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
    assert not (data / "scheduler.lock").exists()
    assert "scheduler stopped (SIGTERM)" in (data / "logs" / "scheduler.log").read_text(
        encoding="utf-8")
