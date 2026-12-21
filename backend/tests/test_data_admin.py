"""Data admin: password change, source inventory, auto switches, backup + reset, re-collect
jobs and own-file imports (temporary database; collectors run on mocked transports)."""
from __future__ import annotations

import re
import csv
import io
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from orechain.api import auth
from orechain.api.app import create_app
from orechain.core import clock, config
from orechain.core.security import hash_password, verify_password
from orechain.dataadmin import DataAdminError, imecodes, jobs, switches
from orechain.dataadmin import imports as imp
from orechain.metrics import invalidate_cache
from orechain.models import (ApiToken, AuditLog, CodalLetter, CollectorRun, Company, CompanyMonth,
                             DataImport, FxRate, ImeTrade, MappingRule, MktSeries, PriceObs,
                             Product, RawDocument, User)

PW = "correct-horse-1"
FIX = Path(__file__).parent / "fixtures"
IME_FILE = FIX / "ime_trade_report_1405-09-30.csv"
DAY = date(2026, 12, 21)          # 1405/09/30, the fixture's trade day
NOW = "2026-12-21T12:00:00Z"


@pytest.fixture
def env(seeded_session, tmp_settings, tmp_path, monkeypatch):
    monkeypatch.setenv("ORECHAIN_BACKUP_DIR", str(tmp_path / "backups"))
    monkeypatch.setattr(jobs, "MIN_INTERVAL_S", 0.0)
    invalidate_cache()
    auth.THROTTLE.clear()
    s = seeded_session
    s.add_all([User(username="ed", password_hash=hash_password(PW), role="editor", active=True),
               User(username="vi", password_hash=hash_password(PW), role="viewer", active=True)])
    s.commit()
    yield s
    invalidate_cache()
    auth.THROTTLE.clear()


def client(user: str | None = "ed") -> TestClient:
    c = TestClient(create_app(host="127.0.0.1"))
    if user:
        assert c.post("/api/login", json={"username": user, "password": PW}).status_code == 200
    return c


def count(s, model, *where) -> int:
    s.expire_all()
    return s.scalar(select(func.count()).select_from(model).where(*where)) or 0


def upload(c: TestClient, source: str, content: bytes, name: str, dry: bool = True):
    return c.post(f"/api/admin/data/import?source={source}&dry_run={'true' if dry else 'false'}",
                  files={"file": (name, content, "text/csv")})


# --- password ------------------------------------------------------------------------------

def test_cli_passwd(env, monkeypatch, capsys):
    from orechain.cli import main
    answers: list[str] = []
    monkeypatch.setattr("getpass.getpass", lambda prompt="": answers.pop(0))
    assert main(["user", "passwd", "nobody"]) == 1
    assert "no such user" in capsys.readouterr().err
    answers[:] = ["new-password-1", "new-password-2"]
    assert main(["user", "passwd", "ed"]) == 1
    assert "do not match" in capsys.readouterr().err
    answers[:] = ["short", "short"]
    assert main(["user", "passwd", "ed"]) == 1
    assert "at least 8" in capsys.readouterr().err
    env.expire_all()
    assert verify_password(PW, env.scalar(select(User).where(User.username == "ed")).password_hash)
    answers[:] = ["new-password-1", "new-password-1"]
    assert main(["user", "passwd", "ed"]) == 0
    assert "password changed for ed" in capsys.readouterr().out
    assert count(env, AuditLog, AuditLog.action == "user.passwd") == 1
    c = TestClient(create_app(host="127.0.0.1"))
    assert c.post("/api/login", json={"username": "ed", "password": PW}).status_code == 401
    assert c.post("/api/login", json={"username": "ed",
                                      "password": "new-password-1"}).status_code == 200


def test_me_password(env):
    c, other = client(), client()
    r = c.post("/api/me/password", json={"current": "wrong", "new": "another-pass-9"})
    assert r.status_code == 403 and "نادرست" in r.json()["detail"]
    r = c.post("/api/me/password", json={"current": PW, "new": "short"})
    assert r.status_code == 422 and "8" in r.json()["detail"]
    r = c.post("/api/me/password", json={"current": PW, "new": "another-pass-9"})
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert other.get("/api/me").status_code == 200          # other sessions stay valid
    assert count(env, AuditLog, AuditLog.action == "user.password") == 1
    fresh = TestClient(create_app(host="127.0.0.1"))
    assert fresh.post("/api/login", json={"username": "ed", "password": PW}).status_code == 401
    assert fresh.post("/api/login", json={"username": "ed",
                                          "password": "another-pass-9"}).status_code == 200


# --- inventory and switches --------------------------------------------------------------

def _trade(s, gdate: date, symbol: str = "X-BSG194X-00", qty: float = 100.0, **kw) -> ImeTrade:
    from orechain.core.jalali import jym
    jy, jm = jym(gdate)
    t = ImeTrade(report_pk=kw.pop("report_pk", hash((gdate, symbol, qty)) & 0xFFFFFFF), gdate=gdate,
                 jdate=clock_jd(gdate), jyear=jy, jmonth=jm, goods_name=kw.pop("goods_name", "شمش"),
                 symbol=symbol, qty=qty, price_avg=kw.pop("price_avg", 900_000_000.0),
                 category=kw.pop("category", "1-1-1"), **kw)
    s.add(t)
    return t


def clock_jd(g: date) -> str:
    from orechain.core.jalali import jdate_str
    return jdate_str(g)


def _fx(s, gdate: date, kind: str, close: float) -> None:
    from orechain.core.jalali import jym
    jy, jm = jym(gdate)
    s.add(FxRate(gdate=gdate, kind=kind, jdate=clock_jd(gdate), jyear=jy, jmonth=jm, close=close))


