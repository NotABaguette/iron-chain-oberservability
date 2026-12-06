"""Persian text normalisation and number parsing."""
from __future__ import annotations

import re

_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_CHARS = str.maketrans({
    "ي": "ی", "ى": "ی", "ك": "ک",
    "‌": None, "‍": None, "ـ": None,  # ZWNJ, ZWJ, tatweel
    "‎": None, "‏": None, "﻿": None,  # LRM, RLM, BOM
})
_WS = re.compile(r"\s+")


def to_latin_digits(text: str) -> str:
    return text.translate(_DIGITS)


def normalize_fa(text: str | None) -> str:
    """Latin digits, Persian ی/ک, no ZWNJ/ZWJ/tatweel, single spaces, stripped.

    Note: ZWNJ is removed (not replaced by a space), so «می‌شود» → «میشود».
    """
    if text is None:
        return ""
    text = str(text).translate(_DIGITS).translate(_CHARS)
    return _WS.sub(" ", text).strip()


_EMPTY = {"", "-", "--", "—", "–", "_", ".", "n/a", "na", "null", "none"}


def to_number(text) -> float | None:
    """Parse a number written with Persian/Arabic or Latin digits.

    Handles thousands separators (``,`` ``٬`` ``،`` and spaces), decimal ``.``/``٫``, ``(123)`` and leading/trailing minus as negative, and a trailing ``%``.
    Empty or dash-only input returns None; unparseable text raises ValueError.
    Numbers (int/float) pass through as float.
    """
    if text is None:
        return None
    if isinstance(text, bool):
        raise ValueError(f"not a number: {text!r}")
    if isinstance(text, (int, float)):
        return float(text)
    s = normalize_fa(str(text)).replace("−", "-").replace("−", "-")
    if s.lower() in _EMPTY:
        return None
    negative = False
    if s.startswith("(") and s.endswith(")"):
        negative, s = True, s[1:-1].strip()
    s = s.rstrip("%").strip()
    if s.startswith("-"):
        negative, s = not negative, s[1:].strip()
    elif s.endswith("-"):
        negative, s = not negative, s[:-1].strip()
    s = s.lstrip("+")
    s = re.sub(r"[,٬،\s']", "", s)
    s = s.replace("٫", ".")
    if not re.fullmatch(r"\d+(\.\d*)?|\.\d+", s):
        raise ValueError(f"not a number: {text!r}")
    value = float(s)
    return -value if negative else value
