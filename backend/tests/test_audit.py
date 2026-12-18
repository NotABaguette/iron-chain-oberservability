"""Data audit: IME / Codal / TGJU checks, re-fetch with mocked HTTP, report files, CLI.

No real network: every re-fetch goes through an ``httpx.MockTransport``.
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import pytest
from sqlalchemy import func, select
from test_metrics_fixtures import add_fx, add_trade

from orechain import audit
from orechain.audit import codal as a_codal
from orechain.audit import fx as a_fx
from orechain.audit import ime as a_ime
from orechain.audit.base import SAMPLES_MAX
from orechain.cli import main
from orechain.collectors import fx_tgju
from orechain.collectors import ime as ime_collector
from orechain.core.rawstore import save_raw
from orechain.models import (CodalLetter, Company, CompanyMonth, FxRate, ImeTrade,
                             RawDocument)
from orechain.parsers.codal import parse_letter
from orechain.parsers.codal.resolve import resolve_company

FIX = Path(__file__).parent / "fixtures"
IME_FIX = (FIX / "ime" / "steel_chain_1405_09.json").read_bytes()
CODAL_FIX = (FIX / "codal" / "fkhz_1405_08_1643680.html").read_bytes()
FX_FIX = {slug: (FIX / "fx" / f"{slug}.json").read_bytes() for slug in fx_tgju.SERIES.values()}
TODAY = date(2026, 12, 6)  # 1405/09/15
PERSIAN = range(0x0600, 0x0700)
CHECKS = ["reparse", "refetch", "outliers", "unmapped", "thin", "rate", "identity",
          "amendments", "letters", "fx_refetch", "fx_columns", "fx_gap"]


def persian(text: str) -> bool:
    return any(ord(ch) in PERSIAN for ch in text)


def ime_rows() -> list[dict]:
    return ime_collector.decode_response(IME_FIX)


def ime_body(rows: list[dict]) -> bytes:
    return json.dumps({"d": json.dumps(rows, ensure_ascii=False)}, ensure_ascii=False).encode()


def group_rows(cat: int) -> list[dict]:
    """The fixture's rows of one category group (as a request for that group returns)."""
    return [r for r in ime_rows() if r["Category"].startswith(f"1-{cat}-")]


BODIES = {1: ime_body(group_rows(1)), 49: ime_body(group_rows(49))}


@pytest.fixture
def no_wait(monkeypatch):
    monkeypatch.setattr(ime_collector, "MIN_INTERVAL_S", 0.0)
    monkeypatch.setattr(fx_tgju, "MIN_INTERVAL_S", 0.0)


@pytest.fixture
def collected(seeded_session, monkeypatch):
    """One IME window per group 1-1 and 1-49 collected by the real collector (fixture body)."""
    monkeypatch.setattr(ime_collector._Http, "post", lambda self, method, body: BODIES[body["Cat"]])
    args = argparse.Namespace(date_from="1405/09/01", date_to="1405/09/07", cats=["1", "49"])
    assert ime_collector.run(args) == 0
    seeded_session.expire_all()
    return seeded_session


@pytest.fixture
def fx_collected(db_engine, monkeypatch):
    class Resp:
        def __init__(self, content):
            self.content = content

        def json(self):
            return json.loads(self.content)

    monkeypatch.setattr(fx_tgju._Http, "get",
                        lambda self, url, params: Resp(FX_FIX[url.rsplit("/", 1)[1]]))
    assert fx_tgju.run(argparse.Namespace(full=False)) == 0
    from orechain.core.db import get_sessionmaker
    s = get_sessionmaker()()
    yield s
    s.close()


@pytest.fixture
def fkhz(seeded_session):
    s = seeded_session
    company = s.scalar(select(Company).where(Company.ticker == "فخوز"))
    doc = save_raw(s, "codal", "letter/1643680", CODAL_FIX)
    lt = CodalLetter(tracing_no=1643680, company_id=company.id, title="t",
                     period_end="1405/08/30", jyear=1405, jmonth=8, period_months=1,
                     publish_dt="1405/09/04 13:38:49", parse_status="pending",
                     url="/Reports/Decision.aspx?LetterSerial=x", raw_document_id=doc.id)
    s.add(lt)
    s.flush()
    assert parse_letter(s, lt) == "parsed"
    resolve_company(s, company)
    s.commit()
    return s