def test_sources_inventory(env):
    from orechain.core.rawstore import save_raw
    _trade(env, date(2026, 11, 22), report_pk=1)
    _trade(env, date(2026, 12, 9), report_pk=2)
    _fx(env, date(2026, 12, 1), "free", 1_100_000)
    save_raw(env, "ime", "w1", b"x" * 1000)
    env.add(CollectorRun(collector="ime", window="1-1:1405/09/01-1405/09/30", status="ok",
                         rows=2, started_at=datetime(2026, 12, 20, 10, tzinfo=UTC),
                         finished_at=datetime(2026, 12, 20, 10, 5, tzinfo=UTC)))
    env.commit()
    assert client("vi").get("/api/admin/data/sources").status_code == 403
    rows = {r["source"]: r for r in client().get("/api/admin/data/sources").json()}
    assert list(rows) == ["ime", "codal", "fx", "global", "manual"]
    ime = rows["ime"]
    assert (ime["rows"], ime["first"], ime["last"]) == (2, "1405/09/01", "1405/09/18")
    assert (ime["raw_files"], ime["raw_bytes"]) == (1, 1000)
    assert ime["last_run"] == {"collector": "ime", "status": "ok",
                               "finished_at": "2026-12-20T10:05:00Z", "message": None,
                               "window": "1-1:1405/09/01-1405/09/30",
                               "started_at": "2026-12-20T10:00:00Z"}
    assert ime["auto"] is True and ime["job"] is None and ime["name_fa"] == "بورس کالا"
    assert (rows["fx"]["rows"], rows["fx"]["first"]) == (1, "1405/09/10")
    assert rows["codal"]["rows"] == 0 and rows["codal"]["first"] is None
    assert rows["manual"]["auto"] is False and rows["manual"]["last_run"] is None


def test_auto_switch_and_scheduler_skip(env, tmp_settings):
    from orechain import scheduler as sch
    c = client()
    r = c.put("/api/admin/data/sources/ime", json={"auto": False})
    assert r.status_code == 200 and r.json()["auto"] is False and r.json()["source"] == "ime"
    saved = json.loads((tmp_settings.data_dir / "settings.json").read_text(encoding="utf-8"))
    assert saved["auto"]["ime"] is False
    assert c.put("/api/admin/data/sources/manual", json={"auto": True}).status_code == 422
    assert c.put("/api/admin/data/sources/bogus", json={"auto": True}).status_code == 404
    assert count(env, AuditLog, AuditLog.action == "data.auto") == 1

    cfg = sch.load_config(env={}, data_dir=tmp_settings.data_dir, env_file=None)
    calls: list[str] = []
    runners = {n: (lambda n: lambda cfg, now: calls.append(n) or 0)(n) for n in sch.JOB_ORDER}
    state: dict = {}
    res = sch.tick(cfg, state, datetime(2026, 12, 2, 22, 30, tzinfo=sch.TEHRAN), runners=runners)
    assert "ime" not in calls and "ime" not in res and calls[0] == "fx"
    assert state["ime"]["last_status"] == "skipped: off"
    switches.set_auto("ime", True, tmp_settings.data_dir)
    assert sch.job_off("ime", cfg) is None


# --- reset ---------------------------------------------------------------------------------

def _some_data(s) -> None:
    from orechain.core.rawstore import save_raw
    _trade(s, date(2026, 12, 9), report_pk=11)
    _trade(s, date(2026, 12, 10), report_pk=12)
    _fx(s, date(2026, 12, 9), "free", 1_100_000)
    save_raw(s, "ime", "w1", b"ime raw")
    save_raw(s, "tgju", "free", b"fx raw")
    u = s.scalar(select(User).where(User.username == "ed"))
    s.add(ApiToken(user_id=u.id, name="t", token_hash="a" * 64, created_at=datetime.now(UTC)))
    s.add(AuditLog(username="x", action="before", at=datetime.now(UTC)))
    s.commit()


def test_reset_backs_up_and_keeps(env, tmp_settings, tmp_path):
    _some_data(env)
    kept = {m.__tablename__: count(env, m) for m in (User, ApiToken, MappingRule, MktSeries,
                                                     Product, Company)}
    c = client()
    r = c.post("/api/admin/data/reset", json={"source": "ime", "confirm": "fx"})
    assert r.status_code == 422 and count(env, ImeTrade) == 2
    r = c.post("/api/admin/data/reset", json={"source": "ime", "confirm": "ime"})
    assert r.status_code == 200, r.text
    out = r.json()
    # inside the project root this is "backups/<stamp>-reset-ime"; here ORECHAIN_BACKUP_DIR
    # points outside it, so the path is absolute
    backup = Path(out["backup"])
    assert out["ok"] is True and backup.parent == tmp_path / "backups"
    assert re.fullmatch(r"\d{8}-\d{6}-reset-ime", backup.name)
    assert out["deleted"]["ime_trade"] == 2 and out["deleted"]["raw_document"] == 1
    assert (backup / "app.db").is_file() and (backup / "manifest.json").is_file()
    moved = list((backup / "raw" / "ime").rglob("*.gz"))
    assert len(moved) == 1 and not (tmp_settings.raw_dir / "ime").exists()
    import sqlite3
    con = sqlite3.connect(backup / "app.db")
    assert con.execute("select count(*) from ime_trade").fetchone()[0] == 2
    con.close()
    assert count(env, ImeTrade) == 0 and count(env, FxRate) == 1
    assert count(env, RawDocument, RawDocument.source == "tgju") == 1
    assert {m.__tablename__: count(env, m) for m in (User, ApiToken, MappingRule, MktSeries,
                                                     Product, Company)} == kept
    assert count(env, AuditLog, AuditLog.action == "before") == 1
    a = env.scalar(select(AuditLog).where(AuditLog.action == "data.reset"))
    assert a.username == "ed" and "source=ime" in a.detail and "ime_trade" in a.detail
    # the symbol lookup survives in the data folder
    assert (tmp_settings.data_dir / imecodes.SEED_NAME).is_file()


