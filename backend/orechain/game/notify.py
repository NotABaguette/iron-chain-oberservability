"""Data-driven notifications for the phone's local notifications (nothing about a player).

- ``top_opportunity``: an opportunity item whose score first reached 80 within the last 3
  days (Tehran) and has stayed there; id ``opp-<item id>`` (item ids carry the month, so a
  later month's item is new). ``at``: the start of the day it first reached the score, or
  the latest collector run that finished that day, whichever is later (never after now).
- ``data_warning``: a source behind the game (IME, dollar, Codal) that is stale or empty; id
  ``warn-<source>-<last date>`` (one per source and last date). ``at``: the start of the
  first day it counted as stale (``metrics.freshness`` thresholds), or of the content day
  when the source has never had data.

``since`` keeps those with ``at`` after it.
"""
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from orechain.core import clock
from orechain.core.jalali import to_gregorian
from orechain.game import rules
from orechain.metrics import opportunities as m_opp
from orechain.metrics.freshness import THRESHOLD_DAYS
from orechain.models import CollectorRun

GAME_SOURCES = ("ime", "fx", "codal")


def _top(session: Session, d: date) -> dict[str, dict]:
    return {it["id"]: it for it in m_opp.compute(session, d)["items"]
            if it["score"] >= rules.TOP_OPPORTUNITY_SCORE}


def _naive(dt: datetime) -> datetime:
    return dt.astimezone(UTC).replace(tzinfo=None)


def _run_time(session: Session, d: date, now: datetime) -> datetime:
    start, end = clock.day_start(d), min(clock.day_end(d), now)
    last = session.scalar(select(func.max(CollectorRun.finished_at)).where(
        CollectorRun.status == "ok", CollectorRun.finished_at >= _naive(start),
        CollectorRun.finished_at <= _naive(end)))
    if last is None:
        return start
    last = last if last.tzinfo else last.replace(tzinfo=UTC)
    return max(start, min(last, now))


def opportunities(session: Session, today: date, now: datetime) -> list[dict]:
    days = [today - timedelta(days=n) for n in range(rules.TOP_OPPORTUNITY_DAYS, -1, -1)]
    tops = [_top(session, d) for d in days]  # oldest (the day before the window) first
    out = []
    for oid, it in tops[-1].items():
        first = None
        for i in range(len(days) - 1, 0, -1):  # back from today while it stays on top
            if oid not in tops[i]:
                break
            first = i if oid not in tops[i - 1] else None
            if first is not None:
                break
        if first is None:
            continue  # on top since before the window
        out.append({"id": f"opp-{oid}", "kind": "top_opportunity", "title_fa": it["title_fa"],
                    "body_fa": it["summary_fa"],
                    "at": clock.iso(_run_time(session, days[first], now)),
                    "opportunity_id": oid, "source": None})
    return out


def warnings(status: dict, today: date) -> list[dict]:
    out = []
    for s in GAME_SOURCES:
        st = status.get(s) or {}
        if st.get("status") == "ok" or not st:
            continue
        last = st.get("last_date")
        since = to_gregorian(last) + timedelta(days=THRESHOLD_DAYS[s] + 1) if last else today
        name = st.get("name_fa", s)
        title = f"داده {name} به‌روز نیست" if last else f"از {name} داده‌ای نرسیده است"
        out.append({"id": f"warn-{s}-{last or 'none'}", "kind": "data_warning",
                    "title_fa": title, "body_fa": m_opp.warning_text(s, st),
                    "at": clock.iso(clock.day_start(min(since, today))),
                    "opportunity_id": None, "source": s})
    return out


def notifications(session: Session, mk: dict, now: datetime) -> list[dict]:
    today = mk["today"]
    out = opportunities(session, today, now) + warnings(mk["status"], today)
    return sorted(out, key=lambda n: (n["at"], n["id"]), reverse=True)


def newer(items: list[dict], since: datetime | None) -> list[dict]:
    if since is None:
        return items
    return [n for n in items if clock.parse_iso(n["at"]) > since]
