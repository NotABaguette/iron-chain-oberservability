"""Data quality: completeness, Codal backfill, source health and ``GET /api/quality``."""
from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_api_auth import app_db, login  # noqa: F401  (fixture re-export)
from test_metrics_fixtures import add_cm, add_fx, add_trade

from orechain import audit
from orechain.api.app import create_app
from orechain.core.jalali import jdate_str, to_gregorian
from orechain.core.rawstore import save_raw
from orechain.metrics import quality as q
from orechain.models import CodalLetter, CollectorRun, Company

FIX = Path(__file__).parent / "fixtures"
CODAL_FIX = (FIX / "codal" / "fkhz_1405_08_1643680.html").read_bytes()
TODAY = date(2026, 12, 6)  # 1405/09/15
NOW = datetime(2026, 12, 6, 15, 0, tzinfo=UTC)
ISSUE_CODES = {"stale", "gap", "outlier", "parser_drift", "refetch_diff", "rate_mismatch",
               "identity", "unmapped", "thin", "cooldown", "format", "run_failed"}


def add_run(s, collector, window, status, rows, at, error=None):
    s.add(CollectorRun(collector=collector, window=window, status=status, rows=rows,
                       error=error, started_at=at, finished_at=at + timedelta(seconds=5)))


def row_of(rows, source, key):
    return next(r for r in rows if r["source"] == source and r["key"] == key)


def src(res, name):
    return next(x for x in res["sources"] if x["source"] == name)


def codes(entry):
    return [i["code"] for i in entry["issues"]]


# --- completeness ---------------------------------------------------------------------

def test_ime_completeness_gaps_inactive_and_cap(seeded_session):
    s = seeded_session
    for d in ("1405/01/10", "1405/03/10", "1405/05/10"):
        add_trade(s, "rebar", d, 1_000_000_000, 100)
    add_trade(s, "rebar", "1405/05/11", 1_000_000_000, 0)  # zero qty: not a price month
    add_trade(s, "scrap", "1390/01/10", 100_000_000, 100)
    add_trade(s, "scrap", "1390/03/10", 100_000_000, 100)
    add_trade(s, "billet", "1400/01/10", 500_000_000, 100)
    add_trade(s, "billet", "1405/09/02", 900_000_000, 100)  # current month has trades
    add_trade(s, "hrc", "1405/08/10", 900_000_000, 100, bench=False)  # not benchmark
    s.flush()
    rows = q.ime_completeness(s, TODAY)
    assert {r["key"] for r in rows} == {"rebar", "scrap", "billet"}
    r = row_of(rows, "ime", "rebar")
    assert (r["first"], r["last"], r["expected"], r["present"]) == ("1405/01", "1405/08", 8, 3)
    assert r["missing"] == ["1405/08", "1405/07", "1405/06", "1405/04", "1405/02"]
    assert r["pct"] == 37.5 and r["active"] is True and r["name_fa"] == "میلگرد"
    r = row_of(rows, "ime", "scrap")
    assert (r["first"], r["last"], r["expected"], r["missing"], r["active"]) == \
        ("1390/01", "1390/03", 3, ["1390/02"], False)
    r = row_of(rows, "ime", "billet")
    assert r["last"] == "1405/09" and r["expected"] == 69 and r["missing_count"] == 67
    assert len(r["missing"]) == q.MISSING_MAX and r["missing"][0] == "1405/08"


