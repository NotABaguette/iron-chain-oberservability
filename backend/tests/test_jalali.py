from datetime import date

import pytest

from orechain.core import jalali as j


def test_parse_and_format_persian_digits():
    jd = j.parse_jdate("۱۴۰۵/۰۸/۳۰")
    assert (jd.year, jd.month, jd.day) == (1405, 8, 30)
    assert j.format_jdate(jd) == "1405/08/30"
    assert j.format_jdate("1405-8-3") == "1405/08/03"


def test_invalid_dates():
    with pytest.raises(ValueError):
        j.parse_jdate("1405/13/01")
    with pytest.raises(ValueError):
        j.parse_jdate("not a date")
    with pytest.raises(ValueError):
        j.parse_ym("1405/13")


def test_gregorian_round_trip():
    assert j.to_gregorian("1403/01/01") == date(2024, 3, 20)
    assert j.jdate_str(date(2024, 3, 20)) == "1403/01/01"
    assert j.jym(date(2024, 3, 19)) == (1402, 12)
    assert j.to_gregorian(date(2024, 1, 1)) == date(2024, 1, 1)


def test_ym():
    assert j.parse_ym("۱۴۰۵/۰۸") == (1405, 8)
    assert j.format_ym(1405, 8) == "1405/08"
    assert j.add_months(1404, 12, 1) == (1405, 1)
    assert j.add_months(1405, 1, -1) == (1404, 12)
    assert list(j.iter_months("1404/11", "1405/02")) == [(1404, 11), (1404, 12), (1405, 1), (1405, 2)]
    assert list(j.iter_months("1405/02", "1405/01")) == []


def test_month_bounds():
    assert j.month_first_day(1405, 8) == "1405/08/01"
    assert j.month_last_day(1405, 1) == "1405/01/31"
    assert j.month_last_day(1405, 8) == "1405/08/30"
    assert j.month_last_day(1403, 12) == "1403/12/30"  # leap year
    assert j.month_last_day(1404, 12) == "1404/12/29"


def test_week_windows():
    w = list(j.iter_windows("1405/08/01", "1405/08/16", "week"))
    assert w == [("1405/08/01", "1405/08/07"), ("1405/08/08", "1405/08/14"),
                 ("1405/08/15", "1405/08/16")]


def test_month_windows_cross_year():
    w = list(j.iter_windows("1404/12/20", "1405/02/05", "month"))
    assert w == [("1404/12/20", "1404/12/29"), ("1405/01/01", "1405/01/31"),
                 ("1405/02/01", "1405/02/05")]


def test_windows_empty_and_bad_kind():
    assert list(j.iter_windows("1405/02/01", "1405/01/01")) == []
    with pytest.raises(ValueError):
        list(j.iter_windows("1405/01/01", "1405/01/02", "year"))