def counts_of(s) -> tuple:
    return (s.scalar(select(func.count(ImeTrade.id))), s.scalar(select(func.count(RawDocument.id))),
            s.scalar(select(func.count(FxRate.id))), s.scalar(select(func.sum(ImeTrade.price_avg))))


# --- IME: reparse ------------------------------------------------------------------------

def test_reparse_matches_then_finds_drift(collected):
    s = collected
    r = a_ime.check_reparse(s)
    assert r["status"] == "ok" and r["counts"]["windows"] == 2 and r["counts"]["rows"] > 0
    assert r["counts"]["diff_rows"] == 0 and persian(r["message_fa"])
    # a stored value that the parser would not produce
    t = s.scalar(select(ImeTrade).where(ImeTrade.report_pk == 693351))
    t.price_avg += 1000
    s.flush()
    r = a_ime.check_reparse(s)
    assert r["status"] in ("warn", "fail") and r["counts"]["changed"] >= 1
    sample = next(x for x in r["samples"] if x["type"] == "changed")
    assert sample["report_pk"] == 693351 and sample["field"] == "price_avg"
    assert r["fields"]["price_avg"] >= 1
    # a row the parser finds but the table lost
    s.delete(t)
    s.flush()
    r = a_ime.check_reparse(s)
    assert r["counts"]["missing"] >= 1 and len(r["samples"]) <= SAMPLES_MAX


def test_reparse_skips_rows_rewritten_from_a_newer_response(collected):
    s = collected
    from orechain.mapping.rules import load_rules
    rows = group_rows(1)
    rows[0] = dict(rows[0], Price=rows[0]["Price"] + 1)  # the source revised one trade
    doc = save_raw(s, "ime", "GetAmareMoamelatList:1-1:1405/09/01-1405/09/07", ime_body(rows))
    assert ime_collector.upsert_trades(s, rows, load_rules(s, "ime"), doc.id)["updated"] == 1
    s.flush()
    r = a_ime.check_reparse(s)
    assert r["status"] == "ok", r
    assert r["counts"]["superseded"] >= 1


# --- IME: refetch --------------------------------------------------------------------------

def test_refetch_with_mocked_http_reports_diffs_and_changes_nothing(collected, no_wait):
    s = collected
    seen = []
    rows = group_rows(1)
    revised = [dict(rows[0], Price=rows[0]["Price"] + 5)] + rows[2:]  # one revised, one removed
    extra = dict(rows[1], xTalarReportPK=999_999_001, Quantity=1234)  # one new upstream row
    bodies = {1: ime_body(revised + [extra]), 49: BODIES[49]}

    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        seen.append((body["Cat"], req.headers["user-agent"]))
        assert str(req.url) == ime_collector.BASE_URL + ime_collector.TRADES_METHOD
        return httpx.Response(200, content=bodies[body["Cat"]])

    before = counts_of(s)
    r = a_ime.check_refetch(s, 5, httpx.MockTransport(handler))
    assert sorted(c for c, _ in seen) == [1, 49]
    assert {ua for _, ua in seen} == {ime_collector.USER_AGENT}
    c = r["counts"]
    assert r["status"] == "warn" and c["windows"] == 2 and c["requests"] == 2
    assert c["revised"] >= 1 and c["missed"] == 1 and c["removed"] >= 1
    assert {x["type"] for x in r["samples"]} >= {"revised", "missed", "removed"}
    assert counts_of(s) == before  # nothing stored, nothing changed
    # identical answers: ok
    bodies[1] = BODIES[1]
    assert a_ime.check_refetch(s, 5, httpx.MockTransport(handler))["status"] == "ok"


@pytest.mark.parametrize("answer,reason", [
    (httpx.Response(403, text="Forbidden"), "refused"),
    (httpx.Response(429, text="slow down"), "refused"),
    (httpx.Response(503, text="busy"), "error_status"),
    (httpx.Response(200, text="<html><body>captcha: prove you are human</body></html>"),
     "not_data"),
])
def test_refetch_stops_at_the_first_refusal_and_never_retries(collected, no_wait, answer, reason):
    calls = []

    def handler(req):
        calls.append(req)
        return answer

    r = a_ime.check_refetch(collected, 5, httpx.MockTransport(handler))
    assert len(calls) == 1  # one request, no retry, no further window
    assert r["status"] == "skipped" and r["reason"] == reason
    assert r["counts"]["requests"] == 1 and persian(r["message_fa"])


