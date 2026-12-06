"""Codal search collector with a fake client (no network)."""
from __future__ import annotations

import pytest
from sqlalchemy import func, select

from orechain.collectors.codal_report import CodalBlocked
from orechain.collectors.codal_search import collect_company
from orechain.models import CodalLetter, CollectorRun, Company


def _item(tracing, period, publish, amend=False, symbol="فخوز"):
    p = period.translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))
    return {"TracingNo": tracing, "Symbol": symbol, "CompanyName": "فولاد خوزستان",
            "Title": f"گزارش فعالیت ماهانه دوره ۱ ماهه منتهی به  {p}"
                     + ("(اصلاحیه)" if amend else ""),
            "LetterCode": "ن-۳۰", "SentDateTime": publish, "PublishDateTime": publish,
            "Url": f"/Reports/Decision.aspx?LetterSerial=x{tracing}", "ExcelUrl": "",
            "HasExcel": False}


class FakeClient:
    def __init__(self, pages, attacker=False):
        self.pages, self.attacker, self.calls = pages, attacker, []

    def search_page(self, ticker, page):
        self.calls.append(page)
        if self.attacker:
            raise CodalBlocked("captcha", "search answered IsAttacker=true")
        return {"Total": 0, "Page": 0, "IsAttacker": False,
                "Letters": self.pages[page - 1] if page <= len(self.pages) else []}


def test_pages_until_empty_and_marks_supersession(seeded_session):
    s = seeded_session
    company = s.scalar(select(Company).where(Company.ticker == "فخوز"))
    pages = [[_item(30, "1405/08/30", "۱۴۰۵/۰۹/۰۴ ۱۳:۳۸:۴۹"),
              _item(20, "1405/07/30", "۱۴۰۵/۰۹/۰۲ ۱۰:۰۴:۳۳", amend=True),
              _item(99, "1405/07/30", "۱۴۰۵/۰۹/۰۲ ۱۰:۰۴:۳۳", symbol="فخوزح")],
             [_item(10, "1405/07/30", "۱۴۰۵/۰۸/۰۴ ۱۳:۰۸:۲۸")]]
    client = FakeClient(pages)
    st = collect_company(s, client, company)
    assert client.calls == [1, 2, 3]
    assert st["letters"] == 3 and st["other_symbol"] == 1
    orig, amend = s.get(CodalLetter, 10), s.get(CodalLetter, 20)
    assert (orig.period_end, orig.jyear, orig.jmonth, orig.period_months) == \
        ("1405/07/30", 1405, 7, 1)
    assert amend.is_amendment and amend.publish_dt == "1405/09/02 10:04:33"
    assert orig.superseded_by == 20 and amend.superseded_by is None
    assert s.get(CodalLetter, 30).superseded_by is None
    # re-running is idempotent
    collect_company(s, FakeClient(pages), company)
    assert len(s.scalars(select(CodalLetter)).all()) == 3
    runs = s.scalars(select(CollectorRun).where(CollectorRun.collector == "codal_search")).all()
    assert [r.status for r in runs] == ["ok", "ok"]


def test_since_stops_paging(seeded_session):
    s = seeded_session
    company = s.scalar(select(Company).where(Company.ticker == "فخوز"))
    pages = [[_item(30, "1405/08/30", "۱۴۰۵/۰۹/۰۴ ۱۳:۳۸:۴۹")],
             [_item(5, "1403/01/31", "۱۴۰۳/۰۲/۰۴ ۱۳:۳۸:۴۹")],
             [_item(4, "1402/01/31", "۱۴۰۲/۰۲/۰۴ ۱۳:۳۸:۴۹")]]
    client = FakeClient(pages)
    collect_company(s, client, company, since=(1404, 1))
    assert client.calls == [1, 2]
    assert [lt.tracing_no for lt in s.scalars(select(CodalLetter))] == [30]


def test_blocked_client_is_recorded_and_raised(seeded_session):
    s = seeded_session
    company = s.scalar(select(Company).where(Company.ticker == "فخوز"))
    with pytest.raises(CodalBlocked):
        collect_company(s, FakeClient([], attacker=True), company)
    run = s.scalar(select(CollectorRun).where(CollectorRun.collector == "codal_search"))
    assert run.status == "failed" and run.error.startswith("captcha")
    from orechain.collectors.codal_report import cooldown_until
    assert cooldown_until() is not None


# --- politeness: cool-down, cap, queue order, captcha state ---------------------

import json  # noqa: E402

import httpx  # noqa: E402

from orechain.collectors import codal_report as cr  # noqa: E402
from orechain.collectors import codal_search as cs  # noqa: E402
from pathlib import Path  # noqa: E402

