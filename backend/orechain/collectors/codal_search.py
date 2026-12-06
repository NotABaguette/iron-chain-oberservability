"""Codal monthly-activity search (letter code ن-۳۰) → ``codal_letter``.

``python -m orechain collect codal [--ticker T] [--max-pages N] [--since 1404/01]``

For each tracked company (or one ticker): page the search API until a page comes
back without letters, upsert one ``codal_letter`` per tracing number (period end,
period length and amendment flag parsed from the title, Persian digits made
Latin), then mark supersession: within (company, period_end, period_months) the
letter with the latest ``publish_dt`` is canonical and the others point to it
through ``superseded_by``. Finally the report pages of letters without a raw
document are fetched (``codal_report``), at most the per-run cap. Every step
commits as it goes, so an interrupted run can simply be started again.

Politeness: a run that starts inside a Codal cool-down exits before any request
(there is no override). Search calls are at least 5 s apart; a ticker that has
been fully listed once is searched on page 1 only, unless ``--max-pages`` says
otherwise. Order: فخوز first, then the other tracked tickers.
"""
from __future__ import annotations

import argparse
import logging
import re
import sys
from collections import defaultdict
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from orechain.collectors.codal_report import (PRIORITY_TICKER, CodalBlocked, CodalClient,
                                              _run_finish, _run_start, cooldown_until,
                                              fetch_queue, is_fully_listed, mark_fully_listed,
                                              record_block, status)
from orechain.core.db import session_scope
from orechain.core.jalali import parse_ym
from orechain.core.textnorm import normalize_fa, to_latin_digits
from orechain.models import CodalLetter, Company

log = logging.getLogger(__name__)

_TITLE_RE = re.compile(r"دوره\s*(\d+)\s*ماهه\s*منتهی\s*به\s*(\d{4})\s*/\s*(\d{1,2})\s*/\s*(\d{1,2})")


def parse_title(title: str) -> tuple[str | None, int | None, bool]:
    """«گزارش فعالیت ماهانه دوره ۱ ماهه منتهی به ۱۴۰۵/۰۸/۳۰(اصلاحیه)»
    → ``("1405/08/30", 1, True)``."""
    t = normalize_fa(title)
    is_amendment = "اصلاحیه" in t
    m = _TITLE_RE.search(t)
    if not m:
        return None, None, is_amendment
    months, y, mo, d = (int(g) for g in m.groups())
    return f"{y:04d}/{mo:02d}/{d:02d}", months, is_amendment


def _dt(text: str | None) -> str | None:
    if not text:
        return None
    return normalize_fa(to_latin_digits(text))[:19] or None


def upsert_letter(session: Session, company: Company, item: dict) -> tuple[CodalLetter, bool]:
    """Insert or refresh one letter from a search result. Returns (letter, created)."""
    tracing = int(to_latin_digits(str(item["TracingNo"])))
    period_end, months, amend = parse_title(item.get("Title") or "")
    letter = session.get(CodalLetter, tracing)
    created = letter is None
    if created:
        letter = CodalLetter(tracing_no=tracing, company_id=company.id, parse_status="pending")
        session.add(letter)
    letter.company_id = company.id
    letter.title = normalize_fa(item.get("Title") or "")
    letter.period_end = period_end
    if period_end:
        letter.jyear, letter.jmonth = int(period_end[:4]), int(period_end[5:7])
    letter.period_months = months
    letter.is_amendment = amend
    letter.publish_dt = _dt(item.get("PublishDateTime")) or _dt(item.get("SentDateTime"))
    letter.url = item.get("Url") or None
    letter.excel_url = item.get("ExcelUrl") or None
    if created and not letter.url:
        letter.parse_status = "deferred"
        letter.parse_note = "no report URL in search result"
    return letter, created


def mark_supersession(session: Session, company_id: int) -> int:
    """Latest publish within (period_end, period_months) is canonical; others point to it.

    Returns the number of letters whose ``superseded_by`` changed.
    """
    letters = session.scalars(select(CodalLetter).where(
        CodalLetter.company_id == company_id, CodalLetter.period_end.is_not(None))).all()
    groups: dict[tuple, list[CodalLetter]] = defaultdict(list)
    for lt in letters:
        groups[(lt.period_end, lt.period_months)].append(lt)
    changed = 0
    for group in groups.values():
        group.sort(key=lambda lt: (lt.publish_dt or "", lt.tracing_no))
        canonical = group[-1]
        for lt in group:
            want = None if lt is canonical else canonical.tracing_no
            if lt.superseded_by != want:
                lt.superseded_by = want
                changed += 1
    session.flush()
    return changed