def test_refetch_stop_after_a_good_window_keeps_partial_counts(collected, no_wait):
    calls = []

    def handler(req):
        calls.append(req)
        if len(calls) == 1:
            return httpx.Response(200, content=BODIES[json.loads(req.content)["Cat"]])
        return httpx.Response(403)

    r = a_ime.check_refetch(collected, 5, httpx.MockTransport(handler))
    assert r["status"] == "skipped" and r["reason"] == "refused"
    assert r["counts"]["windows"] == 1 and r["counts"]["requests"] == 2 and len(calls) == 2
    assert "پیش از توقف 1 بازه" in r["message_fa"]


def test_refetch_network_error_is_skipped(collected, no_wait):
    def handler(req):
        raise httpx.ConnectError("no route to host")
    r = a_ime.check_refetch(collected, 5, httpx.MockTransport(handler))
    assert r["status"] == "skipped" and r["reason"] == "unreachable"


def test_refetch_paces_requests(collected):
    stamps = []

    def handler(req):
        stamps.append(time.monotonic())
        return httpx.Response(200, content=BODIES[json.loads(req.content)["Cat"]])

    a_ime.check_refetch(collected, 5, httpx.MockTransport(handler))
    assert len(stamps) == 2 and stamps[1] - stamps[0] >= ime_collector.MIN_INTERVAL_S - 0.02


def test_refetch_disabled_and_no_windows(seeded_session):
    r = a_ime.check_refetch(seeded_session, 0)
    assert r["status"] == "skipped" and r["reason"] == "disabled" and persian(r["message_fa"])
    r = a_ime.check_refetch(seeded_session, 5)
    assert r["status"] == "skipped" and r["reason"] == "no_window"


def test_recent_windows_choose_by_window_dates(seeded_session):
    s = seeded_session
    for key in ("1-1:1387/06/01-1387/06/31", "1-1:1405/08/01-1405/08/30",
                "1-1:1405/08/01-1405/08/07", "1-49:1405/09/01-1405/09/15",
                "1-1:1405/09/01-1405/09/15"):
        save_raw(s, "ime", f"GetAmareMoamelatList:{key}", key.encode())
    w = a_ime.recent_windows(s, 3)
    assert w == [(1, 1, "1405/09/01", "1405/09/15"), (1, 49, "1405/09/01", "1405/09/15"),
                 (1, 1, "1405/08/01", "1405/08/30")]  # the overlapping week is skipped


# --- IME: outliers, unmapped, thin ---------------------------------------------------------

def test_outliers_against_day_and_month_median(seeded_session):
    s = seeded_session
    for p in (1_000_000_000, 1_010_000_000, 990_000_000, 1_005_000_000):
        add_trade(s, "rebar", "1405/08/10", p, 100)
    add_trade(s, "rebar", "1405/08/10", 4_000_000_000, 100)   # 4x the day median
    add_trade(s, "rebar", "1405/08/20", 200_000_000, 100)     # alone that day: month median
    add_trade(s, "rebar", "1405/08/21", 1_100_000_000, 100)
    add_trade(s, "pellet", "1405/08/10", 9_000_000_000, 100)  # 1 trade in the month: unjudged
    add_trade(s, "rebar", "1405/08/11", 9_000_000_000, 100, bench=False)  # not benchmark
    s.flush()
    r = a_ime.check_outliers(s, TODAY)
    assert r["status"] == "warn" and r["counts"]["outliers"] == 2
    by = {x["date"]: x for x in r["samples"]}
    assert by["1405/08/10"]["basis"] == "day" and by["1405/08/10"]["ratio"] == pytest.approx(4 / 1.005, 0.01)
    assert by["1405/08/20"]["basis"] == "month" and by["1405/08/20"]["ratio"] < 1 / 3
    assert r["counts"]["unjudged"] >= 1 and r["by_product"] == {"rebar": 2}
    assert r["params"]["factor"] == 3.0 and "میلگرد" in r["message_fa"]


