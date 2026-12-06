import pytest

from orechain.core.textnorm import normalize_fa, to_number


def test_normalize_fa():
    assert normalize_fa("  علي‌رضا  ك ") == "علیرضا ک"
    assert normalize_fa("۱۲۳٤٥") == "12345"
    assert normalize_fa("آهنــ اسفنجى\n\t ") == "آهن اسفنجی"
    assert normalize_fa(None) == ""


@pytest.mark.parametrize("text,expected", [
    ("۱۲٬۳۴۵", 12345.0),
    ("1,234,567", 1234567.0),
    ("(1,234)", -1234.0),
    ("-12.5", -12.5),
    ("12-", -12.0),
    ("۳٫۵", 3.5),
    ("  ۸۲۱،۴۰۲،۵۰۷ ", 821402507.0),
    ("15%", 15.0),
    (42, 42.0),
    ("", None),
    ("  ", None),
    ("-", None),
    ("—", None),
    (None, None),
])
def test_to_number(text, expected):
    assert to_number(text) == expected


def test_to_number_rejects_garbage():
    with pytest.raises(ValueError):
        to_number("abc")
    with pytest.raises(ValueError):
        to_number("1405/08")