def test_reset_backup_failure_deletes_nothing(env, monkeypatch):
    from orechain.dataadmin import backup, reset
    _some_data(env)

    def broken(label):
        raise backup.BackupFailed("disk full")
    monkeypatch.setattr(reset, "make_backup", broken)
    r = client().post("/api/admin/data/reset", json={"source": "all", "confirm": "all"})
    assert r.status_code == 500 and "disk full" in r.json()["detail"]
    assert count(env, ImeTrade) == 2 and count(env, FxRate) == 1 and count(env, RawDocument) == 2
    assert count(env, AuditLog, AuditLog.action == "data.reset") == 0


def test_reset_409_while_job_and_cli(env, monkeypatch, capsys):
    from orechain.cli import main
    _some_data(env)
    c = client()
    job = c.post("/api/admin/data/recollect", json={"source": "ime", "from": "1405/09"}).json()
    r = c.post("/api/admin/data/reset", json={"source": "ime", "confirm": "ime"})
    assert r.status_code == 409 and job["id"] in r.json()["detail"]
    assert c.post("/api/admin/data/reset", json={"source": "all", "confirm": "all"}
                  ).status_code == 409
    monkeypatch.setattr("builtins.input", lambda prompt="": "nope")
    assert main(["data", "reset", "--source", "fx"]) == 1 and count(env, FxRate) == 1
    monkeypatch.setattr("builtins.input", lambda prompt="": "fx")
    assert main(["data", "reset", "--source", "fx"]) == 0 and count(env, FxRate) == 0
    assert "deleted" in capsys.readouterr().out
    assert count(env, ImeTrade) == 2


# --- re-collect jobs ----------------------------------------------------------------------

def _ime_answer(rows: list[dict]) -> bytes:
    return json.dumps({"d": json.dumps(rows, ensure_ascii=False)}, ensure_ascii=False).encode()


