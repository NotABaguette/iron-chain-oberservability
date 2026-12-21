"""IME settlement groups (owner decision 2026-12-21: "cash payment and credit payment, separate
everything").

IME's «نوع تسویه» (``Tasvieh``, stored as ``ImeTrade.settlement``) says how a lot may be paid.
It is separate from the contract type (نقدی / سلف / نسیه), which the benchmark rules fix.

- ``cash`` «پرداخت نقدی»: «نقدی».
- ``credit`` «با امکان پرداخت اعتباری»: «نقدی / اعتباری» or «اعتباری». The report does not say
  how each buyer paid, so the label says "allowed", not "paid".
- ``unknown`` «نامشخص»: the field is empty (old trades).

Every product has one headline group, fixed in seeds/products.yaml (``Product.ime_settlement``)
and never switched by the data. Prices of the two groups are never averaged together.
"""
from __future__ import annotations

import re

CASH, CREDIT, UNKNOWN = "cash", "credit", "unknown"
GROUPS = (CASH, CREDIT, UNKNOWN)
HEADLINE_GROUPS = (CASH, CREDIT)
NAMES_FA = {CASH: "پرداخت نقدی", CREDIT: "با امکان پرداخت اعتباری", UNKNOWN: "نامشخص"}
# IME texts per labelled group, for method lines and documentation.
TEXTS_FA = {CASH: ("نقدی",), CREDIT: ("نقدی / اعتباری", "اعتباری")}
DEFAULT_HEADLINE = CASH
BREAK_REASON_FA = ("از این نقطه «نوع تسویه» در گزارش بورس کالا آمده است؛ رقم‌های پیش از آن از "
                   "معامله‌های بدون نوع تسویه است و ممکن است هر دو گروه نقدی و اعتباری را در بر "
                   "بگیرد.")


def group_of(text: str | None) -> str:
    """IME «نوع تسویه» text -> ``cash`` / ``credit`` / ``unknown``."""
    if not text:
        return UNKNOWN
    t = re.sub(r"\s+", "", str(text)).replace("ي", "ی").replace("ك", "ک")
    if "اعتبار" in t:
        return CREDIT
    if t == "نقدی":
        return CASH
    return UNKNOWN


def headline_of(value: str | None) -> str:
    """A product's stored ``ime_settlement`` -> its headline group (``cash`` when unset)."""
    return value if value in HEADLINE_GROUPS else DEFAULT_HEADLINE


def name_fa(group: str) -> str:
    return NAMES_FA.get(group, group)
