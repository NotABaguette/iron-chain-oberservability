"""Shared helpers for the metrics layer: cache, month grid, reference data, FX, VAT.

All monthly series use Jalali month keys ``"1405/08"``; days use ``"1405/08/30"``.
Money is rial per ton unless a function says otherwise.
"""
from __future__ import annotations

import copy
import functools
import math
import threading
import time
from collections.abc import Callable, Iterable
from datetime import date, timedelta
from typing import Any

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from orechain.core import clock
from orechain.core.jalali import add_months, format_ym, jdate_str, parse_ym
from orechain.core.settlement import headline_of
from orechain.models import (ChainLink, Company, EnergyTariff, FxRate, OfficialRatio, Product)

# --- VAT -----------------------------------------------------------------------
# Value-added-tax rate by Jalali year, used to turn ``inc_vat`` observations into ex-VAT.
# TO BE CONFIRMED: 9% up to 1402, 10% from 1403. Edit only here.
VAT_TABLE: list[tuple[int, float]] = [  # (first Jalali year the rate applies, rate)
    (0, 0.09),
    (1403, 0.10),
]


def vat_rate(jyear: int) -> float:
    rate = VAT_TABLE[0][1]
    for start, r in VAT_TABLE:
        if jyear >= start:
            rate = r
    return rate


# --- cache ---------------------------------------------------------------------
CACHE_TTL_SECONDS = 300


class MetricsCache:
    """Small in-process TTL cache; ``invalidate()`` after any admin write."""

    def __init__(self, ttl: float = CACHE_TTL_SECONDS):
        self.ttl = ttl
        self._data: dict[tuple, tuple[float, Any]] = {}
        self._lock = threading.Lock()
        self.generation = 0

    def get(self, key: tuple) -> tuple[bool, Any]:
        with self._lock:
            hit = self._data.get(key)
            if hit is None:
                return False, None
            at, value = hit
            if time.monotonic() - at > self.ttl:
                self._data.pop(key, None)
                return False, None
            return True, value

    def put(self, key: tuple, value: Any, generation: int) -> None:
        with self._lock:
            if generation != self.generation:  # invalidated while computing
                return
            if len(self._data) > 2000:
                self._data.clear()
            self._data[key] = (time.monotonic(), value)

    def invalidate(self) -> None:
        with self._lock:
            self._data.clear()
            self.generation += 1

    def __len__(self) -> int:
        return len(self._data)


CACHE = MetricsCache()


def invalidate_cache() -> None:
    CACHE.invalidate()


def cached(func: Callable) -> Callable:
    """Cache ``func(session, *args, **kwargs)`` on (name, args, kwargs, database url).

    Results are deep-copied on the way out so callers may modify them freely.
    """
    @functools.wraps(func)
    def wrapper(session: Session, *args, **kwargs):
        bind = session.get_bind()
        key = (func.__module__, func.__qualname__, str(bind.url), args,
               tuple(sorted(kwargs.items())))
        ok, value = CACHE.get(key)
        if not ok:
            gen = CACHE.generation
            value = func(session, *args, **kwargs)
            CACHE.put(key, value, gen)
        return copy.deepcopy(value)
    wrapper.uncached = func  # type: ignore[attr-defined]
    return wrapper


# --- numbers -------------------------------------------------------------------

def num(value: Any, digits: int | None = None) -> float | None:
    """float or None (NaN/inf/None → None), optionally rounded."""
    if value is None:
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return round(f, digits) if digits is not None else f


def div(a: float | None, b: float | None) -> float | None:
    if a is None or b is None or b == 0:
        return None
    return a / b


# --- months --------------------------------------------------------------------

def ym(jyear: int, jmonth: int) -> str:
    return format_ym(int(jyear), int(jmonth))


def norm_ym(text: str | None) -> str | None:
    if text is None or str(text).strip() == "":
        return None
    return format_ym(*parse_ym(text))


def prev_ym(key: str, n: int = 1) -> str:
    return format_ym(*add_months(*parse_ym(key), -n))


def next_ym(key: str, n: int = 1) -> str:
    return format_ym(*add_months(*parse_ym(key), n))


def month_grid(start: str, end: str) -> list[str]:
    out: list[str] = []
    cur = start
    while cur <= end:
        out.append(cur)
        cur = next_ym(cur)
    return out


def grid_for(months: Iterable[str], frm: str | None, to: str | None) -> list[str]:
    """Continuous month grid from ``frm`` (or the earliest data month) to ``to`` (or latest)."""
    ms = sorted(set(m for m in months if m))
    start = frm or (ms[0] if ms else None)
    end = to or (ms[-1] if ms else None)
    if start is None or end is None:
        return []
    if frm is None and ms and start < ms[0]:
        start = ms[0]
    return month_grid(start, end) if start <= end else []


def today_g() -> date:
    """Today in Tehran, by the app clock (``ORECHAIN_NOW`` applies)."""
    return clock.tehran_date()


def current_ym(today: date | None = None) -> str:
    return jdate_str(today or today_g())[:7]


def last_ended_ym(today: date | None = None) -> str:
    return prev_ym(current_ym(today))


# --- reference data ------------------------------------------------------------

