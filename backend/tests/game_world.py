"""A synthetic market with three years of history, for the opportunity and game tests.

``build(session)`` adds, on top of the seeded reference data (no tests in this module):

- IME benchmark trades, one a month from 1402/09 to 1405/08 for the main products: billet
  ``B_i = 300M × 1.03^i`` and every other product a steady fraction of it (small wiggles).
  In 1405/08 (the last complete month on ``TODAY``) rebar jumps to 1.30 × billet (top of its
  history, above the 120% cap) and concentrate drops to 0.13 × billet (bottom of its
  history), so billet_to_rebar's margin jumps and ore_to_concentrate's falls.
- Daily IME trades for billet, rebar, hrc, concentrate from 2026-11-22 (1405/09/01) to
  2026-12-06 (1405/09/15), no Fridays, each week about 1.5% dearer.
- Before that, one trade every Monday from 2026-09-28 to 2026-11-16 for billet, rebar and
  concentrate (at that month's price, so monthly averages do not move): their weekly series
  are dense, while hrc has trades in only 3 of the 8 weeks before ``TODAY``'s week (thin).
- Free dollar and NIMA: one close a month (the 15th) before 1405/08, then free every day
  from 2026-10-28 to 2026-12-06 and NIMA every third day.
- Khuzestan Steel's Codal rows for the same 36 months: billet domestic at about 95% of the
  IME billet and 100k t a month (150k t in 1405/08), billet export, slab at 97% of IME,
  sponge iron and pellet produced but not sold.

``TODAY`` is Monday 2026-12-07 (1405/09/16); its game week starts Saturday 2026-12-05
(1405/09/14).
"""
from __future__ import annotations

import math
from datetime import date, datetime, time, timedelta

import pytest
from fastapi.testclient import TestClient
from test_api_auth import login, make_users
from test_metrics_fixtures import add_cm, add_fx, add_trade

from orechain.api import auth
from orechain.api.app import create_app
from orechain.core import clock
from orechain.core.jalali import format_jdate, to_gregorian
from orechain.metrics import invalidate_cache
from orechain.metrics.common import month_grid

TODAY = date(2026, 12, 7)            # Monday, 1405/09/16
NOW = "2026-12-07T09:00:00Z"          # 12:30 Tehran
WEEK = "1405/09/14"                   # Saturday 2026-12-05
NEXT_WEEK = "1405/09/21"
MONTHS = month_grid("1402/09", "1405/08")
LAST = "1405/08"

RATIOS = {  # product: (level, wiggle, phase)
    "rebar": (1.15, 0.02, 1.0), "hrc": (1.45, 0.03, 0.7), "slab": (1.05, 0.02, 1.3),
    "beam": (1.18, 0.02, 0.8), "pellet": (0.22, 0.008, 0.9), "dri": (0.60, 0.02, 0.5),
    "concentrate": (0.16, 0.006, 1.1), "ore": (0.06, 0.002, 1.0),
}
LAST_RATIO = {"rebar": 1.30, "concentrate": 0.13}
DAILY = {"billet": 880_000_000, "rebar": 1_140_000_000, "hrc": 1_300_000_000,
         "concentrate": 120_000_000}
DAILY_FROM, DAILY_TO = date(2026, 11, 22), date(2026, 12, 6)
WEEKLY = ("billet", "rebar", "concentrate")
WEEKLY_FROM, WEEKLY_TO = date(2026, 9, 28), date(2026, 11, 16)  # Mondays


def billet(i: int) -> float:
    return 300_000_000 * 1.03 ** i


def ratio(p: str, i: int) -> float:
    if MONTHS[i] == LAST and p in LAST_RATIO:
        return LAST_RATIO[p]
    level, wig, ph = RATIOS[p]
    return level + wig * math.sin(i * ph)


def day_price(p: str, d: date) -> float:
    """Daily price: +1.5% a week from ``DAILY_FROM``, a small daily wiggle."""
    weeks = (d - DAILY_FROM).days / 7
    return DAILY[p] * (1 + 0.015 * weeks) * (1 + 0.002 * math.sin(d.toordinal()))