FIXTURE = (Path(__file__).parent / "fixtures" / "codal" / "fkhz_1405_08_1643680.html").read_bytes()
CAPTCHA = ("<html><head><style>.captcha-row{}</style></head><body><h1 id='captchaTitle'>"
           "تأیید کاربر</h1><p>به دلیل مشاهده تعداد زیادی گزارش، لطفاً برای ادامه کد امنیتی"
           " زیر را وارد کنید.</p></body></html>").encode("utf-8")


class Recorder:
    """httpx transport that records calls and answers from a handler."""

    def __init__(self, handler):
        self.calls: list[str] = []
        self.handler = handler

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(str(request.url))
        return self.handler(request)


def _client(rec, **cfg):
    config = cr.CodalConfig(**{"min_interval": 0, "search_interval": 0, **cfg})
    return cr.CodalClient(config, transport=httpx.MockTransport(rec), sleep=lambda s: None)


def _search_json(items):
    return httpx.Response(200, json={"Total": 0, "Page": 0, "IsAttacker": False,
                                     "Letters": items})


def _add_letter(s, ticker, tracing, period, superseded_by=None, status="pending", note=None,
                publish="1405/01/01 00:00:00"):
    c = s.scalar(select(Company).where(Company.ticker == ticker))
    lt = CodalLetter(tracing_no=tracing, company_id=c.id, title="t", period_end=period,
                     jyear=int(period[:4]), jmonth=int(period[5:7]), period_months=1,
                     publish_dt=publish, url=f"/Reports/Decision.aspx?L={tracing}",
                     superseded_by=superseded_by, parse_status=status, parse_note=note)
    s.add(lt)
    s.flush()
    return lt


def test_cooldown_blocks_run_without_any_request(seeded_session, monkeypatch):
    cr.enter_cooldown("captcha: test", hours=24)
    sent = []
    monkeypatch.setattr(httpx.Client, "send", lambda *a, **k: sent.append(a) or 1 / 0)
    monkeypatch.setattr(httpx.Client, "__init__",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("client built")))
    n_runs = seeded_session.scalar(select(func.count()).select_from(CollectorRun))
    out = cs.collect()
    assert out["result"] == "cooldown" and out["until"]
    import argparse
    assert cs.run(argparse.Namespace(ticker=None, max_pages=None, since=None)) == 4
    assert sent == []
    seeded_session.expire_all()
    assert seeded_session.scalar(select(func.count()).select_from(CollectorRun)) == n_runs
    assert cr.status(seeded_session)["cooldown_until"] == out["until"]


def test_captcha_on_report_writes_state_and_stops(seeded_session, monkeypatch):
    def handler(request):
        if "search.codal.ir" in str(request.url):
            if request.url.params["PageNumber"] == "1":
                return _search_json([_item(1643680, "1405/08/30", "۱۴۰۵/۰۹/۰۴ ۱۳:۳۸:۴۹"),
                                     _item(1619050, "1405/07/30", "۱۴۰۵/۰۸/۰۴ ۱۳:۰۸:۲۸")])
            return _search_json([])
        return httpx.Response(200, content=CAPTCHA, headers={"content-type": "text/html"})
    rec = Recorder(handler)
    monkeypatch.setattr(cs, "client_factory", lambda: _client(rec))
    out = cs.collect(ticker="فخوز")
    assert out["result"] == "blocked" and out["error"].startswith("captcha")
    report_calls = [u for u in rec.calls if "www.codal.ir" in u]
    assert len(report_calls) == 1  # stopped at the first captcha, no retry
    state = json.loads(cr.state_path().read_text(encoding="utf-8"))
    assert state["cooldown_until"] and state["cooldown_reason"].startswith("captcha")
    assert state["fully_listed"]["فخوز"]
    seeded_session.expire_all()
    run = seeded_session.scalar(select(CollectorRun).where(
        CollectorRun.collector == "codal_report"))
    assert run.status == "failed" and run.error.startswith("captcha")
    # and the next run sends nothing
    n = len(rec.calls)
    assert cs.collect(ticker="فخوز")["result"] == "cooldown"
    assert len(rec.calls) == n