def test_fx_trading_days_from_the_data(db_session):
    s = db_session
    d = to_gregorian("1404/07/01")
    end = to_gregorian("1405/08/30")
    while d <= end:
        jd = jdate_str(d)
        thin = jd.startswith("1405/03/") and int(jd[8:]) > 10   # only 1405/03/01-10
        if d.weekday() != 4 and not thin:  # no Fridays
            add_fx(s, jd, 1_000_000)
        d += timedelta(days=1)
    add_fx(s, "1405/08/08", 1_000_000)  # a Friday (2026-10-30) now and then does no harm
    s.flush()
    pats = q.weekday_patterns([to_gregorian("1405/02/01") + timedelta(days=i) for i in range(70)
                               if (to_gregorian("1405/02/01") + timedelta(days=i)).weekday() != 4])
    assert pats[1405] == {5, 6, 0, 1, 2, 3}
    rows = q.fx_completeness(s, TODAY)
    r = row_of(rows, "fx", "free")
    assert r["unit"] == "day" and r["weekdays"] == [5, 6, 0, 1, 2, 3]
    assert r["first"] == "1404/07" and r["last"] == "1405/09"
    assert r["missing"][:2] == ["1405/09", "1405/03"] and r["missing_count"] == 2
    months = {m["ym"]: m for m in r["months"]}
    assert months["1405/08"]["expected"] == months["1405/08"]["present"]
    assert months["1405/09"]["present"] == 0 and months["1405/09"]["expected"] == 12  # to 09/14
    assert r["present"] <= r["expected"] and 0 < r["pct"] < 100


def test_codal_completeness_and_backfill(seeded_session):
    s = seeded_session
    fkhz = s.scalar(select(Company).where(Company.ticker == "فخوز"))
    doc = save_raw(s, "codal", "letter/1643680", CODAL_FIX)
    letters = [
        CodalLetter(tracing_no=1643680, company_id=fkhz.id, title="t", period_end="1405/08/30",
                    jyear=1405, jmonth=8, period_months=1, publish_dt="1405/09/04 13:38:49",
                    parse_status="parsed", raw_document_id=doc.id, url="/r?1"),
        CodalLetter(tracing_no=1600000, company_id=fkhz.id, title="t", period_end="1405/07/30",
                    jyear=1405, jmonth=7, period_months=1, publish_dt="1405/08/05 09:00:00",
                    parse_status="failed", url="/r?2"),                     # queued (error page)
        CodalLetter(tracing_no=1500000, company_id=fkhz.id, title="t", period_end="1405/05/31",
                    jyear=1405, jmonth=5, period_months=1, publish_dt="1405/06/05 09:00:00",
                    parse_status="needs_review", raw_document_id=doc.id, url="/r?3"),
        CodalLetter(tracing_no=1400000, company_id=fkhz.id, title="t", period_end="1405/04/31",
                    jyear=1405, jmonth=4, period_months=1, publish_dt="1405/05/05 09:00:00",
                    parse_status="failed", raw_document_id=doc.id, url="/r?4"),  # parse failed
        CodalLetter(tracing_no=1100, company_id=fkhz.id, title="t", period_end="1396/06/31",
                    jyear=1396, jmonth=6, period_months=1, publish_dt="1396/07/02 09:00:00",
                    parse_status="deferred"),
    ]
    s.add_all(letters)
    s.flush()
    add_cm(s, "فخوز", "billet", "بیلت", "domestic", "1405/06", qty=10, amount=10)
    add_cm(s, "فخوز", "billet", "بیلت", "domestic", "1405/08", qty=10, amount=10, letter=1643680)
    s.flush()
    rows = q.codal_completeness(s, TODAY)
    assert len(rows) == 1
    r = rows[0]
    assert (r["key"], r["name_fa"], r["first"], r["last"], r["expected"], r["present"]) == \
        ("فخوز", "فولاد خوزستان", "1405/06", "1405/08", 3, 2)
    assert r["missing"] == ["1405/07"]
    bf = {b["ticker"]: b for b in q.codal_backfill(s, TODAY)}
    assert len(bf) == 9
    b = bf["فخوز"]
    assert (b["first"], b["expected"], b["resolved"], b["queued"], b["failed"],
            b["needs_review"], b["deferred"]) == ("1405/06", 3, 2, 1, 1, 1, 1)
    assert b["identity"] == "confirmed" and b["codal_name"] == "فولاد خوزستان"
    o = bf["فولاد"]
    assert o["first"] is None and o["expected"] == 102 and o["identity"] == "unknown"
    assert o["codal_name"] is None and o["first_basis"] == "assumed"