def test_unmapped_share_and_thin_months(seeded_session):
    s = seeded_session
    for d in ("1405/08/10", "1405/08/11", "1405/08/12"):
        add_trade(s, "rebar", d, 1_000_000_000, 1000)
    add_trade(s, None, "1405/08/12", 1_000_000_000, 500)         # unmapped: 500 of 3500 t
    add_trade(s, "billet", "1405/07/10", 800_000_000, 100)       # billet: 2 trades in 1405/07
    add_trade(s, "billet", "1405/07/11", 800_000_000, 100)
    for d in ("1405/08/10", "1405/08/11", "1405/08/12"):
        add_trade(s, "billet", d, 800_000_000, 100)
    s.flush()
    r = a_ime.check_unmapped(s, TODAY)
    assert r["status"] == "warn"
    month = next(m for m in r["by_month"] if m["ym"] == "1405/08")
    assert month["unmapped_rows"] == 1 and month["unmapped_qty_pct"] == pytest.approx(13.16)  # 500/3800
    r = a_ime.check_thin(s, TODAY)
    assert r["status"] == "warn" and r["counts"]["thin_months"] == 1
    assert (r["samples"][0]["product"], r["samples"][0]["ym"], r["samples"][0]["trades"]) == \
        ("billet", "1405/07", 2)
    assert r["params"]["min_trades"] == 3


# --- Codal -------------------------------------------------------------------------------

def test_codal_rate_matches_printed_then_mismatch(fkhz):
    s = fkhz
    r = a_codal.check_rate(s)
    assert r["status"] == "ok" and r["counts"]["compared"] >= 3 and r["counts"]["mismatch"] == 0
    assert r["counts"]["max_abs_diff_rial"] <= 1
    row = s.scalar(select(CompanyMonth).where(CompanyMonth.raw_name.like("%بیلت%"),
                                              CompanyMonth.market == "domestic"))
    row.rate += 2500
    s.flush()
    r = a_codal.check_rate(s)
    assert r["status"] == "warn" and r["counts"]["mismatch"] == 1
    assert r["samples"][0]["diff"] == pytest.approx(2500, abs=1)
    assert r["samples"][0]["tracing_no"] == 1643680


def test_codal_identity_confirmed_unknown_and_mismatch(fkhz):
    s = fkhz
    r = a_codal.check_identity(s)
    by = {x["ticker"]: x for x in r["samples"]}
    assert len(by) == 9 and by["فخوز"]["identity"] == "confirmed"
    assert by["فخوز"]["codal_name"] == "فولاد خوزستان"
    assert by["فولاد"]["identity"] == "unknown" and r["status"] == "warn"
    # the Khuzestan page filed under Mobarakeh: wrong company behind the ticker
    foolad = s.scalar(select(Company).where(Company.ticker == "فولاد"))
    doc = save_raw(s, "codal", "letter/777", CODAL_FIX)
    s.add(CodalLetter(tracing_no=777, company_id=foolad.id, title="t", period_end="1405/08/30",
                      jyear=1405, jmonth=8, period_months=1, publish_dt="1405/09/05 10:00:00",
                      parse_status="parsed", raw_document_id=doc.id))
    s.flush()
    r = a_codal.check_identity(s)
    by = {x["ticker"]: x for x in r["samples"]}
    assert r["status"] == "fail" and by["فولاد"]["identity"] == "mismatch"
    assert by["فولاد"]["codal_name"] == "فولاد خوزستان" and "فولاد" in r["message_fa"]


def test_names_match_ignores_company_words():
    assert a_codal.names_match("فولاد خوزستان", "شرکت فولاد خوزستان (سهامی عام)")
    assert a_codal.names_match("گل گهر", "معدنی و صنعتی گل گهر")
    assert not a_codal.names_match("فولاد مبارکه", "فولاد خوزستان")
    assert a_codal.page_identity("<span id=\"ctl00_txbCompanyName\">x &amp; y</span>") == \
        ("x & y", None)


