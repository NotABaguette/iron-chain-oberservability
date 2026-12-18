"""Dates as providers write them: Excel dates, ISO, ``1960M01`` (World Bank), ``2026Q3``,
``2026-11`` (a month), ``03-Dec-2026``, ``Dec 3, 2026``, ``Nov-2026``, ``20261203``, slash
dates (day/month order found per file, or given), and Jalali ``1405/09/12`` (year 1300-1500).
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from orechain.core.jalali import to_gregorian
from orechain.core.textnorm import to_latin_digits

MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8,
          "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12}
EXCEL_EPOCH = date(1899, 12, 30)

_YMD = re.compile(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?:[T ][\d:.]+Z?)?$")
_YM = re.compile(r"^(\d{4})(?:-|/|M)(\d{1,2})$", re.I)
_YQ = re.compile(r"^(\d{4})-?Q([1-4])$", re.I)
_SLASH = re.compile(r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})(?: [\d:]+)?$")
_DMON = re.compile(r"^(\d{1,2})[ -]([A-Za-z]{3,9})\.?[ -,]*(\d{2}|\d{4})$")
_MOND = re.compile(r"^([A-Za-z]{3,9})\.?[ -](\d{1,2}),?[ ](\d{4})$")
_MONY = re.compile(r"^([A-Za-z]{3,9})\.?[ -]?(\d{2}|\d{4})$")
_COMPACT = re.compile(r"^(\d{4})(\d{2})(\d{2})$")


class AmbiguousDate(ValueError):
    """A slash date whose day/month order cannot be told (both parts ≤ 12)."""


def _month(name: str) -> int:
    m = MONTHS.get(name[:4].lower()) or MONTHS.get(name[:3].lower())
    if not m:
        raise ValueError(f"unknown month name {name!r}")
    return m


def _year(text: str) -> int:
    y = int(text)
    return y + 2000 if y < 100 else y


def _ymd(y: int, m: int, d: int) -> date:
    if 1300 <= y <= 1500:  # Jalali
        return to_gregorian(f"{y:04d}/{m:02d}/{d:02d}")
    return date(y, m, d)


def slash_parts(value) -> tuple[int, int] | None:
    """The first two parts of a ``dd/mm/yyyy``-shaped string (for order detection)."""
    if not isinstance(value, str):
        return None
    m = _SLASH.match(to_latin_digits(value).strip())
    return (int(m.group(1)), int(m.group(2))) if m else None


def infer_order(values) -> str | None:
    """``dmy`` / ``mdy`` from slash dates of one file; None when no part tells (or none);
    ``conflict`` when both orders are seen."""
    dmy = mdy = False
    for v in values:
        p = slash_parts(v)
        if p is None:
            continue
        if p[0] > 12:
            dmy = True
        if p[1] > 12:
            mdy = True
    if dmy and mdy:
        return "conflict"
    return "dmy" if dmy else "mdy" if mdy else None


def has_slash_dates(values) -> bool:
    return any(slash_parts(v) is not None for v in values)


def parse_date(value, order: str | None = None) -> date | None:
    """A Gregorian date, or None for an empty cell. Raises ValueError (or AmbiguousDate)."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, bool):
        raise ValueError("not a date")
    if isinstance(value, (int, float)):
        if 20000 <= value <= 80000:  # Excel serial day
            return EXCEL_EPOCH + timedelta(days=int(value))
        if 19000101 <= value <= 21001231 and float(value).is_integer():
            s = str(int(value))
            return date(int(s[:4]), int(s[4:6]), int(s[6:]))
        raise ValueError(f"not a date: {value!r}")
    s = to_latin_digits(str(value)).strip()
    if not s:
        return None
    if m := _YMD.match(s):
        return _ymd(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    if m := _YM.match(s):
        return _ymd(int(m.group(1)), int(m.group(2)), 1)
    if m := _YQ.match(s):
        return date(int(m.group(1)), 3 * int(m.group(2)) - 2, 1)
    if m := _COMPACT.match(s):
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    if m := _SLASH.match(s):
        a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if order is None:
            if a > 12:
                order = "dmy"
            elif b > 12:
                order = "mdy"
            elif a == b:
                return date(y, a, b)
            else:
                raise AmbiguousDate(s)
        return date(y, b, a) if order == "dmy" else date(y, a, b)
    if m := _DMON.match(s):
        return date(_year(m.group(3)), _month(m.group(2)), int(m.group(1)))
    if m := _MOND.match(s):
        return date(int(m.group(3)), _month(m.group(1)), int(m.group(2)))
    if m := _MONY.match(s):
        return date(_year(m.group(2)), _month(m.group(1)), 1)
    raise ValueError(f"not a date: {s!r}")


def looks_like_date(value, allow_numbers: bool = False) -> bool:
    """True for a cell that parses as a date; plain numbers only with ``allow_numbers``
    (a price column can hold numbers in the Excel-serial range)."""
    if isinstance(value, (int, float)) and not allow_numbers:
        return False
    try:
        return parse_date(value, order="dmy") is not None
    except ValueError:
        return False