# --- health ---------------------------------------------------------------------------

def test_health_stale_failed_runs_and_format(seeded_session, tmp_settings):
    s = seeded_session
    add_trade(s, "rebar", "1405/09/01", 1_000_000_000, 100)  # 2026-11-22
    add_fx(s, "1405/09/14", 1_000_000)
    old = NOW - timedelta(days=4)
    # IME: the newest window of group 1-1 came back empty although earlier ones had rows
    add_run(s, "ime", "1-1:1405/08/01-1405/08/30", "ok", 120, old)
    add_run(s, "ime", "1-49:1405/09/01-1405/09/07", "ok", 15, old + timedelta(minutes=1))
    add_run(s, "ime", "1-1:1405/09/01-1405/09/07", "empty", 0, old + timedelta(minutes=2),
            "zero rows in a window with ordinary trading days")
    # TGJU: latest free page had no parseable rows
    add_run(s, "fx_tgju", "free:recent", "ok", 60, NOW - timedelta(hours=10))
    add_run(s, "fx_tgju", "free:recent", "empty", 0, NOW - timedelta(hours=2), "no parseable rows")
    add_run(s, "fx_tgju", "nima:recent", "ok", 60, NOW - timedelta(hours=2))
    # Codal: report fetching hit a captcha
    add_run(s, "codal_search", "فخوز", "ok", 10, NOW - timedelta(hours=3))
    add_run(s, "codal_report", "فخوز", "failed", 2, NOW - timedelta(hours=3),
            "blocked: captcha page at https://www.codal.ir/Reports/Decision.aspx")
    s.flush()
    res = q.quality(s, today=TODAY, now=NOW, data_dir=tmp_settings.data_dir)
    ime = src(res, "ime")
    assert ime["status"] == "warn" and ime["last_date"] == "1405/09/01"
    stale = next(i for i in ime["issues"] if i["code"] == "stale" and i["detail"]["kind"] == "data")
    assert stale["level"] == "warn" and stale["detail"]["age_days"] == 14
    fmt = next(i for i in ime["issues"] if i["code"] == "format")
    assert fmt["detail"]["windows"][0]["group"] == "1-1" and fmt["level"] == "warn"
    assert any(i["code"] == "stale" and i["detail"]["kind"] == "collector" for i in ime["issues"])
    assert ime["last_run"]["status"] == "empty"  # finished without error: counts as a run
    assert ime["last_success"]["window"] == "1-1:1405/09/01-1405/09/07"
    fx = src(res, "fx")
    assert fx["status"] == "fail" and "format" in codes(fx) and "stale" not in codes(fx)
    codal = src(res, "codal")
    rf = next(i for i in codal["issues"] if i["code"] == "run_failed")
    assert "کپچا" in rf["message_fa"] and rf["detail"]["collector"] == "codal_report"
    assert codal["status"] == "empty"  # no resolved Codal month yet, issues still listed
    assert res["overall"] == "fail"
    for x in res["sources"]:
        for i in x["issues"]:
            assert i["code"] in ISSUE_CODES and i["level"] in ("warn", "fail")
            assert i["message_fa"] and isinstance(i["detail"], dict)
    # three times the threshold: fail
    later = q.quality(s, today=date(2026, 12, 20), now=NOW + timedelta(days=14),
                      data_dir=tmp_settings.data_dir)
    st = next(i for i in src(later, "ime")["issues"] if i["code"] == "stale")
    assert st["level"] == "fail" and src(later, "ime")["status"] == "fail"


