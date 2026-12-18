"""The app's clock and Tehran calendar helpers (game day, game week).

- ``now()``: aware UTC time. ``ORECHAIN_NOW`` (an ISO time such as
  ``2026-12-07T15:00:00+03:30`` or ``2026-12-07T11:30:00Z``; a time without an offset is
  read as UTC) overrides it, for demo capture and hands-on runs. Tests use ``freeze()``.
- Tehran time (``Asia/Tehran``; no DST since 2022) decides the game day. When the system
  time-zone database is missing or too old to know that, a fixed UTC+03:30 is used
  (same rule as the scheduler).
- A game week runs Saturday–Friday; ``week`` is the Jalali date of its Saturday.
"""
from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, time, timedelta, timezone, tzinfo

from orechain.core.jalali import format_jdate, to_gregorian

ENV_VAR = "ORECHAIN_NOW"
IRST = timezone(timedelta(hours=3, minutes=30), "IRST")
SATURDAY = 5  # date.weekday(): Monday 0 … Saturday 5, Sunday 6


def _tehran(key: str = "Asia/Tehran") -> tzinfo:
    try:
        from zoneinfo import ZoneInfo
        zone = ZoneInfo(key)
        if datetime(2024, 7, 1, 12, tzinfo=zone).utcoffset() != IRST.utcoffset(None):
            return IRST
        return zone
    except Exception:
        return IRST


TEHRAN = _tehran()

_frozen: datetime | None = None


def _aware(dt: datetime) -> datetime:
    return dt.astimezone(UTC) if dt.tzinfo else dt.replace(tzinfo=UTC)


def parse_iso(text: str) -> datetime:
    """ISO time → aware UTC. ``Z`` is accepted; a time without an offset is UTC."""
    value = text.strip()
    if value.endswith(("Z", "z")):
        value = value[:-1] + "+00:00"
    return _aware(datetime.fromisoformat(value))


def now() -> datetime:
    """Current time (aware, UTC), or the frozen / ``ORECHAIN_NOW`` time."""
    if _frozen is not None:
        return _frozen
    env = os.environ.get(ENV_VAR, "").strip()
    if env:
        try:
            return parse_iso(env)
        except ValueError:
            pass  # a bad value is ignored rather than stopping the server
    return datetime.now(UTC)


def set_now(value: datetime | str | None) -> None:
    """Freeze the clock at ``value`` (``None`` unfreezes)."""
    global _frozen
    if value is None:
        _frozen = None
    elif isinstance(value, str):
        _frozen = parse_iso(value)
    else:
        _frozen = _aware(value)


@contextmanager
def freeze(value: datetime | str) -> Iterator[None]:
    prev = _frozen
    set_now(value)
    try:
        yield
    finally:
        set_now(prev)


# --- Tehran ------------------------------------------------------------------------

def tehran(dt: datetime | None = None) -> datetime:
    return _aware(dt or now()).astimezone(TEHRAN)


def tehran_date(dt: datetime | None = None) -> date:
    """The Gregorian date of the Tehran day at ``dt`` (default: now)."""
    return tehran(dt).date()


def tehran_day(dt: datetime | None = None) -> str:
    """Jalali day string ``"1405/09/27"`` of the Tehran day at ``dt`` (default: now)."""
    return format_jdate(tehran_date(dt))


def week_start(d: date) -> date:
    """The Saturday on or before ``d``."""
    return d - timedelta(days=(d.weekday() - SATURDAY) % 7)


def week_of(value: date | str) -> str:
    """Jalali date of the game week's Saturday for a Gregorian date or Jalali day string."""
    return format_jdate(week_start(to_gregorian(value)))


def this_week(dt: datetime | None = None) -> str:
    return week_of(tehran_date(dt))


def day_start(d: date | str) -> datetime:
    """Tehran midnight starting day ``d``, as aware UTC."""
    return datetime.combine(to_gregorian(d), time(0, 0), tzinfo=TEHRAN).astimezone(UTC)


def day_end(d: date | str) -> datetime:
    """The last second of Tehran day ``d`` (23:59:59 local), as aware UTC."""
    return day_start(to_gregorian(d) + timedelta(days=1)) - timedelta(seconds=1)


def add_days(day: str, n: int) -> str:
    """Jalali day string ``n`` days after ``day``."""
    return format_jdate(to_gregorian(day) + timedelta(days=n))


def iso(dt: datetime | None) -> str | None:
    """``2026-12-18T19:00:00Z`` (UTC, whole seconds)."""
    if dt is None:
        return None
    return _aware(dt).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")
