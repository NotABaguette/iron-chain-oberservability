"""The app clock: ``ORECHAIN_NOW``, freezing, Tehran days and Saturday weeks."""
from __future__ import annotations

from datetime import UTC, date, datetime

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
