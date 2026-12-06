"""Jalali calendar helpers on top of ``persiantools``.

String formats: a day is ``"1405/08/30"``, a month (``ym``) is ``"1405/08"``.
Parsers accept Persian or Latin digits and ``/`` or ``-`` separators.
Iterators are inclusive of both ends.
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import date, timedelta

from persiantools.jdatetime import JalaliDate

from orechain.core.textnorm import to_latin_digits

_DAY_RE = re.compile(r"^\s*(\d{4})\s*[/\-.]\s*(\d{1,2})\s*[/\-.]\s*(\d{1,2})\s*$")
_YM_RE = re.compile(r"^\s*(\d{4})\s*[/\-.]\s*(\d{1,2})\s*$")

DateLike = str | date | JalaliDate


# --- days --------------------------------------------------------------

def parse_jdate(text: str) -> JalaliDate:
    """``"۱۴۰۵/۰۸/۳۰"`` or ``"1405-8-30"`` → JalaliDate. Raises ValueError."""
    m = _DAY_RE.match(to_latin_digits(str(text)))
    if not m:
        raise ValueError(f"not a Jalali date: {text!r}")
    y, mo, d = (int(g) for g in m.groups())
    return JalaliDate(y, mo, d)  # validates ranges


def format_jdate(value: DateLike) -> str:
    """JalaliDate, Gregorian ``date`` or Jalali string → ``"1405/08/30"``."""
    jd = to_jalali(value)
    return f"{jd.year:04d}/{jd.month:02d}/{jd.day:02d}"


def to_jalali(value: DateLike) -> JalaliDate:
    if isinstance(value, JalaliDate):
        return value
    if isinstance(value, date):
        return JalaliDate.to_jalali(value)
    return parse_jdate(value)


def to_gregorian(value: DateLike) -> date:
    """Jalali string / JalaliDate → Gregorian ``date`` (a ``date`` passes through)."""
    if isinstance(value, date):
        return value
    return to_jalali(value).to_gregorian()


def jdate_str(gdate: date) -> str:
    """Gregorian ``date`` → ``"1405/08/30"``."""
    return format_jdate(gdate)


def jym(value: DateLike) -> tuple[int, int]:
    """Any date → ``(jyear, jmonth)``."""
    jd = to_jalali(value)
    return jd.year, jd.month


def today_jalali() -> str:
    return format_jdate(JalaliDate.today())


# --- months ------------------------------------------------------------

def parse_ym(text: str | tuple[int, int]) -> tuple[int, int]:
    """``"1405/08"`` (Persian digits ok) → ``(1405, 8)``. Tuples pass through."""
    if isinstance(text, tuple):
        y, m = text
    else:
        match = _YM_RE.match(to_latin_digits(str(text)))
        if not match:
            raise ValueError(f"not a Jalali month: {text!r}")
        y, m = int(match.group(1)), int(match.group(2))
    if not 1 <= m <= 12:
        raise ValueError(f"month out of range: {text!r}")
    return int(y), int(m)


def format_ym(jyear: int, jmonth: int) -> str:
    return f"{jyear:04d}/{jmonth:02d}"


def add_months(jyear: int, jmonth: int, n: int) -> tuple[int, int]:
    idx = jyear * 12 + (jmonth - 1) + n
    return idx // 12, idx % 12 + 1


def iter_months(start: str | tuple[int, int], end: str | tuple[int, int]) -> Iterator[tuple[int, int]]:
    """Yield ``(jyear, jmonth)`` from start to end inclusive."""
    y, m = parse_ym(start)
    ey, em = parse_ym(end)
    while (y, m) <= (ey, em):
        yield y, m
        y, m = add_months(y, m, 1)


def days_in_month(jyear: int, jmonth: int) -> int:
    return JalaliDate.days_in_month(jmonth, jyear)


def month_first_day(jyear: int, jmonth: int) -> str:
    return f"{jyear:04d}/{jmonth:02d}/01"


def month_last_day(jyear: int, jmonth: int) -> str:
    return f"{jyear:04d}/{jmonth:02d}/{days_in_month(jyear, jmonth):02d}"


# --- backfill windows --------------------------------------------------

def iter_windows(start: DateLike, end: DateLike, kind: str = "week") -> Iterator[tuple[str, str]]:
    """Split ``[start, end]`` into windows of Jalali day strings ``(from, to)``.

    ``kind="week"``: consecutive 7-day windows starting at ``start``.
    ``kind="month"``: Jalali calendar months, clipped to start/end.
    ``kind="day"``: one window per day. The last window is clipped to ``end``.
    """
    g_start, g_end = to_gregorian(start), to_gregorian(end)
    if g_start > g_end:
        return
    if kind in ("day", "week"):
        step = timedelta(days=1 if kind == "day" else 7)
        cur = g_start
        while cur <= g_end:
            last = min(cur + step - timedelta(days=1), g_end)
            yield format_jdate(cur), format_jdate(last)
            cur = last + timedelta(days=1)
    elif kind == "month":
        cur = g_start
        while cur <= g_end:
            y, m = jym(cur)
            last = min(to_gregorian(month_last_day(y, m)), g_end)
            yield format_jdate(cur), format_jdate(last)
            cur = last + timedelta(days=1)
    else:
        raise ValueError(f"unknown window kind: {kind!r}")
