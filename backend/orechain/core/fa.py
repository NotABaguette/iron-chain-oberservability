"""Persian number and date wording for user-facing sentences (``*_fa`` fields).

JSON numbers stay numbers with Latin digits; these helpers only build prose:
Persian digits, «٬» thousands separator, «٫» decimal point, «٪» percent sign.
Prices in prose are in toman per kilogram (rial per ton ÷ 10,000), the unit steel traders
quote; the dollar is in toman.
"""
from __future__ import annotations

_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
MONTHS = ("فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور", "مهر", "آبان", "آذر",
          "دی", "بهمن", "اسفند")


def digits(text: str | int | float) -> str:
    return str(text).translate(_DIGITS)


def num(value: float | int | None, nd: int = 0) -> str:
    """``1234567.8`` → ``۱٬۲۳۴٬۵۶۸`` (``nd`` decimals; trailing zeros dropped)."""
    if value is None:
        return "—"
    if nd <= 0:
        text = f"{round(value):,}"
    else:
        text = f"{value:,.{nd}f}"
        if "." in text:
            text = text.rstrip("0").rstrip(".")
    return digits(text.replace(",", "٬").replace(".", "٫"))


def pct(value: float | None, nd: int = 0, sign: bool = False) -> str:
    """``3.14`` → ``۳٪``; ``sign=True`` adds «+» / «−»."""
    if value is None:
        return "—"
    text = num(abs(value) if sign else value, nd)
    if text in ("-۰", "−۰"):
        text = "۰"
    if sign:
        if round(value, nd) > 0:
            return f"+{text}٪"
        if round(value, nd) < 0:
            return f"−{text}٪"
    return text.replace("-", "−") + "٪"


def ratio_pct(value: float | None, nd: int = 0) -> str:
    """A fraction (0.174) as a percentage ``۱۷٪``."""
    return pct(value * 100 if value is not None else None, nd)


def toman_kg(rial_per_ton: float | None) -> str:
    """Rial per ton → ``۸۲٬۱۴۰ تومان/کیلو``."""
    if rial_per_ton is None:
        return "—"
    return f"{num(rial_per_ton / 10_000)} تومان/کیلو"


def toman(rial: float | None) -> str:
    """Rial → ``۲۹۴٬۰۰۰ تومان``."""
    if rial is None:
        return "—"
    return f"{num(rial / 10)} تومان"


def month_name(ym: str) -> str:
    """``"1405/08"`` → ``آبان ۱۴۰۵``."""
    y, m = ym.split("/")[:2]
    return f"{MONTHS[int(m) - 1]} {digits(int(y))}"


def day_name(day: str) -> str:
    """``"1405/09/12"`` → ``۱۲ آذر``."""
    _, m, d = day.split("/")
    return f"{digits(int(d))} {MONTHS[int(m) - 1]}"


def tons(value: float | None) -> str:
    """Tons in prose: ``۱۲۶ هزار تن`` above 10,000, else ``۸٬۴۵۰ تن``."""
    if value is None:
        return "—"
    if abs(value) >= 10_000:
        return f"{num(value / 1000)} هزار تن"
    return f"{num(value)} تن"
