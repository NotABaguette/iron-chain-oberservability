"""Free official sources: World Bank Pink Sheet (monthly XLSX), FRED (CSV), ECB (CSV).

    python -m orechain collect global [--source worldbank|fred|ecb] [--full]

Honest, plain downloads: User-Agent ``orechain-monitor/0.1``, at least 1 s between requests,
no retries and no workarounds. Any answer other than HTTP 200 stops that source: 401, 403,
429 and 451 are a refusal (``collector_run`` status ``failed``, error ``refused: HTTP 403
from <host>``), anything else a failure; the other sources still run.

Each downloaded file goes through the same pipeline as an upload (presets
``world_bank_pink_sheet``, ``fred_csv``, ``ecb_csv``; import kind ``collector``, user
``collector``): it is kept in the raw store (source ``global``) with its SHA-256 and every
value keeps its file and row. A file identical to an earlier one is not imported again (run
status ``empty``); changed values become pending revisions, as for uploads.

Windows: FRED and ECB fetch from the first day of the month two months back (the same window
all month), or the whole history when the instrument has no value yet or with ``--full``.
The World Bank file is always the whole history; only the catalog's columns are read.

URLs (instruments come from the catalog: provider ``fred`` / ``ecb`` / ``world_bank``):
- World Bank: ``ORECHAIN_GLOBAL_WB_URL`` (default ``WB_URL``, the link in
  docs/global-sources-research.md; the World Bank changes it when it republishes).
- FRED: ``https://fred.stlouisfed.org/graph/fredgraph.csv?id=<SERIES>&cosd=<YYYY-MM-DD>``
- ECB: ``https://data-api.ecb.europa.eu/service/data/EXR/<KEY>?format=csvdata&startPeriod=<YYYY-MM-DD>``

Collector names in ``collector_run``: ``global_worldbank``, ``global_fred``, ``global_ecb``.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from urllib.parse import urlsplit

import httpx
from sqlalchemy import func, select

from orechain.core import clock
from orechain.core.config import ROOT_DIR, parse_env_file
from orechain.core.db import session_scope
from orechain.core.rawstore import save_raw
from orechain.globaldata import RAW_SOURCE, GlobalImportError
from orechain.globaldata.importer import import_file
from orechain.models import CollectorRun, MktInstrument, MktObs

SOURCES = ("worldbank", "fred", "ecb")
USER_AGENT = "orechain-monitor/0.1"
MIN_INTERVAL_S = 1.0
REFUSAL_CODES = (401, 403, 429, 451)
COLLECTOR_USER = "collector"
WB_URL = ("https://thedocs.worldbank.org/en/doc/74e8be41ceb20fa0da750cda2f6b9e4e-0050012026/"
          "related/CMO-Historical-Data-Monthly.xlsx")
FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
ECB_URL = "https://data-api.ecb.europa.eu/service/data/"
PROVIDER = {"worldbank": "world_bank", "fred": "fred", "ecb": "ecb"}
PRESET = {"worldbank": "world_bank_pink_sheet", "fred": "fred_csv", "ecb": "ecb_csv"}


class Refused(RuntimeError):
    """401/403/429/451: the source said no. Stop; never work around it."""


class Failed(RuntimeError):
    """Any other non-200 answer or a network error. Stop this source; no retries."""


class Http:
    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        self.client = httpx.Client(headers={"User-Agent": USER_AGENT},
                                   timeout=httpx.Timeout(60.0), follow_redirects=True,
                                   transport=transport)
        self._last = 0.0

    def get(self, url: str, params: dict | None = None) -> httpx.Response:
        wait = MIN_INTERVAL_S - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()
        host = urlsplit(url).netloc
        try:
            resp = self.client.get(url, params=params)
        except httpx.HTTPError as exc:
            raise Failed(f"{type(exc).__name__} from {host}: {exc}") from None
        if resp.status_code in REFUSAL_CODES:
            raise Refused(f"HTTP {resp.status_code} from {host}")
        if resp.status_code != 200:
            raise Failed(f"HTTP {resp.status_code} from {host}")
        return resp

    def close(self) -> None:
        self.client.close()


@dataclass
class Report:
    source: str
    status: str = "ok"  # ok | empty | refused | failed
    lines: list[str] = field(default_factory=list)
    new: int = 0
    revised: int = 0
    error: str | None = None


def wb_url() -> str:
    env = parse_env_file(ROOT_DIR / ".env")
    env.update(os.environ)
    return (env.get("ORECHAIN_GLOBAL_WB_URL") or "").strip() or WB_URL


def window_start(today: date) -> date:
    """First day of the month two months before ``today``'s month."""
    y, m = today.year, today.month - 2
    if m < 1:
        y, m = y - 1, m + 12
    return date(y, m, 1)


def _instruments(provider: str) -> list[tuple[str, bool]]:
    """(symbol, has_values) of the catalog's instruments of a provider."""
    with session_scope() as s:
        rows = s.execute(select(MktInstrument.id, MktInstrument.symbol)
                         .where(MktInstrument.provider == provider,
                                MktInstrument.status == "active")
                         .order_by(MktInstrument.sort_order, MktInstrument.id)).all()
        out = []
        for iid, sym in rows:
            n = s.scalar(select(func.count()).select_from(MktObs)
                         .where(MktObs.instrument_id == iid))
            if sym not in [o[0] for o in out]:
                out.append((sym, bool(n)))
        return out