def test_codal_amendments_and_letters(fkhz):
    s = fkhz
    assert a_codal.check_amendments(s)["status"] == "ok"
    fkhz_id = s.scalar(select(Company.id).where(Company.ticker == "فخوز"))
    # an amendment exists upstream but was not fetched yet: the older version is in use
    s.add(CodalLetter(tracing_no=1650000, company_id=fkhz_id, title="t (اصلاحیه)",
                      period_end="1405/08/30", jyear=1405, jmonth=8, period_months=1,
                      publish_dt="1405/09/20 09:00:00", is_amendment=True,
                      parse_status="failed", url="/Reports/Decision.aspx?LetterSerial=y"))
    s.flush()
    s.get(CodalLetter, 1643680).superseded_by = 1650000
    # a month known only from letters that could not be fetched
    s.add(CodalLetter(tracing_no=1600000, company_id=fkhz_id, title="t", period_end="1405/07/30",
                      jyear=1405, jmonth=7, period_months=1, publish_dt="1405/08/05 09:00:00",
                      parse_status="failed", url="/Reports/Decision.aspx?LetterSerial=z"))
    s.add(CodalLetter(tracing_no=1100, company_id=fkhz_id, title="t", period_end="1396/06/31",
                      jyear=1396, jmonth=6, period_months=1, publish_dt="1396/07/02 09:00:00",
                      parse_status="deferred"))
    s.flush()
    r = a_codal.check_amendments(s)
    assert r["status"] == "warn" and r["counts"]["older_applied"] == 1
    assert r["samples"][0]["latest_tracing_no"] == 1650000
    assert r["samples"][0]["applied_tracing_no"] == 1643680
    r = a_codal.check_letters(s)
    row = next(x for x in r["samples"] if x["ticker"] == "فخوز")
    assert r["status"] == "warn" and row["letters_by_status"]["queued"] == 2
    assert row["months_queued"] == 1 and row["months_resolved"] == 1 and row["months_deferred"] == 1
    assert r["counts"]["tickers_without_letters"] == 8


# --- TGJU ----------------------------------------------------------------------------------

def test_fx_columns_and_gap(fx_collected):
    s = fx_collected
    r = a_fx.check_columns(s)
    assert r["status"] == "ok", r  # NIMA pages carry one value a day: not counted against
    pages = {x["kind"]: x for x in r["samples"]}
    assert pages["free"]["varied"] >= 3 and pages["nima"]["varied"] == 0
    r = a_fx.check_gap(s)
    assert r["status"] == "ok" and r["counts"]["months"] >= 1
    # a NIMA month entered in toman: about +900 % gap
    add_fx(s, "1405/07/05", 1_000_000)
    add_fx(s, "1405/07/05", 100_000, "nima")
    s.flush()
    r = a_fx.check_gap(s)
    assert r["status"] == "warn" and r["samples"][0]["ym"] == "1405/07"


def test_fx_columns_detect_moved_columns(db_session):
    s = db_session
    data = json.loads(FX_FIX["price_dollar_rl"])
    for row in data["data"]:
        row[1], row[2] = row[2], row[1]  # low and high swapped
    save_raw(s, "tgju", "price_dollar_rl?length=60", json.dumps(data).encode())
    s.flush()
    r = a_fx.check_columns(s)
    assert r["status"] == "fail" and "به هم خورده" in r["message_fa"]


def test_fx_refetch_with_mocked_http(fx_collected, no_wait):
    s = fx_collected
    bodies = dict(FX_FIX)
    seen = []

    def handler(req):
        seen.append((req.url.path.rsplit("/", 1)[1], req.url.params.get("length"),
                     req.headers["user-agent"]))
        return httpx.Response(200, content=bodies[req.url.path.rsplit("/", 1)[1]])

    before = counts_of(s)
    r = a_fx.check_refetch(s, True, TODAY, httpx.MockTransport(handler))
    assert r["status"] == "ok" and r["counts"]["series"] == 2 and r["counts"]["rows"] == 12
    assert {x[1] for x in seen} == {str(fx_tgju.RECENT_LENGTH)}
    assert {x[2] for x in seen} == {fx_tgju.USER_AGENT}
    doc = json.loads(FX_FIX["price_dollar_rl"])
    doc["data"][0][3] = "3,000,000"  # the newest close revised upstream
    del doc["data"][1]               # a day gone upstream
    bodies["price_dollar_rl"] = json.dumps(doc).encode()
    r = a_fx.check_refetch(s, True, TODAY, httpx.MockTransport(handler))
    assert r["status"] == "warn" and r["counts"]["revised"] == 1 and r["counts"]["removed"] == 1
    assert counts_of(s) == before
    calls = []
    r = a_fx.check_refetch(s, True, TODAY,
                           httpx.MockTransport(lambda req: calls.append(1) or httpx.Response(403)))
    assert r["status"] == "skipped" and r["reason"] == "refused" and len(calls) == 1
    r = a_fx.check_refetch(s, True, TODAY, httpx.MockTransport(
        lambda req: httpx.Response(200, text="<html>captcha</html>")))
    assert r["status"] == "skipped" and r["reason"] == "not_data"
    assert a_fx.check_refetch(s, False, TODAY)["reason"] == "disabled"