class Ime:
    """Mock IME API: ``rows[(cat, from)]`` answered, empty otherwise; records requests."""

    def __init__(self, rows: dict | None = None, status: int = 200, body: bytes | None = None,
                 on_request=None):
        self.rows, self.status, self.body, self.on_request = rows or {}, status, body, on_request
        self.seen: list[tuple[int, str]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        b = json.loads(request.content)
        self.seen.append((b["Cat"], b["GregorianFromDate"]))
        if self.on_request:
            self.on_request(len(self.seen))
        if self.status != 200 or self.body is not None:
            return httpx.Response(self.status, content=self.body or b"")
        return httpx.Response(200, content=_ime_answer(self.rows.get((b["Cat"], b["GregorianFromDate"]), [])))


def test_recollect_queue_pickup_progress_cancel(env, tmp_settings):
    from orechain import scheduler as sch
    steel = json.loads(json.loads((FIX / "ime" / "steel_chain_1405_09.json").read_text("utf-8"))["d"])
    c = client()
    with clock.freeze(NOW):
        r = c.post("/api/admin/data/recollect", json={"source": "ime", "from": "1405/08"})
        assert r.status_code == 200, r.text
        job = r.json()
        assert job["id"].startswith("ime-20261221-") and job["status"] == "queued"
        assert job["from"] == "1405/08" and job["progress"]["unit"] == "window"
        assert c.post("/api/admin/data/recollect", json={"source": "ime"}).status_code == 409
        assert c.post("/api/admin/data/recollect", json={"source": "ime", "from": "1406/01"}
                      ).status_code == 422
        assert [j["id"] for j in c.get("/api/admin/data/jobs").json()] == [job["id"]]
        src = {r["source"]: r for r in c.get("/api/admin/data/sources").json()}
        assert src["ime"]["job"]["id"] == job["id"]

        # picked up by the scheduler; the owner cancels after the 2nd request
        cfg = sch.load_config(env={}, data_dir=tmp_settings.data_dir, env_file=None)
        api = Ime({(1, "1405/09/01"): steel},
                  on_request=lambda n: n == 2 and jobs.cancel(job["id"], "ed"))
        out = sch.run_recollect(cfg, httpx.MockTransport(api))
        assert out["status"] == "stopped" and out["message"] == jobs.CANCEL_MESSAGE
        assert out["progress"] == {"done": 2, "total": 6, "unit": "window"}
        assert len(api.seen) == 2 and api.seen[0] == (1, "1405/09/01")
        assert out["rows"] == 13 and count(env, ImeTrade) == 13

        # a new job runs to the end; cancel of a finished job changes nothing
        job2 = jobs.queue("ime", "1405/08", "ed")
        api = Ime({(1, "1405/09/01"): steel})
        done = jobs.run_pending(httpx.MockTransport(api), data_dir=tmp_settings.data_dir)
        assert done["status"] == "done" and done["progress"]["done"] == 6
        assert len(api.seen) == 6 and done["finished_at"]
        assert jobs.cancel(job2["id"], "ed")["status"] == "done"
        runs = count(env, CollectorRun, CollectorRun.collector == "ime")
        assert runs == 8

        # cancelled before it was picked up: shown stopped at once, no request made
        job3 = c.post("/api/admin/data/recollect", json={"source": "fx"}).json()
        r = c.post(f"/api/admin/data/jobs/{job3['id']}/cancel")
        assert r.status_code == 200 and r.json()["status"] == "stopped"
        assert c.post("/api/admin/data/jobs/nope/cancel").status_code == 404
        res = jobs.run_pending(httpx.MockTransport(lambda r: pytest.fail("no request")),
                               data_dir=tmp_settings.data_dir)
        assert res["status"] == "stopped"
        listed = c.get("/api/admin/data/jobs").json()
        assert [j["id"] for j in listed] == [job3["id"], job2["id"], job["id"]]
        assert all(not any(k.startswith("_") for k in j) for j in listed)


def test_recollect_refusal_stops_without_retry(env, tmp_settings):
    with clock.freeze(NOW):
        job = jobs.queue("ime", "1405/09", "ed")
        api = Ime(status=403)
        out = jobs.run_pending(httpx.MockTransport(api), data_dir=tmp_settings.data_dir)
        assert out["status"] == "stopped" and "403" in out["message"]
        assert len(api.seen) == 1
        run = env.scalar(select(CollectorRun).where(CollectorRun.collector == "ime"))
        assert run.status == "failed" and "refused" in run.error

        jobs.queue("ime", "1405/09", "ed")
        api = Ime(body=b"<html>captcha</html>")
        out = jobs.run_pending(httpx.MockTransport(api), data_dir=tmp_settings.data_dir)
        assert out["status"] == "stopped" and "not-data" in out["message"] and len(api.seen) == 1

        jobs.queue("fx", None, "ed")
        seen = []

        def tgju(request):
            seen.append(request.url)
            return httpx.Response(429)
        out = jobs.run_pending(httpx.MockTransport(tgju), data_dir=tmp_settings.data_dir)
        assert out["status"] == "stopped" and "429" in out["message"] and len(seen) == 1
        assert job["id"] != out["id"]


def test_recollect_fx_history(env, tmp_settings):
    pages = {slug: (FIX / "fx" / f"{slug}.json").read_bytes()
             for slug in ("price_dollar_rl", "nima_sell_usd")}

    def tgju(request):
        slug = request.url.path.rsplit("/", 1)[-1]
        return httpx.Response(200, content=pages[slug],
                              headers={"content-type": "application/json"})
    with clock.freeze(NOW):
        jobs.queue("fx", None, "ed")
        out = jobs.run_pending(httpx.MockTransport(tgju), data_dir=tmp_settings.data_dir)
    assert out["status"] == "done" and out["progress"]["done"] == 2 and out["rows"] > 0
    assert count(env, FxRate) == out["rows"]


def test_codal_job_waits_with_next_try_at(env, tmp_settings, monkeypatch):
    from orechain.collectors import codal_report as cr
    from orechain.collectors import codal_search as cs
    with clock.freeze(NOW):
        until = cr.enter_cooldown("captcha: test")
        job = jobs.queue("codal", "1404/01", "ed")
        assert "چند روز" in job["message"]
        out = jobs.run_pending(data_dir=tmp_settings.data_dir)
        assert out["status"] == "running" and out["next_try_at"] == clock.iso(until)
        assert "۲۴ ساعته" in out["message"] and "چند روز" in out["message"]
        assert jobs.next_due(tmp_settings.data_dir) is None
        assert jobs.active("codal", tmp_settings.data_dir)["id"] == job["id"]

    # cool-down over: one round fetches what Codal allows, then waits for the next round
    state = cr.load_state()
    state.pop("cooldown_until")
    cr.save_state(state)
    listed, fetched = [], [cr.FetchResult(fetched=30, remaining=12), cr.FetchResult(fetched=12)]
    monkeypatch.setattr(cs, "collect_company", lambda s, client, c, pages, since:
                        listed.append((c.ticker, since)))
    monkeypatch.setattr(cr, "fetch_queue", lambda s, client: fetched.pop(0))
    monkeypatch.setattr(jobs, "_codal_parse", lambda: None)
    t1 = datetime(2026, 12, 25, 8, tzinfo=UTC)
    with clock.freeze(t1):
        out = jobs.run_pending(data_dir=tmp_settings.data_dir)
    assert out["status"] == "running" and listed and listed[0][1] == (1404, 1)
    assert out["next_try_at"] == clock.iso(t1 + timedelta(hours=12))
    assert "چند روز" in out["message"]
    with clock.freeze(t1 + timedelta(hours=6)):
        assert jobs.next_due(tmp_settings.data_dir) is None
    n = len(listed)
    with clock.freeze(t1 + timedelta(hours=13)):
        out = jobs.run_pending(data_dir=tmp_settings.data_dir)
    assert out["status"] == "done" and len(listed) == n   # companies listed once

    jobs.queue("codal", None, "ed")

    def blocked(s, client):
        raise cr.CodalBlocked("rate_limited", "HTTP 429")
    monkeypatch.setattr(cr, "fetch_queue", blocked)
    out = jobs.run_pending(data_dir=tmp_settings.data_dir)
    assert out["status"] == "stopped" and "rate_limited" in out["message"]


# --- own files: IME ------------------------------------------------------------------------

def _benchmarks(s, code: str):
    pid = s.scalar(select(Product.id).where(Product.code == code))
    return list(s.scalars(select(ImeTrade).where(ImeTrade.product_id == pid,
                                                 ImeTrade.is_benchmark.is_(True),
                                                 ImeTrade.qty > 0)))


def test_ime_import_dry_run_apply_duplicate(env):
    content = IME_FILE.read_bytes()
    c = client()
    r = upload(c, "ime", content, "tableExport_2.csv")
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["dry_run"] is True and out["file"]["rows"] == 81
    assert out["file"]["sha256"].startswith("538785c9f3ca")
    assert out["detected"]["layout"] == "ime_trade_report" and out["detected"]["format"] == "csv"
    assert out["detected"]["columns"]["Price"] == "قیمت پایانی میانگین موزون"
    assert out["detected"]["columns"]["Tasvieh"] == "نوع تسویه"
    assert (out["inserted"], out["skipped"], out["chain_rows"], out["errors"]) == (34, 47, 34, [])
    assert sum(o["rows"] for o in out["outside_chain"]) == 47
    names = {o["goods_name"] for o in out["outside_chain"]}
    assert any("آلومینیوم" in n for n in names) and any("سیمان" in n for n in names)
    assert [(d["group"], d["action"], d["rows"]) for d in out["days"]] == [
        ("1-1", "insert", 31), ("1-49", "insert", 3)]
    assert len(out["preview"]) == 20 and out["preview"][0]["status"] == "new"
    assert {k: v["rows"] for k, v in out["products"].items()} == {
        "billet": 25, "pellet": 3, "hrc": 1, "rebar": 3, "wire_rod": 2}
    assert out["products"]["billet"]["benchmark_trades"] == 13
    assert out["products"]["billet"]["benchmark_tons"] == 28_325
    assert out["products"]["pellet"]["benchmark_trades"] == 1
    assert out["products"]["hrc"]["benchmark_trades"] == 0
    assert count(env, ImeTrade) == 0 and count(env, DataImport) == 0
    assert count(env, RawDocument) == 0

    r = upload(c, "ime", content, "tableExport_2.csv", dry=False)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["dry_run"] is False and out["inserted"] == 34 and out["import_id"]
    by_code = dict(env.execute(select(Product.code, func.count()).join(
        ImeTrade, ImeTrade.product_id == Product.id).group_by(Product.code)).all())
    assert by_code == {"billet": 25, "pellet": 3, "hrc": 1, "rebar": 3, "wire_rod": 2}
    assert count(env, ImeTrade) == 34
    assert count(env, ImeTrade, ImeTrade.import_id == out["import_id"],
                 ImeTrade.row_ref.is_not(None)) == 34
    rebar = env.scalars(select(ImeTrade).join(Product, Product.id == ImeTrade.product_id)
                        .where(Product.code == "rebar")).all()
    assert {t.category for t in rebar} == {"1-1-2682"}
    billet = _benchmarks(env, "billet")
    tons = sum(t.qty for t in billet)
    vwap = sum(t.qty * t.price_avg for t in billet) / tons
    assert (len(billet), tons, round(vwap)) == (13, 28_325, 943_653_159)
    assert round(vwap / 1000) == 943_653
    # «نوع تسویه» is stored; cash-paid and credit-allowed lots are separate groups
    assert {t.settlement for t in billet} == {"نقدی", "نقدی / اعتباری"}
    groups = {}
    for t in billet:
        g = groups.setdefault(t.settlement, [0.0, 0.0, 0])
        g[0] += t.qty
        g[1] += t.qty * t.price_avg
        g[2] += 1
    cash, credit = groups["نقدی"], groups["نقدی / اعتباری"]
    assert (cash[0], round(cash[1] / cash[0])) == (26_325, 934_156_647)
    assert (credit[0], round(credit[1] / credit[0]), credit[2]) == (2_000, 1_068_651_000, 1)
    pellet = _benchmarks(env, "pellet")
    assert len(pellet) == 1
    p = pellet[0]
    assert (p.qty, p.price_avg, p.contract_type) == (35_000, 220_228_000, "نقدی (مچینگ)")
    assert "چادرملو" in p.producer and p.report_pk < 0
    assert len(_benchmarks(env, "wire_rod")) == 2 and _benchmarks(env, "hrc") == []
    unsold = env.scalar(select(ImeTrade).where(ImeTrade.qty == 0).limit(1))
    assert unsold is None or unsold.price_avg is None
    di = env.scalar(select(DataImport))
    assert (di.source, di.file_name, di.inserted, di.skipped) == ("ime", "tableExport_2.csv", 34, 47)
    doc = env.get(RawDocument, di.raw_document_id)
    assert doc.source == "import_ime" and doc.sha256 == di.sha256
    assert count(env, AuditLog, AuditLog.action == "data.import.ime") == 1

    # the dashboard sees the month
    series = c.get("/api/series/prices?products=billet,pellet&source=ime&from=1405/09&to=1405/09"
                   ).json()
    assert series["x"] == ["1405/09"]
    data = {s["key"]: s["data"][0] for s in series["series"]}
    # billet's headline group is cash-paid: the credit-allowed lot is not averaged in
    assert round(data["billet"]) == 934_156_647 and data["pellet"] == 220_228_000
    heads = {s["key"]: (s["settlement"], s["headline"]) for s in series["series"]}
    assert heads == {"billet": ("cash", True), "pellet": ("credit", True)}
    split = c.get("/api/series/prices?products=billet&source=ime&from=1405/09&to=1405/09"
                  "&settlement=split").json()
    got = {s["key"]: (s["data"][0], s["volume"][0], s["headline"]) for s in split["series"]}
    assert got == {"billet:cash": (934_156_647, 26_325, True),
                   "billet:credit": (1_068_651_000, 2_000, False)}
    assert split["breaks"] == []
    pv = c.get("/api/provenance?kind=price&product=billet&source=ime&ym=1405/09").json()
    assert pv["value"] == 934_156_647 and pv["evidence"]["count"] == 12
    assert {r["settlement"] for r in pv["evidence"]["rows"]} == {"نقدی"}
    assert pv["other_group"] == {"settlement": "credit", "settlement_fa": "با امکان پرداخت اعتباری",
                                 "price": 1_068_651_000, "qty_total": 2_000, "count": 1}
    assert "پرداخت نقدی" in pv["method_fa"] and "نقدی" in pv["method_fa"]
    pc = c.get("/api/provenance?kind=price&product=billet&source=ime&ym=1405/09"
               "&settlement=credit").json()
    assert pc["value"] == 1_068_651_000 and pc["other_group"]["price"] == 934_156_647
    assert pc["ref"]["settlement"] == "credit"
    pv = c.get("/api/provenance?kind=price&product=pellet&source=ime&day=1405/09/30").json()
    ev = pv["evidence"]
    assert ev["type"] == "import_file" and ev["source_type"] == "ime_trades"
    assert ev["file_name"] == "tableExport_2.csv" and ev["sha256"] == di.sha256
    assert ev["imported_by"] == "ed" and ev["rows"][0]["row_ref"]

    r = upload(c, "ime", content, "again.csv")
    assert r.status_code == 409 and "قبلاً" in r.json()["detail"]


def _edited(content: bytes, change) -> bytes:
    text = content.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))
    change(rows)
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\n").writerows(rows)
    return buf.getvalue().encode("utf-8")