def free_usd(d: date) -> float:
    return 2_900_000 + 400 * (d - date(2026, 10, 28)).days + 3000 * math.sin(d.toordinal())


def add_daily(s, p: str, d: date, price: float | None = None, qty: float = 2000) -> None:
    add_trade(s, p, format_jdate(d), price if price is not None else day_price(p, d), qty)


def build(s) -> None:
    for i, m in enumerate(MONTHS):
        day = f"{m}/10"
        b = billet(i)
        add_trade(s, "billet", day, b, 50_000)
        for p in RATIOS:
            add_trade(s, p, day, b * ratio(p, i), 20_000)
        cod = 0.95 + 0.01 * math.sin(i * 1.7)
        qty = 150_000 if m == LAST else 100_000 + 3000 * math.sin(i)
        add_cm(s, "فخوز", "billet", "بلوم ، بیلت", "domestic", m, prod=qty * 1.2, qty=qty,
               amount=qty * b * cod / 1e6)
        add_cm(s, "فخوز", "billet", "بلوم ، بیلت", "export", m, qty=20_000,
               amount=20_000 * b * 0.9 / 1e6)
        sl = b * ratio("slab", i)
        add_cm(s, "فخوز", "slab", "اسلب", "domestic", m, prod=110_000, qty=100_000,
               amount=100_000 * sl * 0.97 / 1e6)
        add_cm(s, "فخوز", "dri", "آهن اسفنجی", "domestic", m, prod=250_000, qty=0, amount=0)
        add_cm(s, "فخوز", "pellet", "گندله", "domestic", m, prod=260_000, qty=0, amount=0)
        if m != LAST:
            usd = 2_850_000 / 1.02 ** (len(MONTHS) - 1 - i) * (1 + 0.01 * math.sin(i))
            add_fx(s, f"{m}/15", usd)
            add_fx(s, f"{m}/15", usd / (1.45 + 0.05 * math.sin(i * 0.6)), "nima")
    d = WEEKLY_FROM
    while d <= WEEKLY_TO:
        i = MONTHS.index(format_jdate(d)[:7])
        for p in WEEKLY:
            add_daily(s, p, d, billet(i) * (1 if p == "billet" else ratio(p, i)), 5_000)
        d += timedelta(days=7)
    d = DAILY_FROM
    while d <= DAILY_TO:
        if d.weekday() != 4:  # no IME trades on Fridays
            for p in DAILY:
                add_daily(s, p, d)
        d += timedelta(days=1)
    d = date(2026, 10, 28)
    while d <= DAILY_TO:
        add_fx(s, format_jdate(d), free_usd(d))
        if d.toordinal() % 3 == 0:
            add_fx(s, format_jdate(d), free_usd(d) / 1.5, "nima")
        d += timedelta(days=1)
    s.flush()
    s.commit()


# --- fixtures (import them into a test module) -----------------------------------------

@pytest.fixture
def frozen(monkeypatch):
    """The app clock frozen at ``NOW``; ``frozen(iso)`` moves it."""
    monkeypatch.delenv(clock.ENV_VAR, raising=False)
    clock.set_now(NOW)
    invalidate_cache()
    yield _move
    clock.set_now(None)
    invalidate_cache()


def _move(when: str) -> None:
    clock.set_now(when)
    invalidate_cache()


@pytest.fixture
def game_db(seeded_session, frozen):
    """Seeded DB + this market + users ed (editor), vi (viewer), off (inactive)."""
    auth.THROTTLE.clear()
    build(seeded_session)
    make_users(seeded_session)
    invalidate_cache()
    yield seeded_session
    auth.THROTTLE.clear()


def client() -> TestClient:
    return TestClient(create_app(dev_no_auth=False, host="127.0.0.1"))


# --- helpers -------------------------------------------------------------------------

def at_tehran(day: str, hh: int, mm: int = 0) -> str:
    """ISO UTC time of ``hh:mm`` Tehran on Jalali ``day``."""
    dt = datetime.combine(to_gregorian(day), time(hh, mm), tzinfo=clock.TEHRAN)
    return clock.iso(dt)


def player(name: str = "vi") -> TestClient:
    c = client()
    r = login(c, name)
    assert r.status_code == 200, r.text
    return c