def test_is_attacker_and_429_start_cooldown(seeded_session):
    rec = Recorder(lambda r: httpx.Response(200, json={"IsAttacker": True, "Letters": []}))
    company = seeded_session.scalar(select(Company).where(Company.ticker == "فخوز"))
    with pytest.raises(CodalBlocked) as ei:
        collect_company(seeded_session, _client(rec), company)
    assert ei.value.kind == "captcha" and cr.cooldown_until() is not None
    cr.save_state({})
    rec429 = Recorder(lambda r: httpx.Response(429))
    with pytest.raises(CodalBlocked) as ei:
        collect_company(seeded_session, _client(rec429), company)
    assert ei.value.kind == "rate_limited" and len(rec429.calls) == 2
    run = seeded_session.scalars(select(CollectorRun).order_by(CollectorRun.id.desc())).first()
    assert run.error.startswith("rate_limited")


def test_cap_stops_run_cleanly(seeded_session):
    s = seeded_session
    for i in range(5):
        _add_letter(s, "فخوز", 1000 + i, f"1405/0{i + 1}/30")
    s.commit()
    rec = Recorder(lambda r: httpx.Response(200, content=FIXTURE,
                                            headers={"content-type": "text/html"}))
    res = cr.fetch_queue(s, _client(rec, max_reports_per_run=2))
    assert (res.fetched, res.remaining, res.stopped) == (2, 3, "cap")
    assert len(rec.calls) == 2
    run = s.scalar(select(CollectorRun).where(CollectorRun.collector == "codal_report"))
    assert run.status == "ok" and "3 remain queued" in run.error
    # the newest periods went first
    fetched = {lt.tracing_no for lt in s.scalars(select(CodalLetter).where(
        CodalLetter.raw_document_id.is_not(None)))}
    assert fetched == {1004, 1003}
    assert cr.status(s)["queued"] == {"فخوز": 3}


def test_queue_order(seeded_session):
    s = seeded_session
    _add_letter(s, "فولاد", 1, "1405/08/30")                       # other ticker, newest
    _add_letter(s, "فخوز", 2, "1405/06/31")                        # فخوز canonical, older
    _add_letter(s, "فخوز", 3, "1405/07/30")                        # فخوز canonical, newer
    _add_letter(s, "فخوز", 4, "1405/08/30", superseded_by=3)       # superseded
    _add_letter(s, "فخوز", 5, "1405/08/30", status="failed",
                note=cr.ERROR_PAGE_NOTE)                             # earlier error page
    _add_letter(s, "فخوز", 6, "1405/05/31", status="deferred")      # never queued
    s.commit()
    assert [lt.tracing_no for lt in cr.build_queue(s)] == [3, 2, 4, 1, 5]


def test_error_page_not_stored_and_tried_once_per_run(seeded_session):
    s = seeded_session
    _add_letter(s, "فخوز", 7, "1405/08/30")
    s.commit()
    err = ("<html>متاسفانه سیستم با خطا مواجه شده است. خطای ناشناخته‌ای رخ داده است."
           "</html>").encode("utf-8")
    rec = Recorder(lambda r: httpx.Response(200, content=err,
                                            headers={"content-type": "text/html"}))
    res = cr.fetch_queue(s, _client(rec))
    assert res.fetched == 0 and res.error_pages == 1 and len(rec.calls) == 1
    lt = s.get(CodalLetter, 7)
    assert lt.raw_document_id is None and lt.parse_note == cr.ERROR_PAGE_NOTE
    assert [x.tracing_no for x in cr.build_queue(s)] == [7]  # retried in a later run


def test_routine_search_reads_page_one_once_fully_listed(seeded_session):
    company = seeded_session.scalar(select(Company).where(Company.ticker == "فخوز"))
    cr.mark_fully_listed("فخوز")
    client = FakeClient([[_item(30, "1405/08/30", "۱۴۰۵/۰۹/۰۴ ۱۳:۳۸:۴۹")],
                         [_item(10, "1405/07/30", "۱۴۰۵/۰۸/۰۴ ۱۳:۰۸:۲۸")]])
    collect_company(seeded_session, client, company)
    assert client.calls == [1]
    client2 = FakeClient(client.pages)
    collect_company(seeded_session, client2, company, max_pages=3)
    assert client2.calls == [1, 2, 3]


def test_config_from_env(monkeypatch):
    monkeypatch.setenv("ORECHAIN_CODAL_MIN_INTERVAL", "20")
    monkeypatch.setenv("ORECHAIN_CODAL_MAX_REPORTS_PER_RUN", "7")
    monkeypatch.setenv("ORECHAIN_CODAL_COOLDOWN_HOURS", "48")
    cfg = cr.load_config()
    assert (cfg.min_interval, cfg.max_reports_per_run, cfg.cooldown_hours) == (20, 7, 48)
    monkeypatch.delenv("ORECHAIN_CODAL_MIN_INTERVAL")
    assert cr.load_config().min_interval == 12
