import argparse
import json
from datetime import date
from pathlib import Path

from sqlalchemy import func, select

from orechain.collectors import ime
from orechain.models import CollectorRun, ImeTrade

FIX = Path(__file__).parent / "fixtures" / "ime"


def _bytes(name):
    return (FIX / name).read_bytes()


def _rows(name="steel_chain_1405_09.json"):
    return ime.decode_response(_bytes(name))


def test_decode_twice():
    rows = _rows()
    assert isinstance(rows, list) and len(rows) == 13
    assert rows[0]["GoodsName"].startswith("شمش بلوم")
    assert ime.decode_response(_bytes("empty.json")) == []
    assert ime.decode_response(b'{"d": ""}') == []
    assert ime.decode_response(json.dumps({"d": [{"a": 1}]}).encode()) == [{"a": 1}]


def test_convert_units_and_dates():
    rows = _rows()
    v = ime.convert_row(rows[0])  # bloom 150x150 5SP, 1405/09/02
    assert v["jdate"] == "1405/09/02" and (v["jyear"], v["jmonth"]) == (1405, 9)
    assert v["gdate"] == date(2026, 11, 23)
    # rial/kg -> rial/ton
    assert v["price_avg"] == 912_425 * 1000
    assert v["price_min"] == 905_999 * 1000 and v["price_max"] == 918_999 * 1000
    assert v["qty"] == 2000
    # TotalPrice is thousand rial = qty (t) x price (rial/kg)
    assert v["value_rial"] == 1_824_849_000 * 1000
    assert abs(v["value_rial"] / (v["qty"] * v["price_avg"]) - 1) < 1e-5  # Price is a rounded average
    assert v["category"] == "1-1-1" and v["unit"] == "تن"

    unsold = [r for r in rows if not r["Quantity"]][0]
    u = ime.convert_row(unsold)
    assert u["qty"] == 0 and u["price_avg"] is None and u["value_rial"] is None


def test_non_rial_rows_get_no_prices():
    raw = dict(_rows()[0], Currency="دلار")
    v = ime.convert_row(raw)
    assert v["price_avg"] is None and v["value_rial"] is None and v["qty"] == 2000
    raw = dict(_rows()[0], Unit="کیلوگرم")
    assert ime.convert_row(raw)["price_avg"] is None
    assert ime.convert_row(dict(_rows()[0], date="garbage")) is None


def test_report_keys():
    rows = _rows()
    keys = ime.assign_report_keys(rows)
    assert len(set(keys)) == len(keys)
    for r, k in zip(rows, keys):
        if r["xTalarReportPK"]:
            assert k == r["xTalarReportPK"]
        else:  # matching fills: synthetic negative key
            assert k < 0
    # deterministic and order independent
    assert sorted(ime.assign_report_keys(rows[::-1])) == sorted(keys)
    # byte-identical duplicates get distinct keys
    dup = [rows[-1], dict(rows[-1])]
    k2 = ime.assign_report_keys(dup)
    assert len(set(k2)) == 2 and all(k < 0 for k in k2)
    # a PK shared by two different rows (1387 data) is not trusted
    old = _rows("dup_pk_1387.json")
    assert {r["xTalarReportPK"] for r in old} == {1249}
    k3 = ime.assign_report_keys(old)
    assert len(set(k3)) == 2 and all(k < 0 for k in k3)


def test_upsert_idempotent(db_session):
    rows = _rows()
    st = ime.upsert_trades(db_session, rows, rules=[])
    assert st["inserted"] == 13 and st["updated"] == 0
    again = ime.upsert_trades(db_session, rows, rules=[])
    assert again["inserted"] == 0 and again["updated"] == 0 and again["unchanged"] == 13
    assert db_session.scalar(select(func.count(ImeTrade.id))) == 13
    # a corrected price updates in place
    changed = [dict(rows[0], Price=912_426.0)] + rows[1:]
    assert ime.upsert_trades(db_session, changed, rules=[])["updated"] == 1
    t = db_session.scalar(select(ImeTrade).where(ImeTrade.report_pk == 693351))
    assert t.price_avg == 912_426_000


def test_groups_and_trading_days():
    assert ime.parse_groups(None) == [(1, 1), (1, 49), (1, 97)]
    assert ime.parse_groups(["1", "49", "4-96"]) == [(1, 1), (1, 49), (4, 96)]
    assert ime.has_trading_days("1405/09/01", "1405/09/07")
    assert not ime.has_trading_days("1405/01/01", "1405/01/04")  # Nowruz
    assert not ime.has_trading_days("1405/09/05", "1405/09/06")  # Thu + Fri


def test_run_zero_row_window_resume_and_force(db_engine, monkeypatch):
    fixture, empty = _bytes("steel_chain_1405_09.json"), _bytes("empty.json")
    calls = []

    def fake_post(self, method, body):
        calls.append((body["Cat"], body["GregorianFromDate"], body["GregorianToDate"]))
        return fixture if body["Cat"] == 1 else empty

    monkeypatch.setattr(ime._Http, "post", fake_post)
    args = argparse.Namespace(date_from="1405/09/01", date_to="1405/09/07", cats=["1", "49"])
    assert ime.run(args) == 0
    from orechain.core.db import session_scope
    with session_scope() as s:
        runs = {r.window: r for r in s.scalars(select(CollectorRun).where(
            CollectorRun.collector == "ime"))}
        assert runs["1-1:1405/09/01-1405/09/07"].status == "ok"
        assert runs["1-1:1405/09/01-1405/09/07"].rows == 13
        assert runs["1-49:1405/09/01-1405/09/07"].status == "empty"
        n = s.scalar(select(func.count(ImeTrade.id)))
    assert n == 13

    calls.clear()
    assert ime.run(args) == 0  # ok window skipped, empty one retried
    assert calls == [(49, "1405/09/01", "1405/09/07")]

    calls.clear()
    assert ime.run(argparse.Namespace(**vars(args), force=True)) == 0
    assert len(calls) == 2
    with session_scope() as s:
        assert s.scalar(select(func.count(ImeTrade.id))) == 13


def test_failed_month_splits_into_weeks(db_engine, monkeypatch):
    fixture = _bytes("steel_chain_1405_09.json")

    def fake_post(self, method, body):
        if body["GregorianFromDate"] == "1405/08/01" and body["GregorianToDate"] == "1405/08/30":
            raise RuntimeError("boom")
        return fixture

    monkeypatch.setattr(ime._Http, "post", fake_post)
    args = argparse.Namespace(date_from="1405/08/01", date_to="1405/08/30", cats=["1"])
    assert ime.run(args) == 0
    from orechain.core.db import session_scope
    with session_scope() as s:
        runs = {r.window: r.status for r in s.scalars(select(CollectorRun))}
    assert runs["1-1:1405/08/01-1405/08/30"] == "ok"
    assert runs["1-1:1405/08/01-1405/08/07"] == "ok"
    assert len(runs) == 6  # month + 5 weeks
