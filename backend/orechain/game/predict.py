"""Prediction targets (what a call is about) and outcomes (what happened), from the data.

The app makes, keeps and resolves the calls; the server only says what can be predicted and
what the values turned out to be.

- Week targets (``billet_ime``, ``rebar_ime``, ``hrc_ime``, ``concentrate_ime``): the
  volume-weighted average price of the product's IME benchmark trades over a game week
  (Saturday–Friday, Tehran). ``period`` = next week's Saturday, ``base_period`` = this
  week's; ``closes_at`` = this Friday 23:59:59 Tehran. Flat band ±1%.
- ``usd_free`` (day): the TGJU close of the free dollar. ``period`` = tomorrow,
  ``base_period`` = the day itself; ``closes_at`` = its 23:59:59 Tehran. Flat band ±0.3%.
- A week target is offered only when the product had benchmark trades in at least 6 of the
  8 complete weeks before this one (``rules.WEEKLY_TARGET_*``); a thin series would mostly
  void calls. Outcomes still list every target, so earlier calls can be resolved.
- ``base_value``: the base period's value so far (this week's average to the day; the day's
  close, or the last close within 4 days before it); provisional while the period runs, and
  ``None`` until the week's first benchmark trade (IME holds a product's main session on one
  or two days a week). ``spark`` ends with the base period, so its point before the last is
  the previous period's value.
- Outcomes: per period with data, the value, ``n`` (trades in the week, 1 for a day) and
  ``final`` (the period has ended, Tehran time). A period without data is absent.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from orechain.core import clock
from orechain.core.jalali import format_jdate, to_gregorian
from orechain.game import market, rules

SPARK_WEEKS = 12
SPARK_DAYS = 30


def periods(target: str, day: str) -> tuple[str, str, datetime]:
    """(period, base_period, closes_at) of ``target`` for calls made on ``day``."""
    if rules.TARGETS[target]["horizon"] == "day":
        return clock.add_days(day, 1), day, clock.day_end(day)
    base = clock.week_of(day)
    return clock.add_days(base, 7), base, clock.day_end(clock.add_days(base, 6))


def unit_of(target: str) -> str:
    return "rial" if rules.TARGETS[target]["horizon"] == "day" else "rial_per_ton"


def base_now(mk: dict, target: str, day: str) -> float | None:
    """The base value as known on ``day`` (this week's average so far, or the day's close)."""
    t = rules.TARGETS[target]
    if t["horizon"] == "day":
        hit = market.fx_close_on_or_before(mk, to_gregorian(day), t["fx"])
        return hit[2] if hit else None
    sat = to_gregorian(clock.week_of(day))
    hit = market.window_avg(mk, t["product"], sat, to_gregorian(day))
    return hit[0] if hit else None


def spark(mk: dict, target: str, day: str) -> dict:
    t = rules.TARGETS[target]
    if t["horizon"] == "day":
        rows = [r for r in mk["fx"].get(t["fx"], []) if r[0] <= to_gregorian(day)][-SPARK_DAYS:]
        return {"x": [r[1] for r in rows], "data": [round(r[2]) for r in rows], "unit": "rial"}
    sat = to_gregorian(clock.week_of(day))
    x, data = [], []
    for i in range(SPARK_WEEKS - 1, -1, -1):
        s = sat - timedelta(days=7 * i)
        v = market.week_avg(mk, t["product"], s)
        x.append(format_jdate(s))
        data.append(round(v) if v is not None else None)
    return {"x": x, "data": data, "unit": "rial_per_ton"}


def weeks_with_trades(mk: dict, product: str, day: str) -> int:
    """Complete weeks with benchmark trades among the ``WEEKLY_TARGET_LOOKBACK`` before
    ``day``'s week."""
    sat = to_gregorian(clock.week_of(day))
    starts = [sat - timedelta(days=7 * k) for k in range(1, rules.WEEKLY_TARGET_LOOKBACK + 1)]
    return sum(1 for s in starts if market.window_avg(mk, product, s, s + timedelta(days=6)))


def offered(mk: dict, target: str, day: str) -> bool:
    t = rules.TARGETS[target]
    return t["horizon"] != "week" or \
        weeks_with_trades(mk, t["product"], day) >= rules.WEEKLY_TARGET_MIN_WEEKS


def _round(v: float | None) -> float | None:
    return None if v is None else round(v)


def targets(mk: dict, day: str) -> list[dict]:
    out = []
    for code, t in rules.TARGETS.items():
        if not offered(mk, code, day):
            continue
        period, base_period, closes = periods(code, day)
        out.append({"target": code, "name_fa": t["name_fa"], "horizon": t["horizon"],
                    "unit": unit_of(code), "unlock_level": t["unlock_level"],
                    "flat_band_pct": rules.FLAT_BAND_PCT[t["horizon"]], "period": period,
                    "base_period": base_period, "closes_at": clock.iso(closes),
                    "base_value": _round(base_now(mk, code, day)),
                    "spark": spark(mk, code, day)})
    return out


# --- outcomes ------------------------------------------------------------------------

def _final(last_day: date, now: datetime) -> bool:
    """A period ending on ``last_day`` is final once that Tehran day is over."""
    return clock.tehran_date(now) > last_day


def week_values(mk: dict, product: str, start: date, now: datetime) -> list[dict]:
    """One row per game week from ``start``'s week to the current one, where there were
    trades."""
    sat = to_gregorian(clock.week_of(format_jdate(start)))
    today = mk["today"]
    out = []
    while sat <= today:
        end = sat + timedelta(days=6)
        hit = market.window_avg(mk, product, sat, end)
        if hit:
            out.append({"period": format_jdate(sat), "value": round(hit[0]),
                        "n": market.window_trades(mk, product, sat, end),
                        "final": _final(end, now)})
        sat += timedelta(days=7)
    return out


def day_values(mk: dict, kind: str, start: date, now: datetime) -> list[dict]:
    return [{"period": jd, "value": round(c), "n": 1, "final": _final(g, now)}
            for g, jd, c in mk["fx"].get(kind, []) if start <= g <= mk["today"]]


def outcomes(mk: dict, start: date, now: datetime) -> dict:
    out = []
    for code, t in rules.TARGETS.items():
        values = day_values(mk, t["fx"], start, now) if t["horizon"] == "day" else \
            week_values(mk, t["product"], start, now)
        out.append({"target": code, "horizon": t["horizon"], "unit": unit_of(code),
                    "values": values})
    return {"from": format_jdate(start), "targets": out}