def _col(rows, name):
    from orechain.core.textnorm import normalize_fa
    return [normalize_fa(h).replace(" ", "") for h in rows[0]].index(name.replace(" ", ""))


def test_ime_import_day_already_held_compares(env):
    content = IME_FILE.read_bytes()
    assert imp.import_file("ime", content, "a.csv", "ed", dry_run=False)["inserted"] == 34

    def change(rows):
        price, qty, sym = _col(rows, "قیمت پایانی میانگین موزون"), _col(rows, "حجم قرارداد"), \
            _col(rows, "نماد")
        hit = next(r for r in rows[1:] if r[sym].split("-")[1] == "BSG194X" and r[qty] != "0")
        hit[price] = "999,999"
        extra = list(hit)
        extra[qty], extra[price] = "500", "950,000"
        rows.append(extra)
    out = imp.import_file("ime", _edited(content, change), "b.csv", "ed", dry_run=True)
    assert out["inserted"] == 0 and out["unchanged"] == 33
    cmp = {d["group"]: d for d in out["compare"]}
    assert cmp["1-1"]["origin"] == "file" and len(cmp["1-1"]["different"]) == 1
    assert cmp["1-1"]["different"][0]["fields"] == ["price_avg"]
    assert len(cmp["1-1"]["only_in_file"]) == 1 and cmp["1-1"]["only_in_db"] == []
    assert cmp["1-49"]["equal"] == 3
    assert all("پشتیبان و پاک کردن" in d["message_fa"] for d in out["days"])
    assert not any(w in m for m in [*out["warnings"], *(d["message_fa"] for d in out["days"])]
                   for w in ("reset", "compare"))
    applied = imp.import_file("ime", _edited(content, change), "b.csv", "ed", dry_run=False)
    assert applied["inserted"] == 0 and count(env, ImeTrade) == 34
    checks = env.scalars(select(AuditLog).where(AuditLog.action == "ime.file_check")).all()
    assert len(checks) == 2 and any("different 1" in a.detail for a in checks)