def _downloads(source: str, full: bool, today: date) -> list[tuple[str, str, dict | None, str]]:
    """[(label, url, params, file_name)] for one source."""
    if source == "worldbank":
        return [("Pink Sheet", wb_url(), None, "CMO-Historical-Data-Monthly.xlsx")]
    start = window_start(today).isoformat()
    out = []
    for sym, has in _instruments(PROVIDER[source]):
        whole = full or not has
        if source == "fred":
            params = {"id": sym} | ({} if whole else {"cosd": start})
            out.append((sym, FRED_URL, params, f"fred_{sym}_{'full' if whole else start}.csv"))
        else:
            flow, _, key = sym.partition(".")
            params = {"format": "csvdata"} | ({} if whole else {"startPeriod": start})
            out.append((sym, f"{ECB_URL}{flow}/{key}", params,
                        f"ecb_{sym}_{'full' if whole else start}.csv"))
    return out


def _import(source: str, label: str, url: str, file_name: str, content: bytes,
            rep: Report) -> None:
    with session_scope() as s:
        try:
            out = import_file(s, content, file_name, PRESET[source], COLLECTOR_USER,
                              dry_run=False, kind="collector", source_url=url)
        except GlobalImportError as exc:
            s.rollback()
            if exc.code in ("duplicate", "empty"):
                rep.lines.append(f"{label}: nothing new ({exc.message_fa})")
                return
            with session_scope() as s2:  # keep the file that did not parse
                save_raw(s2, RAW_SOURCE, f"{PRESET[source]}:{file_name}"[:255], content)
            raise Failed(f"{label}: import failed: {exc.message_fa}") from None
    from orechain.metrics.common import invalidate_cache
    invalidate_cache()
    rep.new += out["inserted"]
    rep.revised += out["revised"]
    unknown = f", unknown {', '.join(out['unknown_symbols'])}" if out["unknown_symbols"] else ""
    rep.lines.append(f"{label}: {out['rows']} values, new {out['inserted']}, unchanged "
                     f"{out['unchanged']}, revised (pending) {out['revised']}, rejected "
                     f"{out['rejected']}{unknown}; import {out['import_id']}")


def collect_source(source: str, full: bool = False, http: Http | None = None,
                   today: date | None = None) -> Report:
    """Download and import one source; records one ``collector_run``. Never raises for
    refusals or failures (they are in the report)."""
    today = today or clock.tehran_date()
    rep = Report(source)
    started = datetime.now(UTC)
    with session_scope() as s:
        run = CollectorRun(collector=f"global_{source}", window="full" if full else "recent",
                           status="running", rows=0, started_at=started)
        s.add(run)
        s.flush()
        run_id = run.id
    own = http is None
    http = http or Http()
    try:
        jobs = _downloads(source, full, today)
        if not jobs:
            rep.status = "empty"
            rep.lines.append("no instruments of this provider in the catalog")
        for label, url, params, name in jobs:
            resp = http.get(url, params)
            _import(source, label, str(resp.url), name, resp.content, rep)
        if rep.status == "ok" and not (rep.new or rep.revised):
            rep.status = "empty"
    except Refused as exc:
        rep.status, rep.error = "refused", f"refused: {exc}"
    except Failed as exc:
        rep.status, rep.error = "failed", str(exc)
    except Exception as exc:  # noqa: BLE001 - recorded, never retried
        rep.status, rep.error = "failed", f"{type(exc).__name__}: {exc}"
    finally:
        if own:
            http.close()
    with session_scope() as s:
        run = s.get(CollectorRun, run_id)
        run.status = {"refused": "failed"}.get(rep.status, rep.status)
        run.rows = rep.new + rep.revised
        run.error = rep.error[:2000] if rep.error else (None if rep.status == "ok"
                                                         else "no new values")
        run.finished_at = datetime.now(UTC)
    return rep


def print_report(rep: Report) -> None:
    head = {"ok": "ok", "empty": "nothing new", "refused": "REFUSED - stopped, not retried",
            "failed": "FAILED - stopped, not retried"}[rep.status]
    print(f"global {rep.source}: {head}")
    for line in rep.lines:
        print(f"  {line}")
    if rep.error:
        print(f"  {rep.error}", file=sys.stderr if rep.status != "ok" else sys.stdout)


def collect(sources: list[str] | tuple[str, ...], full: bool = False,
            transport: httpx.BaseTransport | None = None, today: date | None = None
            ) -> list[Report]:
    http = Http(transport)
    try:
        return [collect_source(src, full, http, today) for src in sources]
    finally:
        http.close()


def wb_due(today: date, from_day: int) -> bool:
    """The World Bank file is fetched once a month: from ``from_day`` until a run of this
    month imported something new."""
    if today.day < from_day:
        return False
    start = datetime(today.year, today.month, 1, tzinfo=UTC)
    with session_scope() as s:
        done = s.scalar(select(func.count()).select_from(CollectorRun).where(
            CollectorRun.collector == "global_worldbank", CollectorRun.status == "ok",
            CollectorRun.started_at >= start))
    return not done


def run_scheduled(sources: tuple[str, ...], wb_from_day: int, today: date | None = None,
                  transport: httpx.BaseTransport | None = None) -> int:
    """The scheduler's ``global`` job: FRED and ECB daily, the World Bank monthly."""
    today = today or clock.tehran_date()
    todo = [s for s in sources if s != "worldbank" or wb_due(today, wb_from_day)]
    if not todo:
        print("global: nothing due (World Bank already fetched this month)")
        return 0
    reports = collect(todo, transport=transport, today=today)
    for rep in reports:
        print_report(rep)
    return 1 if any(r.status in ("refused", "failed") for r in reports) else 0


def run(args: argparse.Namespace) -> int:
    source = getattr(args, "source", None)
    sources = [source] if source else list(SOURCES)
    reports = collect(sources, full=bool(getattr(args, "full", False)))
    for rep in reports:
        print_report(rep)
    return 1 if any(r.status in ("refused", "failed") for r in reports) else 0
