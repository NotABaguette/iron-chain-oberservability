"""The app clock: ``ORECHAIN_NOW``, freezing, Tehran days and Saturday weeks."""
from __future__ import annotations

from datetime import UTC, date, datetime

from test_api_auth import app_db  # noqa: F401  (fixture)

from orechain.core import clock


def test_now_override(monkeypatch):
    monkeypatch.delenv(clock.ENV_VAR, raising=False)
    real = clock.now()
    assert real.tzinfo is not None and abs((datetime.now(UTC) - real).total_seconds()) < 5
    monkeypatch.setenv(clock.ENV_VAR, "2026-12-07T15:00:00+03:30")
    assert clock.now() == datetime(2026, 12, 7, 11, 30, tzinfo=UTC)
    monkeypatch.setenv(clock.ENV_VAR, "2026-12-07T11:30:00")  # no offset: UTC
    assert clock.now() == datetime(2026, 12, 7, 11, 30, tzinfo=UTC)
    monkeypatch.setenv(clock.ENV_VAR, "not a time")  # ignored, not fatal
    assert abs((clock.now() - real).total_seconds()) < 5
    with clock.freeze("2026-01-01T00:00:00Z"):
        assert clock.now() == datetime(2026, 1, 1, tzinfo=UTC)  # freeze beats the variable
    assert clock.now() != datetime(2026, 1, 1, tzinfo=UTC)


def test_tehran_day_and_week():
    with clock.freeze("2026-12-18T20:29:59Z"):  # Friday 23:59:59 Tehran
        assert clock.tehran_day() == "1405/09/27" and clock.this_week() == "1405/09/21"
    with clock.freeze("2026-12-18T20:30:00Z"):  # Saturday 00:00 Tehran
        assert clock.tehran_day() == "1405/09/28" and clock.this_week() == "1405/09/28"
    assert clock.week_start(date(2026, 12, 5)) == date(2026, 12, 5)  # a Saturday
    assert clock.week_start(date(2026, 12, 11)) == date(2026, 12, 5)  # Friday
    assert clock.week_of("1405/09/16") == "1405/09/14"
    assert clock.iso(clock.day_end("1405/09/27")) == "2026-12-18T20:29:59Z"
    assert clock.iso(clock.day_start("1405/09/28")) == "2026-12-18T20:30:00Z"
    assert clock.add_days("1405/06/31", 1) == "1405/07/01"
    assert clock.iso(clock.parse_iso("2026-12-07T09:00:00.75Z")) == "2026-12-07T09:00:00Z"


def test_quality_and_metrics_follow_the_app_clock(app_db, monkeypatch):  # noqa: F811
    """``ORECHAIN_NOW`` moves /api/quality, the audit day and the metrics' default today."""
    from fastapi.testclient import TestClient
    from test_api_auth import login

    from orechain import audit
    from orechain.api.app import create_app
    from orechain.metrics import common, freshness, invalidate_cache
    from orechain.metrics import quality as q

    c = TestClient(create_app(dev_no_auth=False, host="127.0.0.1"))
    assert login(c, "vi").status_code == 200

    def ime_data_age(iso: str) -> int | None:
        """Age in days of the IME data stale issue, ``None`` when there is none."""
        monkeypatch.setenv(clock.ENV_VAR, iso)
        invalidate_cache()
        r = c.get("/api/quality")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["generated_at"] == iso
        ime = next(x for x in body["sources"] if x["source"] == "ime")
        return next((i["detail"]["age_days"] for i in ime["issues"] if i["code"] == "stale"
                     and i["detail"]["kind"] == "data"), None)

    # the world's IME data ends 1405/08/12 (2026-11-03): fresh a day later, stale months later
    assert ime_data_age("2026-11-04T09:00:00Z") is None
    assert ime_data_age("2027-03-01T09:00:00Z") == 118
    assert q.tehran_today() == date(2027, 3, 1) == audit._tehran_today()
    assert common.today_g() == date(2027, 3, 1) and common.current_ym() == "1405/12"
    assert {f["source"]: f["status"] for f in freshness.freshness(app_db)}["ime"] == "stale"
    with clock.freeze("2026-12-18T20:30:00Z"):  # Saturday 00:00 in Tehran, Friday in UTC
        assert q.tehran_today() == date(2026, 12, 19) == common.today_g()