def test_ime_import_day_collected_from_api_compares(env):
    raws = [imp.ime_raw(cells) for _, _, cells in _fixture_rows()]
    from orechain.collectors import ime
    from orechain.mapping.rules import load_rules
    codes = imecodes.lookup(env)
    chain = []
    for i, r in enumerate(raws):
        cat = codes.get(imecodes.code_of(r["Symbol"]) or "")
        if cat:
            chain.append({**r, "Category": cat, "xTalarReportPK": 5_000_000 + i})
    ime.upsert_trades(env, chain, load_rules(env, "ime"), None)
    env.commit()
    out = imp.import_file("ime", IME_FILE.read_bytes(), "a.csv", "ed", dry_run=True)
    assert out["inserted"] == 0 and out["unchanged"] == 34
    assert {d["origin"] for d in out["compare"]} == {"api"}
    assert all(not d["different"] and not d["only_in_file"] for d in out["compare"])


def _fixture_rows():
    from orechain.globaldata.reader import read_book
    sheets = read_book(IME_FILE.read_bytes(), IME_FILE.name)
    return imp._parse("ime", sheets, imp.IME_HEADERS, imp.IME_REQUIRED, imp.IME_NEED).rows


def test_ime_import_then_collector_replaces_file_rows(env):
    from orechain.collectors import ime
    from orechain.mapping.rules import load_rules
    out = imp.import_file("ime", IME_FILE.read_bytes(), "a.csv", "ed", dry_run=False)
    assert out["inserted"] == 34
    codes = imecodes.lookup(env)
    api_rows = []
    for i, (_, _, cells) in enumerate(_fixture_rows()):
        r = imp.ime_raw(cells)
        cat = codes.get(imecodes.code_of(r["Symbol"]) or "")
        if cat and cat.startswith("1-1-"):
            api_rows.append({**r, "Category": cat, "xTalarReportPK": 7_000_000 + i})
    assert len(api_rows) == 31

    class Http:
        def post(self, method, body):
            return _ime_answer(api_rows if body["Cat"] == 1 else [])
    ctx = ime._Ctx(Http(), load_rules(env, "ime"), force=True)
    assert ime.process_window(ctx, 1, 1, "1405/09/30", "1405/09/30") == "ok"
    assert count(env, ImeTrade) == 34
    assert count(env, ImeTrade, ImeTrade.import_id.is_(None)) == 31        # API rows now
    left = env.scalars(select(ImeTrade).where(ImeTrade.import_id.is_not(None))).all()
    assert len(left) == 3 and {t.category[:4] for t in left} == {"1-49"}
    a = env.scalar(select(AuditLog).where(AuditLog.action == "ime.replace_file_rows"))
    assert a.username == "collector" and "replaced 31 file rows for 1-1 on 1405/09/30" in a.detail
    # the iron-ore window answered empty: its file rows stay
    assert ime.process_window(ctx, 1, 49, "1405/09/30", "1405/09/30") in ("ok", "empty")
    assert count(env, ImeTrade, ImeTrade.import_id.is_not(None)) == 3