def products(session: Session) -> list[dict]:
    rows = session.scalars(select(Product).order_by(Product.sort_order, Product.id)).all()
    return [{"id": p.id, "code": p.code, "name_fa": p.name_fa, "stage": p.stage,
             "sort_order": p.sort_order, "ime_settlement": headline_of(p.ime_settlement)}
            for p in rows]


def product_maps(session: Session) -> tuple[dict[int, str], dict[str, dict]]:
    ps = products(session)
    return {p["id"]: p["code"] for p in ps}, {p["code"]: p for p in ps}


def links(session: Session) -> list[dict]:
    id2code, _ = product_maps(session)
    rows = session.scalars(select(ChainLink).order_by(ChainLink.sort_order, ChainLink.id)).all()
    return [{"id": lk.id, "code": lk.code, "name_fa": lk.name_fa,
             "output": id2code.get(lk.output_product_id),
             "inputs": [{"product": id2code.get(i.product_id), "tons_per_ton": i.tons_per_ton}
                        for i in lk.inputs],
             "gas_m3": lk.gas_m3 or 0.0, "elec_kwh": lk.elec_kwh or 0.0, "note": lk.note}
            for lk in rows]


def companies(session: Session) -> list[dict]:
    rows = session.scalars(select(Company).order_by(Company.id)).all()
    return [{"id": c.id, "ticker": c.ticker, "name_fa": c.name_fa, "profile": c.profile,
             "tracked": bool(c.tracked), "main_link_code": c.main_link_code} for c in rows]


def official_ratios(session: Session) -> list[dict]:
    id2code, _ = product_maps(session)
    rows = session.scalars(select(OfficialRatio).order_by(
        OfficialRatio.product_id, OfficialRatio.from_jyear, OfficialRatio.from_jmonth)).all()
    return [{"id": r.id, "product": id2code.get(r.product_id),
             "ref_product": id2code.get(r.ref_product_id), "min_pct": r.min_pct,
             "max_pct": r.max_pct, "from": ym(r.from_jyear, r.from_jmonth),
             "to": ym(r.to_jyear, r.to_jmonth) if r.to_jyear and r.to_jmonth else None,
             "note": r.note} for r in rows]


def band_in_force(bands: list[dict], product: str, month: str | None) -> dict | None:
    """The official band for ``product`` in force in ``month`` (latest ``from`` wins)."""
    if month is None:
        return None
    hits = [b for b in bands if b["product"] == product and b["from"] <= month
            and (b["to"] is None or month <= b["to"])]
    if not hits:
        return None
    hits.sort(key=lambda b: (b["from"], b["ref_product"] == "billet"))
    return hits[-1]


def tariffs(session: Session) -> dict[str, list[tuple[str, float]]]:
    """carrier → sorted [(ym from, rial per unit)]; gas per m³, elec per kWh."""
    out: dict[str, list[tuple[str, float]]] = {"gas": [], "elec": []}
    for t in session.scalars(select(EnergyTariff)):
        out.setdefault(t.carrier, []).append((ym(t.jyear, t.jmonth), t.rial_per_unit))
    for v in out.values():
        v.sort()
    return out


def tariff_at(table: list[tuple[str, float]], month: str) -> float | None:
    """Latest tariff effective on or before ``month``."""
    val = None
    for start, rate in table:
        if start <= month:
            val = rate
        else:
            break
    return val


# --- FX ------------------------------------------------------------------------

def fx_frame(session: Session, kind: str = "free") -> pd.DataFrame:
    rows = session.execute(select(FxRate.gdate, FxRate.jdate, FxRate.jyear, FxRate.jmonth,
                                  FxRate.close).where(FxRate.kind == kind,
                                                      FxRate.close.is_not(None),
                                                      FxRate.close > 0)
                           .order_by(FxRate.gdate)).all()
    df = pd.DataFrame(rows, columns=["gdate", "jdate", "jyear", "jmonth", "close"])
    if not df.empty:
        df["ym"] = [ym(y, m) for y, m in zip(df["jyear"], df["jmonth"])]
    else:
        df["ym"] = pd.Series(dtype=object)
    return df


def fx_monthly(session: Session, kind: str = "free") -> dict[str, float]:
    """ym → monthly mean close."""
    df = fx_frame(session, kind)
    if df.empty:
        return {}
    return {k: float(v) for k, v in df.groupby("ym")["close"].mean().items()}


class DailyFx:
    """Daily rate lookup carrying the last known close forward over non-trading days."""

    def __init__(self, df: pd.DataFrame):
        self._dates: list[date] = list(df["gdate"]) if not df.empty else []
        self._close: list[float] = [float(c) for c in df["close"]] if not df.empty else []
        self._map = dict(zip(self._dates, self._close))

    def on(self, d: date) -> float | None:
        if d in self._map:
            return self._map[d]
        if not self._dates or d < self._dates[0]:
            return None
        import bisect
        i = bisect.bisect_right(self._dates, d) - 1
        return self._close[i] if i >= 0 else None

    @property
    def last(self) -> tuple[date | None, float | None]:
        if not self._dates:
            return None, None
        return self._dates[-1], self._close[-1]


def daily_fx(session: Session, kind: str = "free") -> DailyFx:
    return DailyFx(fx_frame(session, kind))


def week_ago(d: date) -> date:
    return d - timedelta(days=7)