def test_codal_cooldown_and_format_from_letters(seeded_session, tmp_settings):
    s = seeded_session
    fkhz = s.scalar(select(Company).where(Company.ticker == "فخوز"))
    doc = save_raw(s, "codal", "letter/x", b"<html>new layout</html>")
    for i, st in enumerate(("needs_review", "needs_review", "failed", "parsed")):
        s.add(CodalLetter(tracing_no=2_000_000 + i, company_id=fkhz.id, title="t",
                          period_end="1405/08/30", jyear=1405, jmonth=8 - i, period_months=1,
                          publish_dt=f"1405/09/0{i + 1} 10:00:00", parse_status=st,
                          raw_document_id=doc.id))
    add_cm(s, "فخوز", "billet", "بیلت", "domestic", "1405/08", qty=10, amount=10)
    add_run(s, "codal_search", "فخوز", "ok", 1, NOW - timedelta(days=5))
    s.flush()
    state = {"cooldown_until": (NOW + timedelta(hours=20)).isoformat(),
             "cooldown_reason": "captcha: report page", "cooldown_started": NOW.isoformat()}
    tmp_settings.data_dir.mkdir(parents=True, exist_ok=True)
    (tmp_settings.data_dir / "codal_state.json").write_text(json.dumps(state), encoding="utf-8")
    res = q.quality(s, today=TODAY, now=NOW, data_dir=tmp_settings.data_dir)
    codal = src(res, "codal")
    cd = next(i for i in codal["issues"] if i["code"] == "cooldown")
    assert cd["detail"]["until"] == (NOW + timedelta(hours=20)).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert not any(i["code"] == "stale" and i["detail"].get("kind") == "collector"
                   for i in codal["issues"])  # silence is expected during a cool-down
    fmt = next(i for i in codal["issues"] if i["code"] == "format")
    assert len(fmt["detail"]["letters"]) == 3
    gap = next(i for i in codal["issues"] if i["code"] == "gap")
    assert "8 شرکت" in gap["message_fa"]
    # once the cool-down is over, no cool-down issue
    res = q.quality(s, today=TODAY, now=NOW + timedelta(days=1), data_dir=tmp_settings.data_dir)
    assert "cooldown" not in codes(src(res, "codal"))


def test_identity_mismatch_is_a_failure(seeded_session, tmp_settings):
    s = seeded_session
    foolad = s.scalar(select(Company).where(Company.ticker == "فولاد"))
    doc = save_raw(s, "codal", "letter/777", CODAL_FIX)  # Khuzestan's page under Mobarakeh
    s.add(CodalLetter(tracing_no=777, company_id=foolad.id, title="t", period_end="1405/08/30",
                      jyear=1405, jmonth=8, period_months=1, publish_dt="1405/09/05 10:00:00",
                      parse_status="parsed", raw_document_id=doc.id))
    s.flush()
    res = q.quality(s, today=TODAY, now=NOW, data_dir=tmp_settings.data_dir)
    b = next(x for x in res["codal_backfill"] if x["ticker"] == "فولاد")
    assert b["identity"] == "mismatch" and b["codal_name"] == "فولاد خوزستان"
    ident = next(i for i in src(res, "codal")["issues"] if i["code"] == "identity")
    assert ident["level"] == "fail" and ident["detail"]["tickers"] == ["فولاد"]