def test_ime_import_unknown_layout_and_xlsx(env):
    bad = "تاریخ,کالا,مقدار\n1405/09/30,شمش,100\n".encode()
    r = upload(client(), "ime", bad, "x.csv")
    assert r.status_code == 422
    d = r.json()["detail"]
    assert "ستون‌های یافت‌شده" in d and "«کالا»" in d and "«مقدار»" in d
    from openpyxl import Workbook
    wb = Workbook()
    for row in csv.reader(io.StringIO(IME_FILE.read_bytes().decode("utf-8-sig"))):
        wb.active.append([_num_or_text(v) for v in row])
    buf = io.BytesIO()
    wb.save(buf)
    out = imp.import_file("ime", buf.getvalue(), "report.xlsx", "ed", dry_run=True)
    assert out["detected"]["format"] == "xlsx" and out["inserted"] == 34 and out["errors"] == []
    assert out["skipped"] == 47


def test_ime_import_outside_chain_only(env):
    def keep_cement(rows):
        talar = _col(rows, "تالار")
        rows[1:] = [r for r in rows[1:] if "سیمان" in r[talar]]
    content = _edited(IME_FILE.read_bytes(), keep_cement)
    out = imp.import_file("ime", content, "cement.csv", "ed", dry_run=True)
    assert (out["chain_rows"], out["inserted"], out["skipped"]) == (0, 0, 6)
    with pytest.raises(DataAdminError) as e:
        imp.import_file("ime", content, "cement.csv", "ed", dry_run=False)
    assert e.value.status == 422 and count(env, DataImport) == 0


def _num_or_text(v: str):
    t = v.replace(",", "")
    try:
        return float(t) if t and t.replace(".", "", 1).isdigit() else v
    except ValueError:
        return v


def test_ime_code_lookup(env, tmp_settings):
    assert imecodes.code_of("KSC-BSG194X-00") == "BSG194X"
    assert imecodes.code_of("MBUAA03 E") is None
    assert imecodes.code_of("X-MBUAA03  E-1") == "MBUAA03 E"
    seed = imecodes.load_seed()
    assert len(seed) > 800
    look = imecodes.lookup(env)
    assert look["BSG194X"] == "1-1-1" and look["IMEX"] == imecodes.best(seed["IMEX"])
    for code in ("IMEX", "TMEX", "MBENE03E", "DRIBRI", "HRNNEEA3B", "HBENN03B"):
        assert len(seed[code]) > 1, code
    _trade(env, DAY, symbol="A-NEWCODE1-0", category="1-49-9", report_pk=99)
    env.commit()
    assert imecodes.lookup(env)["NEWCODE1"] == "1-49-9"
    info = imecodes.snapshot(env)
    assert Path(info["path"]).parent == tmp_settings.data_dir and info["from_db"] == 1
    env.execute(ImeTrade.__table__.delete())
    env.commit()
    assert imecodes.lookup(env)["NEWCODE1"] == "1-49-9"   # survives the wipe


# --- own files: FX and Codal ------------------------------------------------------------

def _xlsx(rows: list[list]) -> bytes:
    from openpyxl import Workbook
    wb = Workbook()
    for r in rows:
        wb.active.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_fx_import(env):
    c = client()
    t = c.get("/api/admin/data/template?source=fx")
    assert t.status_code == 200 and t.content[:2] == b"PK"
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(t.content))
    assert wb.sheetnames == ["data", "راهنما"] and wb["راهنما"].sheet_view.rightToLeft
    assert [c.value for c in wb["data"][1]] == ["date", "free", "nima"]
    _fx(env, date(2026, 12, 20), "free", 1_000_000)
    env.commit()
    content = "date,free,nima\n1405/09/29,\"1,150,000\",700000\n۱۴۰۵/۰۹/۳۰,1160000,\n" \
              "1405/13/01,5,5\n".encode()
    out = upload(c, "fx", content, "fx.csv").json()
    assert (out["inserted"], out["updated"], out["unchanged"]) == (2, 1, 0)
    assert len(out["errors"]) == 1 and out["errors"][0]["row"] == 4
    assert {p["status"] for p in out["preview"]} == {"new", "updated"}
    assert count(env, FxRate) == 1
    out = upload(c, "fx", content, "fx.csv", dry=False).json()
    assert out["inserted"] == 2 and out["updated"] == 1
    r = env.scalar(select(FxRate).where(FxRate.kind == "free", FxRate.jdate == "1405/09/29"))
    assert r.close == 1_150_000 and r.import_id == out["import_id"] and r.row_ref == "2"
    assert upload(c, "fx", content, "fx.csv").status_code == 409
    pv = c.get("/api/provenance?kind=fx&fx=free&day=1405/09/29").json()
    assert pv["evidence"]["type"] == "import_file" and pv["evidence"]["file_name"] == "fx.csv"
    assert upload(c, "fx", b"a,b\n1,2\n", "x.csv").status_code == 422
    empty = upload(c, "fx", _xlsx([["date", "free", "nima"]]), "empty.xlsx", dry=False)
    assert empty.status_code == 422


