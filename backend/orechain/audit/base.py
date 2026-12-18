"""Shared pieces of the data audit: check results, the network stop, small formatters.

A check result is a plain dict (it goes straight into ``audit/latest.json`` and
``GET /api/quality``)::

    {"source": "ime", "check": "reparse", "status": "ok", "message_fa": "...",
     "counts": {...}, "samples": [...], "params": {...}}

``status`` is ``ok`` / ``warn`` / ``fail`` / ``skipped``. ``samples`` holds at most
``SAMPLES_MAX`` free-form rows. ``params`` (additive to the contract) names the thresholds
the check used. A skipped check also carries ``reason``: ``disabled`` (``--refetch 0``),
``no_window`` (nothing to compare with), ``refused`` (HTTP 401/403/429/451), ``error_status``
(any other non-200 answer), ``not_data`` (an answer that is not the source's JSON, e.g. a
captcha page) or ``unreachable`` (network error or timeout).
"""
from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Any

STATUSES = ("ok", "warn", "fail", "skipped")
SAMPLES_MAX = 10
SOURCES = ("ime", "codal", "fx")
SOURCE_NAMES = {"ime": "بورس کالا", "codal": "کدال", "fx": "دلار (TGJU)"}

SKIP_REASONS = {
    "disabled": "بازخوانی از منبع خاموش است (--refetch 0)؛ این بررسی به شبکه نیاز دارد.",
    "no_window": "پاسخ ذخیره‌شده‌ای برای مقایسه وجود ندارد.",
    "refused": "منبع درخواست را رد کرد؛ برای دور زدن آن تلاشی نشد.",
    "error_status": "منبع با خطا پاسخ داد؛ درخواست تکرار نشد.",
    "not_data": "پاسخ منبع داده نبود (شاید صفحه کپچا یا خطا)؛ درخواست تکرار نشد.",
    "unreachable": "منبع در دسترس نبود (خطای شبکه یا پایان زمان انتظار).",
}


class NetworkStop(Exception):
    """Stop the network part of a check at once (never retry around a block).

    ``kind`` is one of ``refused``, ``error_status``, ``not_data``, ``unreachable``.
    """

    def __init__(self, kind: str, reason: str):
        super().__init__(f"{kind}: {reason}")
        self.kind = kind
        self.reason = reason


def result(source: str, check: str, status: str, message_fa: str, counts: dict | None = None,
           samples: list | None = None, params: dict | None = None, **extra: Any) -> dict:
    if status not in STATUSES:
        raise ValueError(f"bad status {status!r}")
    out = {"source": source, "check": check, "status": status, "message_fa": message_fa,
           "counts": counts or {}, "samples": list(samples or [])[:SAMPLES_MAX]}
    if params:
        out["params"] = params
    out.update({k: v for k, v in extra.items() if v is not None})
    return out


def skipped(source: str, check: str, reason: str, detail: str | None = None,
            counts: dict | None = None, samples: list | None = None,
            params: dict | None = None) -> dict:
    msg = SKIP_REASONS.get(reason, reason)
    if detail:
        msg = f"{msg} ({detail})"
    return result(source, check, "skipped", msg, counts, samples, params, reason=reason)


def worst(statuses: list[str]) -> str:
    """Worst of ok/warn/fail (``skipped`` counts as ok)."""
    rank = {"ok": 0, "skipped": 0, "warn": 1, "fail": 2}
    best = "ok"
    for s in statuses:
        if rank.get(s, 0) > rank[best]:
            best = s
    return best


def iso_z(dt: datetime | None) -> str | None:
    """Aware or naive-UTC datetime → ``2026-12-18T19:00:00Z``."""
    if dt is None:
        return None
    if isinstance(dt, str):
        try:
            dt = datetime.fromisoformat(dt)
        except ValueError:
            return dt
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def fmt(n: float | int | None, digits: int = 0) -> str:
    """Number with thousands separators and Latin digits (for ``*_fa`` text)."""
    if n is None or (isinstance(n, float) and (math.isnan(n) or math.isinf(n))):
        return "-"
    return f"{n:,.{digits}f}"


def same(a: Any, b: Any) -> bool:
    """Equal, with a tiny relative tolerance for floats (both sides from the same code)."""
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, float) or isinstance(b, float):
        try:
            fa, fb = float(a), float(b)
        except (TypeError, ValueError):
            return a == b
        return math.isclose(fa, fb, rel_tol=1e-9, abs_tol=1e-9)
    return a == b


def plain(v: Any) -> Any:
    """JSON-friendly scalar (dates as ISO text, NaN as None)."""
    if v is None:
        return None
    if hasattr(v, "isoformat"):
        return v.isoformat()
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    return v
