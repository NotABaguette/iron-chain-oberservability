"""IME (Iran Mercantile Exchange) physical-market trades.

    POST https://www.ime.co.ir/subsystems/ime/services/home/imedata.asmx/GetAmareMoamelatList
    {"Language":8,"fari":false,"GregorianFromDate":"1405/09/01","GregorianToDate":"1405/09/14",
     "MainCat":1,"Cat":49,"SubCat":0,"Producer":0}
    -> {"d": "<JSON array as a string>"}      (decoded twice)

Despite the field names the dates are JALALI (Gregorian dates return ``[]``); 0 = wildcard.

Units (verified on real rows): ``Price``/``MinPrice``/``MaxPrice``/``ArzeBasePrice`` are rial
per KG, ``Quantity`` is tons (``Unit`` = «تن»), ``TotalPrice`` = Quantity x Price, i.e.
thousand rial. Stored in ``ime_trade`` as rial per TON (x1000) and ``value_rial`` in rial
(x1000). Rows in another unit or currency keep their quantities but get NULL prices/value
(never mixed into rial-per-ton series) and are left unmapped.

Report key: ``xTalarReportPK`` is NOT unique. Every matching-market fill (ContractType
«... (مچینگ)») has ``xTalarReportPK = 0``, and in old data two broker rows occasionally share
one PK. So ``report_pk`` is the IME PK when it is non-zero and unique within the response;
otherwise a deterministic negative 62-bit key hashed from the row's identifying fields
(date, symbol, offer id, PK, contract type, qty, price, value, broker, category) plus an
ordinal among byte-identical rows. Windows are whole days, so a re-fetch of any window
reproduces the same keys and re-running changes nothing.

Rows with Quantity 0 (offer not sold) are stored with qty 0 and NULL prices: they carry the
offered/demanded volumes.

Category groups are given as ``"<MainCat>-<Cat>"`` or a bare Cat (MainCat 1). Defaults:
steel 1-1, iron ore 1-49, sponge iron 1-97. (MainCat 4 Cat 96 «آهن اسفنجی» exists in the lookup
but returned no trades for any year probed, 1386-1405.)

Each (group, window) is one ``collector_run`` (collector='ime', window='1-49:1405/08/01-1405/08/30').
Windows are Jalali months, processed newest first; a month that fails or is too large is
split into 7-day windows. A window with ordinary trading days (Sat-Wed, outside Nowruz)
and zero rows is recorded ``empty``. Windows already ``ok`` are skipped unless ``--force``.
Each window commits on its own.

Own-file rows (``ime_trade.import_id`` set, from ``POST /api/admin/data/import?source=ime``)
are a stand-in until the API answers: when a window returns rows for a day, the file rows of
that day and category group are deleted first and the API rows stored in their place
(``replace_file_rows``; audit ``ime.replace_file_rows``).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from orechain.core.db import session_scope
from orechain.core.jalali import format_jdate, iter_windows, jym, to_gregorian, to_jalali
from orechain.core.rawstore import save_raw
from orechain.core.textnorm import to_number
from orechain.mapping.apply import map_ime_row
from orechain.mapping.rules import Rule, load_rules
from orechain.models import AuditLog, CollectorRun, ImeTrade

BASE_URL = "https://www.ime.co.ir/subsystems/ime/services/home/imedata.asmx/"
TRADES_METHOD = "GetAmareMoamelatList"
COLLECTOR = "ime"
USER_AGENT = "orechain-monitor/0.1"
DEFAULT_GROUPS = ["1-1", "1-49", "1-97"]
MIN_INTERVAL_S = 1.0
RETRIES = 4
MAX_BYTES = 25_000_000
RIAL = "ریال"
KG_PER_UNIT = {"تن": 1000.0}


class SourceRefused(RuntimeError):
    """IME answered 401/403/451 -- stop, do not work around it."""


class TooLarge(RuntimeError):
    pass


# --- HTTP (private to this module) -------------------------------------------

class _Http:
    def __init__(self) -> None:
        self.client = httpx.Client(
            headers={"User-Agent": USER_AGENT, "Accept": "application/json",
                     "Content-Type": "application/json; charset=utf-8"},
            timeout=httpx.Timeout(120.0), follow_redirects=True)
        self._last = 0.0
        self.requests = 0

    def post(self, method: str, body: dict) -> bytes:
        delay = 2.0
        payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
        for attempt in range(1, RETRIES + 1):
            wait = MIN_INTERVAL_S - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            try:
                self.requests += 1
                resp = self.client.post(BASE_URL + method, content=payload)
            except httpx.HTTPError as exc:
                err = f"{type(exc).__name__}: {exc}"
            else:
                if resp.status_code in (401, 403, 451):
                    raise SourceRefused(f"HTTP {resp.status_code} from IME {method}")
                if resp.status_code == 200:
                    return resp.content
                err = f"HTTP {resp.status_code}"
            finally:
                self._last = time.monotonic()
            if attempt == RETRIES:
                raise RuntimeError(f"IME {method}: {err} after {RETRIES} attempts")
            time.sleep(delay)
            delay *= 2
        raise AssertionError("unreachable")

    def close(self) -> None:
        self.client.close()


# --- decoding and conversion ---------------------------------------------------------

def decode_response(content: bytes) -> list[dict]:
    """``{"d": "<json array string>"}`` -> list of row dicts (also accepts an already-decoded d)."""
    outer = json.loads(content.decode("utf-8"))
    d = outer.get("d") if isinstance(outer, dict) else outer
    if isinstance(d, str):
        d = json.loads(d) if d.strip() else []
    if d is None:
        return []
    if not isinstance(d, list):
        raise ValueError(f"unexpected IME payload type: {type(d).__name__}")
    return d


def _num(v) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return to_number(v)
    except ValueError:
        return None


def _pos(v) -> float | None:
    n = _num(v)
    return n if n is not None and n > 0 else None


def _text(v, limit: int) -> str | None:
    if v is None:
        return None
    s = " ".join(str(v).split())
    return s[:limit] if s else None


def _identity(raw: dict) -> list:
    return [raw.get(k) for k in ("date", "Symbol", "arzehPk", "xTalarReportPK", "ContractType",
                                 "Quantity", "Price", "TotalPrice", "cBrokerSpcName",
                                 "Category")]


def synthetic_key(raw: dict, ordinal: int) -> int:
    """Deterministic negative 62-bit key for rows without a usable IME PK."""
    s = json.dumps(_identity(raw) + [ordinal], ensure_ascii=False, default=str)
    h = int.from_bytes(hashlib.sha256(s.encode("utf-8")).digest()[:8], "big") & ((1 << 62) - 1)
    return -(h + 1)


def assign_report_keys(rows: list[dict]) -> list[int]:
    """One ``report_pk`` per row (see module docstring)."""
    pk_count: dict[int, int] = {}
    for r in rows:
        pk = _pk(r)
        if pk:
            pk_count[pk] = pk_count.get(pk, 0) + 1
    seen: dict[str, int] = {}
    keys = []
    for r in rows:
        pk = _pk(r)
        if pk and pk_count[pk] == 1:
            keys.append(pk)
            continue
        ident = json.dumps(_identity(r), ensure_ascii=False, default=str)
        ordinal = seen.get(ident, 0)
        seen[ident] = ordinal + 1
        keys.append(synthetic_key(r, ordinal))
    return keys


def _pk(r: dict) -> int:
    try:
        return int(r.get("xTalarReportPK") or 0)
    except (TypeError, ValueError):
        return 0


def convert_row(raw: dict) -> dict | None:
    """IME row -> ``ImeTrade`` column values (without report_pk / product). None if undated."""
    try:
        jd = format_jdate(raw.get("date"))
    except (ValueError, TypeError):
        return None
    g = to_gregorian(jd)
    jy, jm = jym(g)
    unit = _text(raw.get("Unit"), 32)
    currency = _text(raw.get("Currency"), 16)
    factor = KG_PER_UNIT.get(unit or "")
    rial = currency in (None, RIAL)
    per_ton = (lambda v: _pos(v) * factor if _pos(v) is not None else None) \
        if factor and rial else (lambda v: None)
    total = _pos(raw.get("TotalPrice"))
    qty = _num(raw.get("Quantity"))
    return {
        "gdate": g, "jdate": jd, "jyear": jy, "jmonth": jm,
        "goods_name": _text(raw.get("GoodsName"), 500) or "",
        "symbol": _text(raw.get("Symbol"), 64),
        "producer": _text(raw.get("ProducerName"), 255),
        "supplier": _text(raw.get("ArzehKonandeh"), 255),
        "contract_type": _text(raw.get("ContractType"), 64),
        "category": _text(raw.get("Category"), 64),
        "price_min": per_ton(raw.get("MinPrice")),
        "price_avg": per_ton(raw.get("Price")),
        "price_max": per_ton(raw.get("MaxPrice")),
        "base_price": per_ton(raw.get("ArzeBasePrice")),
        "offered": _num(raw.get("arze")),
        "demand": _num(raw.get("taghaza")),
        "qty": qty,
        # TotalPrice is in thousand rial (tons x rial/kg)
        "value_rial": total * 1000.0 if (total is not None and factor and rial and qty) else None,
        "currency": currency,
        "unit": unit,
        "talar": _text(raw.get("Talar"), 64),
        "delivery_date": _text(raw.get("DeliveryDate"), 32),
        # «نوع تسویه»: cash-paid or credit allowed (see core.settlement)
        "settlement": _text(raw.get("Tasvieh"), 32),
    }


# --- storage -------------------------------------------------------------------------

_COMPARE = ("gdate", "jdate", "jyear", "jmonth", "goods_name", "symbol", "producer", "supplier",
            "contract_type", "category", "price_min", "price_avg", "price_max", "base_price",
            "offered", "demand", "qty", "value_rial", "currency", "unit", "talar",
            "delivery_date", "product_id", "is_benchmark")


def upsert_trades(session: Session, raw_rows: list[dict], rules: list[Rule],
                  raw_document_id: int | None = None) -> dict[str, int]:
    """Convert, map and upsert rows on ``report_pk``. Returns counts."""
    stats = {"rows": len(raw_rows), "inserted": 0, "updated": 0, "unchanged": 0, "skipped": 0,
             "nonrial_or_unit": 0, "key_collisions": 0, "settlement_filled": 0}
    keys = assign_report_keys(raw_rows)
    records: list[tuple[int, dict, dict]] = []
    for raw, key in zip(raw_rows, keys):
        vals = convert_row(raw)
        if vals is None:
            stats["skipped"] += 1
            continue
        if vals["currency"] not in (None, RIAL) or vals["unit"] not in KG_PER_UNIT:
            stats["nonrial_or_unit"] += 1
        pid, bench = map_ime_row(rules, vals["goods_name"], vals["category"], vals["currency"],
                                 vals["producer"], vals["contract_type"], vals["talar"])
        vals["product_id"], vals["is_benchmark"] = pid, bench
        records.append((key, vals, raw))

    existing: dict[int, ImeTrade] = {}
    all_keys = [k for k, _, _ in records]
    for i in range(0, len(all_keys), 500):
        chunk = all_keys[i:i + 500]
        for t in session.scalars(select(ImeTrade).where(ImeTrade.report_pk.in_(chunk))):
            existing[t.report_pk] = t

    for key, vals, raw in records:
        obj = existing.get(key)
        if obj is not None and (obj.jdate != vals["jdate"] or obj.symbol != vals["symbol"]):
            # Same IME PK on a different trade (should not happen): keep both, rekey this one.
            stats["key_collisions"] += 1
            key = synthetic_key(raw, -1)
            obj = existing.get(key) or session.scalar(
                select(ImeTrade).where(ImeTrade.report_pk == key))
        if obj is None:
            obj = ImeTrade(report_pk=key, raw_document_id=raw_document_id, **vals)
            session.add(obj)
            existing[key] = obj
            stats["inserted"] += 1
            continue
        changed = False
        for k in _COMPARE:
            if getattr(obj, k) != vals[k]:
                setattr(obj, k, vals[k])
                changed = True
        # A settlement IME now gives for a row stored without one (rows saved before the field
        # was kept) is a fill, not a revision: it does not count as an update on its own.
        filled = False
        if obj.settlement != vals["settlement"]:
            if obj.settlement is None:
                filled = True
            else:
                changed = True
            obj.settlement = vals["settlement"]
        if changed:
            obj.raw_document_id = raw_document_id
            stats["updated"] += 1
        else:
            stats["unchanged"] += 1
            stats["settlement_filled"] += filled
    session.flush()
    return stats


def replace_file_rows(session: Session, raw_rows: list[dict], main: int, cat: int) -> int:
    """Delete own-file rows of the days this API answer covers, for its category group."""
    days = sorted({v["gdate"] for v in map(convert_row, raw_rows) if v is not None})
    if not days:
        return 0
    group = f"{main}-{cat}"
    n = session.execute(delete(ImeTrade).where(
        ImeTrade.import_id.is_not(None), ImeTrade.gdate.in_(days),
        or_(ImeTrade.category == group, ImeTrade.category.like(group + "-%")))).rowcount or 0
    if n:
        shown = ", ".join(format_jdate(d) for d in days[:10]) + (" ..." if len(days) > 10 else "")
        session.add(AuditLog(username="collector", action="ime.replace_file_rows",
                             detail=f"replaced {n} file rows for {group} on {shown}",
                             at=datetime.now(UTC)))
        session.flush()
    return n


# --- windows -------------------------------------------------------------------------

def parse_groups(cats: list[str] | None) -> list[tuple[int, int]]:
    out = []
    for c in cats or DEFAULT_GROUPS:
        c = str(c).strip()
        if not c:
            continue
        if "-" in c:
            main, cat = c.split("-", 1)
            out.append((int(main), int(cat)))
        else:
            out.append((1, int(c)))
    return out


def has_trading_days(date_from: str, date_to: str) -> bool:
    """True if the window has a Saturday-Wednesday outside Nowruz (Farvardin 1-4, 12-13)."""
    d, end = to_gregorian(date_from), to_gregorian(date_to)
    while d <= end:
        if d.weekday() in (5, 6, 0, 1, 2):  # Sat, Sun, Mon, Tue, Wed
            j = to_jalali(d)
            if not (j.month == 1 and (j.day <= 4 or j.day in (12, 13))):
                return True
        d += timedelta(days=1)
    return False


def window_key(main: int, cat: int, date_from: str, date_to: str) -> str:
    return f"{main}-{cat}:{date_from}-{date_to}"


def _is_ok(key: str) -> bool:
    with session_scope() as s:
        return s.scalar(select(CollectorRun.id).where(
            CollectorRun.collector == COLLECTOR, CollectorRun.window == key,
            CollectorRun.status == "ok").limit(1)) is not None


def _start_run(key: str) -> int:
    with session_scope() as s:
        run = CollectorRun(collector=COLLECTOR, window=key, status="running", rows=0,
                           started_at=datetime.now(UTC))
        s.add(run)
        s.flush()
        return run.id


def _finish_run(session: Session, run_id: int, status: str, rows: int, error: str | None) -> None:
    run = session.get(CollectorRun, run_id)
    run.status, run.rows = status, rows
    run.error = error[:2000] if error else None
    run.finished_at = datetime.now(UTC)


def fetch_window(http: _Http, main: int, cat: int, date_from: str, date_to: str
                 ) -> tuple[bytes, list[dict]]:
    body = {"Language": 8, "fari": False, "GregorianFromDate": date_from,
            "GregorianToDate": date_to, "MainCat": main, "Cat": cat, "SubCat": 0, "Producer": 0}
    content = http.post(TRADES_METHOD, body)
    if len(content) > MAX_BYTES:
        raise TooLarge(f"response {len(content):,} bytes > {MAX_BYTES:,}")
    return content, decode_response(content)


class _Ctx:
    def __init__(self, http: _Http, rules: list[Rule], force: bool):
        self.http, self.rules, self.force = http, rules, force
        self.totals = {"windows": 0, "ok": 0, "empty": 0, "failed": 0, "skipped": 0,
                       "rows": 0, "inserted": 0, "updated": 0, "unchanged": 0}


def process_window(ctx: _Ctx, main: int, cat: int, date_from: str, date_to: str,
                   allow_split: bool = True) -> str:
    """Fetch, store and record one window. Returns its status ('ok'/'empty'/'failed'/'skipped')."""
    key = window_key(main, cat, date_from, date_to)
    if not ctx.force and _is_ok(key):
        ctx.totals["skipped"] += 1
        return "skipped"
    ctx.totals["windows"] += 1
    t0 = time.monotonic()
    run_id = _start_run(key)
    try:
        content, rows = fetch_window(ctx.http, main, cat, date_from, date_to)
    except SourceRefused as exc:
        with session_scope() as s:
            _finish_run(s, run_id, "failed", 0, f"refused: {exc}")
        raise
    except Exception as exc:
        err = f"{type(exc).__name__}: {exc}"
        span = (to_gregorian(date_to) - to_gregorian(date_from)).days
        if allow_split and span >= 7:
            print(f"  {key}: {err}; splitting into weeks", flush=True)
            subs = [process_window(ctx, main, cat, f, t, allow_split=False)
                    for f, t in iter_windows(date_from, date_to, "week")]
            status = "failed" if "failed" in subs else "ok"
            with session_scope() as s:
                _finish_run(s, run_id, status, 0, f"{err}; split into weeks: {','.join(subs)}")
            ctx.totals[status] += 1
            return status
        with session_scope() as s:
            _finish_run(s, run_id, "failed", 0, err)
        ctx.totals["failed"] += 1
        print(f"  {key}: FAILED {err}", flush=True)
        return "failed"

    with session_scope() as s:
        doc = save_raw(s, "ime", f"{TRADES_METHOD}:{key}", content)
        replaced = replace_file_rows(s, rows, main, cat) if rows else 0
        stats = upsert_trades(s, rows, ctx.rules, doc.id)
        if rows:
            status, error = "ok", None
            if stats["key_collisions"]:
                error = f"{stats['key_collisions']} IME PK collisions re-keyed"
        elif has_trading_days(date_from, date_to):
            status, error = "empty", "zero rows in a window with ordinary trading days"
        else:
            status, error = "ok", "no trading days in window"
        _finish_run(s, run_id, status, len(rows), error)
    ctx.totals[status] += 1
    for k in ("inserted", "updated", "unchanged"):
        ctx.totals[k] += stats[k]
    ctx.totals["rows"] += len(rows)
    extra = f" nonrial/unit={stats['nonrial_or_unit']}" if stats["nonrial_or_unit"] else ""
    extra += f" file_rows_replaced={replaced}" if replaced else ""
    filled = stats["settlement_filled"]
    extra += f" settlement_filled={filled}" if filled else ""
    print(f"  {key}: {status} rows={len(rows)} ins={stats['inserted']} upd={stats['updated']} "
          f"same={stats['unchanged']}{extra} ({len(content)/1e6:.2f} MB, "
          f"{time.monotonic() - t0:.1f}s)", flush=True)
    return status


def run(args: argparse.Namespace) -> int:
    date_from, date_to = format_jdate(args.date_from), format_jdate(args.date_to)
    if to_gregorian(date_from) > to_gregorian(date_to):
        print("--from is after --to", file=sys.stderr)
        return 2
    groups = parse_groups(getattr(args, "cats", None))
    force = bool(getattr(args, "force", False))
    windows = list(iter_windows(date_from, date_to, "month"))[::-1]  # newest first
    with session_scope() as s:
        rules = load_rules(s, "ime")
    if not rules:
        print("note: no IME mapping rules loaded; trades are stored unmapped "
              "(run `db seed`, then `map --source ime`).", file=sys.stderr)
    http = _Http()
    ctx = _Ctx(http, rules, force)
    started = time.monotonic()
    try:
        for f, t in windows:
            for main, cat in groups:
                process_window(ctx, main, cat, f, t)
    except SourceRefused as exc:
        print(f"IME refused the request ({exc}); stopping. No workaround attempted.",
              file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("interrupted; completed windows are committed, re-run to resume.", file=sys.stderr)
        return 130
    finally:
        http.close()
    t = ctx.totals
    print(f"ime {date_from}..{date_to} groups={','.join(f'{m}-{c}' for m, c in groups)}: "
          f"windows {t['windows']} (ok {t['ok']}, empty {t['empty']}, failed {t['failed']}), "
          f"skipped-ok {t['skipped']}, rows {t['rows']}, inserted {t['inserted']}, "
          f"updated {t['updated']}, unchanged {t['unchanged']}, requests {http.requests}, "
          f"{time.monotonic() - started:.0f}s")
    return 1 if t["failed"] else 0


__all__ = ["run", "decode_response", "convert_row", "assign_report_keys", "synthetic_key",
           "upsert_trades", "parse_groups", "has_trading_days", "window_key", "process_window"]
