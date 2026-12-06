import argparse
import json
from datetime import date
from pathlib import Path

from sqlalchemy import select

from orechain.collectors import fx_tgju
from orechain.models import CollectorRun, FxRate, RawDocument

FIX = Path(__file__).parent / "fixtures" / "fx"


def _data(slug):
    return json.loads((FIX / f"{slug}.json").read_text(encoding="utf-8"))["data"]


def test_parse_free_dollar_columns():
    rows, skipped = fx_tgju.parse_rows(_data("price_dollar_rl"))
    assert skipped == 0 and len(rows) == 6
    assert rows == sorted(rows, key=lambda r: r.gdate)  # oldest first
    by = {r.gdate: r for r in rows}
    # 2026/12/02: open 2,950,300 low 2,950,000 high 2,988,000 close 2,950,000
    r = by[date(2026, 12, 2)]
    assert (r.open, r.low, r.high, r.close) == (2_950_300, 2_950_000, 2_988_000, 2_950_000)
    assert r.jdate == "1405/09/11"
    assert by[date(2026, 12, 5)].jdate == "1405/09/14"
    order = fx_tgju.check_column_order(rows)
    assert order["varied"] >= 3 and order["consistent"] == order["varied"]


def test_parse_nima_and_bad_rows():
    data = _data("nima_sell_usd")
    data += [
        ["0", "0", "0", "0", "", "", "2026/01/01", "1404/10/11"],        # zero close -> skipped
        ["x", "1", "2", "abc", "", "", "2026/01/02", "1404/10/12"],      # unparseable close
        ["5", "4", "6", "5", "", "", "not a date", ""],                  # bad date
        ["0", "1,000", "1,200", "1,100", "", "", "2026/01/03", "1404/10/13"],  # zero open -> NULL
    ]
    rows, skipped = fx_tgju.parse_rows(data)
    assert skipped == 3
    nima = [r for r in rows if r.gdate >= date(2026, 11, 1)]
    assert len(nima) == 6
    assert nima[-1].close == 1_971_463 and nima[-1].gdate == date(2026, 11, 30)
    odd = [r for r in rows if r.gdate == date(2026, 1, 3)][0]
    assert odd.open is None and odd.close == 1100
    assert all(r.close > 0 for r in rows)


def test_upsert_is_idempotent(db_session):
    rows, _ = fx_tgju.parse_rows(_data("price_dollar_rl"))
    assert fx_tgju.upsert_rates(db_session, "free", rows)["inserted"] == 6
    again = fx_tgju.upsert_rates(db_session, "free", rows)
    assert again == {"inserted": 0, "updated": 0, "unchanged": 6}
    r = db_session.scalar(select(FxRate).where(FxRate.gdate == date(2026, 12, 2)))
    assert (r.kind, r.jyear, r.jmonth, r.close) == ("free", 1405, 9, 2_950_000)


def test_run_with_stubbed_http(db_engine, monkeypatch):
    payload = {slug: (FIX / f"{slug}.json").read_bytes() for slug in fx_tgju.SERIES.values()}

    class FakeResp:
        def __init__(self, content):
            self.content = content

        def json(self):
            return json.loads(self.content)

    def fake_get(self, url, params):
        return FakeResp(payload[url.rsplit("/", 1)[1]])

    monkeypatch.setattr(fx_tgju._Http, "get", fake_get)
    assert fx_tgju.run(argparse.Namespace(full=True)) == 0
    assert fx_tgju.run(argparse.Namespace(full=True)) == 0  # second run: no duplicates
    from orechain.core.db import session_scope
    with session_scope() as s:
        kinds = sorted(s.scalars(select(FxRate.kind)).all())
        assert kinds.count("free") == 6 and kinds.count("nima") == 6
        runs = s.scalars(select(CollectorRun).where(CollectorRun.collector == "fx_tgju")).all()
        assert len(runs) == 4 and all(r.status == "ok" for r in runs)
        assert s.scalar(select(RawDocument.source)) == "tgju"