def test_audit_result_is_embedded_and_becomes_issues(seeded_session, tmp_settings):
    s = seeded_session
    add_trade(s, "rebar", "1405/09/10", 1_000_000_000, 100)
    s.flush()
    report = {"run_at": "2026-12-06T19:30:00Z", "refetch": 5, "sources": ["ime", "codal", "fx"],
              "checks": [
                  {"source": "ime", "check": "outliers", "status": "warn", "message_fa": "پرت",
                   "counts": {"outliers": 2}, "samples": []},
                  {"source": "ime", "check": "refetch", "status": "skipped", "reason": "refused",
                   "message_fa": "منبع نپذیرفت", "counts": {}, "samples": []},
                  {"source": "ime", "check": "reparse", "status": "ok", "message_fa": "سالم",
                   "counts": {}, "samples": []},
                  {"source": "codal", "check": "identity", "status": "warn",
                   "message_fa": "نامعلوم", "counts": {}, "samples": []},
                  {"source": "fx", "check": "fx_columns", "status": "fail",
                   "message_fa": "ستون‌ها", "counts": {}, "samples": []}]}
    audit.write_report(report, data_dir=tmp_settings.data_dir, day=TODAY)
    res = q.quality(s, today=TODAY, now=NOW, data_dir=tmp_settings.data_dir)
    assert res["audit"] == report
    ime = src(res, "ime")
    out = next(i for i in ime["issues"] if i["code"] == "outlier")
    assert out["level"] == "warn" and out["detail"]["check"] == "outliers"
    assert any(i["code"] == "run_failed" and i["detail"].get("reason") == "refused"
               for i in ime["issues"])
    assert "parser_drift" not in codes(ime)
    assert "identity" not in codes(src(res, "codal"))  # unknown names: live issues cover it
    assert any(i["code"] == "format" and i["level"] == "fail" for i in src(res, "fx")["issues"])


def test_empty_database(db_session, tmp_settings):
    res = q.quality(db_session, today=TODAY, now=NOW, data_dir=tmp_settings.data_dir)
    assert res["overall"] == "fail" and res["audit"] is None
    assert [x["source"] for x in res["sources"]] == ["ime", "codal", "fx", "bazaar", "global",
                                                    "national"]
    assert all(x["status"] == "empty" for x in res["sources"])
    assert res["completeness"] == [] and res["generated_at"] == "2026-12-06T15:00:00Z"


# --- API --------------------------------------------------------------------------------

@pytest.fixture
def client(app_db):  # noqa: F811
    return TestClient(create_app(dev_no_auth=False, host="127.0.0.1"))


def test_quality_endpoint(client, app_db, tmp_settings, monkeypatch):  # noqa: F811
    r = client.get("/api/quality")
    assert r.status_code == 401 and r.json()["detail"]
    assert login(client, "vi").status_code == 200  # viewers too
    monkeypatch.setattr(q, "_now", lambda: NOW)
    r = client.get("/api/quality")
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) >= {"generated_at", "overall", "sources", "completeness", "codal_backfill",
                         "audit"}
    assert body["generated_at"] == "2026-12-06T15:00:00Z" and body["audit"] is None
    assert body["overall"] in ("ok", "warn", "fail")
    for x in body["sources"]:
        assert set(x) >= {"source", "name_fa", "status", "last_date", "last_run", "summary_fa",
                          "issues"}
        assert x["status"] in ("ok", "warn", "fail", "empty")
    assert src(body, "ime")["last_date"] == "1405/08/12"
    billet = row_of(body["completeness"], "ime", "billet")
    assert (billet["first"], billet["expected"], billet["present"]) == ("1405/07", 2, 2)
    for c in body["completeness"]:
        assert set(c) >= {"source", "key", "name_fa", "first", "last", "expected", "present",
                          "pct", "missing"}
        assert len(c["missing"]) <= 24
    assert len(body["codal_backfill"]) == 9
    for b in body["codal_backfill"]:
        assert set(b) >= {"ticker", "name_fa", "first", "expected", "resolved", "queued",
                          "failed", "needs_review", "identity", "codal_name"}
        assert b["identity"] in ("confirmed", "mismatch", "unknown")
    fk = next(b for b in body["codal_backfill"] if b["ticker"] == "فخوز")
    assert fk["resolved"] == 2 and fk["first"] == "1405/07"
    audit.write_report({"run_at": "2026-12-06T19:30:00Z", "refetch": 0, "sources": ["fx"],
                        "checks": []}, day=TODAY)
    assert client.get("/api/quality").json()["audit"]["run_at"] == "2026-12-06T19:30:00Z"
