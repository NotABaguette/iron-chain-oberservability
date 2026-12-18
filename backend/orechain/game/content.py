"""The two game endpoints: a day's content and the targets' outcomes.

Computed on request from the data and cached in process, keyed by (database, day, the
latest collector run, the metrics cache generation): a finished collector run (in any
process) or an admin write gives new content; otherwise the same day gives the same
content. A new collector run seen here also drops the cached metrics, so the content is
built from the new data rather than from metrics up to 5 minutes old.

Nothing about the player is read, stored or logged: the requests take no player parameters.
"""
from __future__ import annotations

import threading
from collections import OrderedDict
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from orechain.core import clock, fa
from orechain.core.jalali import format_jdate, to_gregorian
from orechain.game import brief, market, notify, predict, quiz, rules
from orechain.metrics.common import CACHE, invalidate_cache
from orechain.models import CollectorRun

CACHE_SIZE = 64

_lock = threading.Lock()
_content: OrderedDict[tuple, dict] = OrderedDict()
_markers: dict[str, tuple] = {}


def data_marker(session: Session) -> tuple:
    """Changes whenever a collector run starts or finishes."""
    row = session.execute(select(func.max(CollectorRun.id),
                                 func.max(CollectorRun.finished_at))).one()
    return row[0], None if row[1] is None else str(row[1])


def refresh(session: Session) -> tuple:
    """The data marker; a change since the last game request drops the cached metrics."""
    url = str(session.get_bind().url)
    marker = data_marker(session)
    with _lock:
        prev = _markers.get(url)
        _markers[url] = marker
    if prev is not None and prev != marker:
        invalidate_cache()
    return marker


def clear() -> None:
    with _lock:
        _content.clear()
        _markers.clear()


def parse_since(text: str | None) -> datetime | None:
    if not text:
        return None
    try:
        return clock.parse_iso(text)
    except ValueError:
        raise HTTPException(422, f"زمان since نامعتبر است: «{text}» (مثلاً "
                                 f"2026-12-18T19:00:00Z).") from None


def content_day(day: str | None, now: datetime) -> str:
    """The requested day (validated by the route): today by default; not in the future and
    at most 30 days back."""
    today = clock.tehran_date(now)
    if day is None:
        return format_jdate(today)
    g = to_gregorian(day)
    if g > today:
        raise HTTPException(422, f"روز {day} هنوز نرسیده است؛ امروز {format_jdate(today)} است.")
    if (today - g).days > rules.MAX_DAYS_BACK:
        raise HTTPException(422, f"محتوای بازی فقط تا {fa.digits(rules.MAX_DAYS_BACK)} روز "
                                 f"گذشته در دسترس است.")
    return day


def data_as_of(mk: dict) -> dict:
    ime = max((rows[-1][0] for rows in mk["daily"].values() if rows), default=None)
    fx = mk["fx"].get("free") or []
    codal = max((m for c in mk["companies"] for s in c["series"].values() for m in s),
                default=None)
    return {"ime": format_jdate(ime) if ime else None, "fx": fx[-1][1] if fx else None,
            "codal": codal}


def build(session: Session, day: str, now: datetime) -> dict:
    g = to_gregorian(day)
    mk = market.snapshot(session, g)
    week = clock.week_of(day)
    sat = to_gregorian(week)
    mk_week = mk if sat == g else market.snapshot(session, sat)
    return {
        "day": day, "week": week, "weekday": (g.weekday() - 5) % 7,  # 0 = Saturday
        "generated_at": clock.iso(now), "data_as_of": data_as_of(mk),
        "brief": {"cards": brief.cards(mk, day)},
        "pool": quiz.pool(mk, day),
        "placement": quiz.placement(mk_week, week),
        "boss": quiz.boss(mk_week, week),
        "targets": predict.targets(mk, day),
        "notifications": notify.notifications(session, mk, now),
        "stale_sources": brief.stale_sources(mk),
    }


def content(session: Session, day: str | None = None, since: datetime | None = None,
            now: datetime | None = None) -> dict:
    now = now or clock.now()
    day = content_day(day, now)
    marker = refresh(session)
    key = (str(session.get_bind().url), day, marker, CACHE.generation)
    with _lock:
        body = _content.get(key)
        if body is not None:
            _content.move_to_end(key)
    if body is None:
        gen = CACHE.generation
        body = build(session, day, now)
        with _lock:
            if gen == CACHE.generation:
                _content[key] = body
                while len(_content) > CACHE_SIZE:
                    _content.popitem(last=False)
    # nothing below changes ``body`` itself (it is shared with the cache)
    return dict(body, notifications=notify.newer(body["notifications"], since))


def outcomes(session: Session, start: str | None = None, now: datetime | None = None) -> dict:
    now = now or clock.now()
    today = clock.tehran_date(now)
    g: date = to_gregorian(start) if start else \
        today - timedelta(weeks=rules.OUTCOMES_DEFAULT_WEEKS)
    if g > today:
        raise HTTPException(422, f"تاریخ from ({start}) بعد از امروز است.")
    if (today - g).days > rules.OUTCOMES_MAX_DAYS:
        raise HTTPException(422, "نتیجه‌ها حداکثر تا یک سال گذشته در دسترس است.")
    refresh(session)
    return predict.outcomes(market.snapshot(session, today), g, now)