# --- runner, report files, CLI -------------------------------------------------------------

def test_run_audit_offline_report_and_files(collected, tmp_settings, monkeypatch):
    def no_network(*a, **k):
        raise AssertionError("network used with --refetch 0")
    monkeypatch.setattr(httpx.Client, "send", no_network)
    s = collected
    before = counts_of(s)
    rep = audit.run_audit(s, refetch=0, now=datetime(2026, 12, 6, 19, 30, tzinfo=UTC))
    assert [c["check"] for c in rep["checks"]] == CHECKS
    assert rep["run_at"] == "2026-12-06T19:30:00Z" and rep["refetch"] == 0
    by = {c["check"]: c for c in rep["checks"]}
    assert by["refetch"]["status"] == by["fx_refetch"]["status"] == "skipped"
    assert by["refetch"]["reason"] == "disabled" and persian(by["refetch"]["message_fa"])
    assert by["reparse"]["status"] == "ok"
    for c in rep["checks"]:
        assert c["status"] in ("ok", "warn", "fail", "skipped") and persian(c["message_fa"])
        assert set(c) >= {"source", "check", "status", "message_fa", "counts", "samples"}
        assert len(c["samples"]) <= SAMPLES_MAX
    assert counts_of(s) == before
    path = audit.write_report(rep, day=date(2026, 12, 6))
    assert path == tmp_settings.data_dir / "audit" / "latest.json"
    assert json.loads(path.read_text(encoding="utf-8")) == rep
    assert (path.parent / "2026-12-06.json").is_file()
    assert audit.load_latest() == rep


def test_dated_copies_are_pruned_to_30(tmp_settings):
    d = tmp_settings.data_dir / "audit"
    d.mkdir(parents=True)
    for i in range(1, 36):
        (d / f"2026-10-{i:02d}.json" if i <= 31 else d / f"2026-11-{i - 31:02d}.json").write_text("{}")
    (d / "notes.txt").write_text("keep")
    audit.write_report({"run_at": "x", "refetch": 0, "sources": [], "checks": []},
                       day=date(2026, 12, 6))
    dated = sorted(p.name for p in d.glob("????-??-??.json"))
    assert len(dated) == audit.KEEP_DATED and dated[-1] == "2026-12-06.json"
    assert dated[0] == "2026-10-07.json" and (d / "notes.txt").exists()


def test_cli_audit_exit_codes_and_carry_over(collected, tmp_settings, capsys, monkeypatch):
    assert main(["audit", "--refetch", "0"]) == 0
    out = capsys.readouterr().out
    assert "reparse" in out and "written:" in out
    first = audit.load_latest()
    assert [c["check"] for c in first["checks"]] == CHECKS
    # one source again: the others are carried over unchanged
    assert main(["audit", "--source", "fx", "--refetch", "0"]) == 0
    second = audit.load_latest()
    assert second["sources"] == ["fx"]
    old = {c["check"]: c for c in first["checks"]}
    for c in second["checks"]:
        if c["source"] != "fx":
            assert c == old[c["check"]]
    assert [c["check"] for c in second["checks"]] == CHECKS
    # a check that crashes: reported as fail with the error, exit code 1, others still run
    monkeypatch.setattr(a_ime, "check_thin", lambda s, today: 1 / 0)
    assert main(["audit", "--source", "ime", "--refetch", "0"]) == 1
    rep = audit.load_latest()
    thin = next(c for c in rep["checks"] if c["check"] == "thin")
    assert thin["status"] == "fail" and "ZeroDivisionError" in thin["error"]
    assert next(c for c in rep["checks"] if c["check"] == "reparse")["status"] == "ok"
    assert main(["audit", "--refetch", "-1"]) == 2


def test_load_latest_missing_or_broken(tmp_settings):
    assert audit.load_latest() is None
    d = tmp_settings.data_dir / "audit"
    d.mkdir(parents=True)
    (d / "latest.json").write_text("{not json")
    assert audit.load_latest() is None


def test_messages_use_latin_digits():
    import re
    pat = re.compile("[۰-۹٠-٩]")
    root = Path(audit.__file__).parent
    for p in [*root.glob("*.py"), root.parent / "metrics" / "quality.py",
              root.parent / "metrics" / "provenance.py", root.parent / "api" / "routes_quality.py"]:
        assert not pat.search(p.read_text(encoding="utf-8")), p