def collect_company(session: Session, client: CodalClient, company: Company,
                    max_pages: int | None = None, since: tuple[int, int] | None = None) -> dict:
    """Page the search for one company. Commits per page. Returns counts.

    ``max_pages=None``: all pages if the ticker was never fully listed, else page 1.
    Raises ``CodalBlocked`` after recording the run and the cool-down.
    """
    run = _run_start(session, "codal_search", company.ticker)
    full_listing = max_pages is None and not is_fully_listed(company.ticker)
    limit = max_pages if max_pages is not None else (None if full_listing else 1)
    stats = {"pages": 0, "letters": 0, "new": 0, "other_symbol": 0, "names": set(),
             "complete": False}
    try:
        page = 1
        while limit is None or page <= limit:
            data = client.search_page(company.ticker, page)
            items = data.get("Letters") or []
            stats["pages"] += 1
            if not items:
                stats["complete"] = True
                break
            older_only = True
            for item in items:
                if normalize_fa(item.get("Symbol")) != normalize_fa(company.ticker):
                    stats["other_symbol"] += 1
                    continue
                stats["names"].add(normalize_fa(item.get("CompanyName")))
                pe, _, _ = parse_title(item.get("Title") or "")
                if since and pe and (int(pe[:4]), int(pe[5:7])) < since:
                    continue
                older_only = False
                _, created = upsert_letter(session, company, item)
                stats["letters"] += 1
                stats["new"] += int(created)
            session.commit()
            if since and older_only:
                break
            page += 1
        mark_supersession(session, company.id)
        session.commit()
    except CodalBlocked as exc:
        record_block(session, run, stats["letters"], exc)
        raise
    except Exception as exc:
        session.rollback()
        _run_finish(session, run, "failed", stats["letters"], f"{type(exc).__name__}: {exc}")
        raise
    if stats["complete"] and since is None:
        mark_fully_listed(company.ticker)
    _run_finish(session, run, "ok" if stats["letters"] else "empty", stats["letters"])
    return stats


def client_factory() -> CodalClient:
    """Builds the HTTP client (tests replace this)."""
    return CodalClient()


def collect(ticker: str | None = None, max_pages: int | None = None,
            since: tuple[int, int] | None = None) -> dict:
    """Search + fetch run. Returns ``{"result": ..., ...}`` for the CLI / scheduler.

    result: ``cooldown`` (nothing sent; ``until`` given), ``blocked`` (Codal refused;
    cool-down started), ``ok``, or ``no_company``.
    """
    until = cooldown_until()
    if until is not None:
        log.info("Codal in cool-down until %s; no request sent", until.isoformat())
        return {"result": "cooldown", "until": until.isoformat()}
    out: dict = {"result": "ok", "search": {}, "fetch": None}
    with session_scope() as s:
        q = select(Company)
        q = q.where(Company.ticker == ticker) if ticker else q.where(Company.tracked.is_(True))
        companies = sorted(s.scalars(q).all(),
                           key=lambda c: (c.ticker != PRIORITY_TICKER, c.id))
        if not companies:
            return {"result": "no_company"}
        with client_factory() as client:
            try:
                for company in companies:
                    out["search"][company.ticker] = collect_company(s, client, company,
                                                                    max_pages, since)
                res = fetch_queue(s, client, ticker)
                out["fetch"] = res.__dict__
            except CodalBlocked as exc:
                out.update(result="blocked", error=str(exc),
                           until=(cooldown_until() or datetime.now(UTC)).isoformat())
        out["status"] = status(s)
    return out


def run(args: argparse.Namespace) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    since = parse_ym(args.since) if getattr(args, "since", None) else None
    out = collect(getattr(args, "ticker", None), getattr(args, "max_pages", None), since)
    if out["result"] == "cooldown":
        print(f"Codal in cool-down until {out['until']}; no request sent")
        return 4
    if out["result"] == "no_company":
        print("no company found", file=sys.stderr)
        return 1
    for t, st in out["search"].items():
        names = ", ".join(sorted(st["names"])) or "-"
        print(f"{t}: pages={st['pages']} letters={st['letters']} new={st['new']} "
              f"other_symbol={st['other_symbol']} codal_name={names}")
    if out["fetch"]:
        f = out["fetch"]
        print(f"reports: fetched={f['fetched']} not_fetched={f['error_pages']} "
              f"remaining={f['remaining']} stopped={f['stopped']}")
    if out["result"] == "blocked":
        print(f"STOPPED - Codal refused the client: {out['error']}; cool-down until "
              f"{out['until']}", file=sys.stderr)
        return 3
    return 0