def test_codal_import(env):
    from orechain.parsers.codal.resolve import remap
    c = client()
    t = c.get("/api/admin/data/template?source=codal")
    assert t.status_code == 200
    assert c.get("/api/admin/data/template?source=ime").status_code == 422
    comp = env.scalar(select(Company).where(Company.ticker == "فخوز"))
    billet = env.scalar(select(Product).where(Product.code == "billet"))
    env.add(CompanyMonth(company_id=comp.id, product_id=billet.id, raw_name="شمش فولادی",
                         market="domestic", jyear=1405, jmonth=8, sales_qty=1000,
                         sales_amount=900_000, rate=900_000_000, derivation="month_column"))
    env.commit()
    rows = [["company", "month", "product", "market", "tonnage", "amount_rial", "prod_tonnage",
             "note"],
            ["فخوز", "1405/08", "billet", "domestic", 250_000, 230_000_000_000_000, 260_000,
             "اصلاحیه"],
            ["فخوز", "1405/08", "شمش (بیلت/بلوم)", "export", 50_000, 40_000_000_000_000, None,
             None],
            ["ناشناس", "1405/08", "billet", "domestic", 1, 1, None, None],
            ["فخوز", "1405/8", "billet", "inland", 1, 1, None, None]]
    content = _xlsx(rows)
    out = upload(c, "codal", content, "codal.xlsx").json()
    assert out["detected"]["layout"] == "codal_months" and out["detected"]["format"] == "xlsx"
    assert out["inserted"] == 2 and out["replaced_codal_rows"] == 1 and len(out["errors"]) == 2
    assert {e["row"] for e in out["errors"]} == {4, 5}
    out = upload(c, "codal", content, "codal.xlsx", dry=False).json()
    rows_db = env.scalars(select(CompanyMonth).where(CompanyMonth.company_id == comp.id)).all()
    assert len(rows_db) == 2 and all(r.import_id == out["import_id"] for r in rows_db)
    dom = next(r for r in rows_db if r.market == "domestic")
    assert dom.sales_qty == 250_000 and dom.sales_amount == 230_000_000
    assert dom.rate == 920_000_000 and dom.prod_qty == 260_000 and "اصلاحیه" in dom.check_note
    assert dom.letter_id is None and dom.raw_name == "billet"
    remap(env)
    env.commit()
    assert env.get(CompanyMonth, dom.id).product_id == billet.id
    pv = c.get("/api/provenance?kind=codal&ticker=فخوز&ym=1405/08&product=billet").json()
    assert pv["value"] == 920_000_000 and pv["evidence"]["type"] == "import_file"
    assert pv["evidence"]["source_type"] == "codal_letter"
    assert upload(c, "codal", content, "codal.xlsx").status_code == 409
    assert upload(c, "codal", b"foo,bar\n", "x.csv").status_code == 422
    assert c.get("/api/admin/data/imports?source=codal").json()[0]["file_name"] == "codal.xlsx"


def test_codal_rebuild_keeps_imported_rows(env):
    from orechain.parsers.codal.resolve import resolve_company
    comp = env.scalar(select(Company).where(Company.ticker == "فخوز"))
    out = imp.import_file("codal", _xlsx([
        ["company", "month", "product", "market", "tonnage", "amount_rial"],
        ["فخوز", "1405/08", "billet", "domestic", 10, 9_000_000_000]]), "c.xlsx", "ed",
        dry_run=False)
    assert out["inserted"] == 1
    resolve_company(env, comp)
    env.commit()
    kept = env.scalars(select(CompanyMonth).where(CompanyMonth.company_id == comp.id)).all()
    assert [(r.raw_name, r.import_id) for r in kept] == [("billet", out["import_id"])]


def test_import_refusals(env):
    c = client()
    assert upload(c, "global", b"x", "x.csv").status_code == 422
    assert upload(c, "manual", b"x", "x.csv").status_code == 422
    assert client("vi").post("/api/admin/data/import?source=fx",
                             files={"file": ("x.csv", b"date,free\n", "text/csv")}
                             ).status_code == 403
    assert upload(c, "fx", b"", "empty.csv").status_code in (400, 422)
    with pytest.raises(DataAdminError) as e:
        imp.import_file("fx", b"date;free\n1405/09/01;-5\n", "neg.csv", "ed", dry_run=False)
    assert e.value.status == 422


def test_cli_data_commands(env, capsys, tmp_settings, tmp_path, monkeypatch):
    from orechain.cli import main
    assert main(["data", "sources"]) == 0
    assert "ime" in capsys.readouterr().out
    assert main(["data", "recollect", "--source", "fx", "--from", "1404/01"]) == 0
    line = capsys.readouterr().out
    assert line.startswith("fx-") and "queued" in line
    assert main(["data", "recollect", "--source", "fx"]) == 1
    assert "409" in capsys.readouterr().err
    assert main(["data", "jobs"]) == 0 and "queued" in capsys.readouterr().out
    job_id = jobs.list_jobs()[0]["id"]
    assert main(["data", "cancel", job_id]) == 0 and "stopped" in capsys.readouterr().out
    assert main(["data", "import", "--source", "ime", str(IME_FILE)]) == 0
    assert '"inserted": 34' in capsys.readouterr().out and count(env, ImeTrade) == 0
    assert main(["data", "import", "--source", "ime", str(IME_FILE), "--apply"]) == 0
    capsys.readouterr()
    assert count(env, ImeTrade) == 34
    seed = tmp_path / "seed.yaml"
    monkeypatch.setattr(imecodes, "seeds_path", lambda seeds_dir=None: seed)
    assert main(["data", "ime-categories"]) == 0
    assert "34 from ime_trade" not in capsys.readouterr().out
    text = seed.read_text(encoding="utf-8")
    assert '"BSG194X": {"1-1-1": ' in text and text.startswith("# IME commodity code")


def test_migration_0004(tmp_settings):
    import sqlalchemy as sa
    from alembic import command
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from orechain.cli import alembic_config
    from orechain.core import db
    from orechain.models import Base
    cfg = alembic_config()
    cfg.attributes["configure_logger"] = False
    command.upgrade(cfg, "head")
    engine = db.get_engine()

    def cols(table):
        return {c["name"] for c in sa.inspect(engine).get_columns(table)}
    assert "data_import" in sa.inspect(engine).get_table_names()
    for t in ("ime_trade", "company_month", "fx_rate"):
        assert {"import_id", "row_ref"} <= cols(t)
    with engine.connect() as conn:
        mc_ = MigrationContext.configure(conn, opts={"compare_type": True})
        assert compare_metadata(mc_, Base.metadata) == []
    command.downgrade(cfg, "0003")
    assert "data_import" not in sa.inspect(engine).get_table_names()
    assert "import_id" not in cols("ime_trade")
    command.upgrade(cfg, "head")
    assert "import_id" in cols("fx_rate")
