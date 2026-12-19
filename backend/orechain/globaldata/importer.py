"""Imports: dry run (preview) then apply; revisions; manual entries with evidence.

Rules (docs/api-contract.md, "Global market series"):

- An exact re-upload (same SHA-256 as a stored import) is refused (409), also on a dry run.
- Each value is matched to one catalog instrument; a symbol not in the catalog is reported
  in ``unknown_symbols`` and never stored.
- Natural key (instrument, assess_date, revision). New date → ``new`` (revision 0, current).
  Same value as the current row, or as a pending/rejected revision → ``unchanged``.
  Different value → ``revised``: a new row with the next revision, status ``pending``, until
  an editor accepts (the old current row becomes ``superseded``, kept) or rejects it. A
  provider correction flag (Fastmarkets ``Correction``, Platts ``isCorrected``) is kept on
  the row (``corrected``); a corrected value is still pending.
- Monthly and quarterly instruments (and ``monthly_avg``) are stored on the first day of
  the month. Values are never forward-filled.
- ``rejected``: bad or future date, non-numeric or non-positive value (unless the
  instrument allows negatives, e.g. premiums), currency or unit that contradicts the
  catalog, two different values for one date in the same file (without a revision column).
- Apply stores the file in the raw store (source ``global``), one ``mkt_import`` row and the
  new/revised observations, each with its row reference (``Sheet!C12``). An apply with no
  usable row is refused (422) and stores nothing.

Functions flush; the caller commits (``api.deps.record_write`` or the collector).
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from orechain.core import clock
from orechain.core.jalali import jdate_str, jym, to_gregorian
from orechain.core.rawstore import save_raw
from orechain.core.textnorm import to_number
from orechain.globaldata import (EVIDENCE_SOURCE, PARSER_VERSION, PRESETS, RAW_SOURCE,
                                 GlobalImportError, iso_utc)
from orechain.globaldata.catalog import Catalog, norm_symbol
from orechain.globaldata.dates import AmbiguousDate, has_slash_dates, infer_order, parse_date
from orechain.globaldata.detect import PRESET_INFO, Cand, detect
from orechain.globaldata.reader import MAX_BYTES, read_book
from orechain.models import MktImport, MktInstrument, MktObs
from orechain.models.market import MKT_CURRENCIES

PREVIEW_MAX = 50
PROBLEMS_MAX = 200
DATE_ORDERS = ("dmy", "mdy")
MONTHLY = ("monthly", "quarterly")
EVIDENCE_TYPES = {".pdf": b"%PDF", ".png": b"\x89PNG", ".jpg": b"\xff\xd8\xff",
                  ".jpeg": b"\xff\xd8\xff", ".xlsx": b"PK\x03\x04"}
CURRENCY_NAMES = {"$": "USD", "us$": "USD", "usd": "USD", "usdollar": "USD", "dollar": "USD",
                  "€": "EUR", "eur": "EUR", "euro": "EUR", "cny": "CNY", "rmb": "CNY",
                  "yuan": "CNY", "try": "TRY", "aed": "AED", "dirham": "AED", "sar": "SAR",
                  "inr": "INR", "irr": "IRR", "rial": "IRR", "ریال": "IRR"}
STATUS_FA = {"current": "جاری", "pending": "در انتظار", "superseded": "جایگزین‌شده",
             "rejected": "ردشده"}


@dataclass
class Item:
    row_ref: str
    symbol: str | None
    bate: str | None
    inst: MktInstrument | None = None
    gdate: date | None = None
    value: float | None = None
    corrected: bool = False
    preliminary: bool = False
    file_revision: int | None = None
    status: str = ""  # new | unchanged | revised | rejected | skipped
    message: str | None = None
    revision: int = 0
    old_value: float | None = None


def same_value(a: float, b: float) -> bool:
    return abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))


def norm_currency(text) -> str | None:
    s = re.sub(r"\s", "", str(text or "")).lower()
    if not s:
        return None
    if s in CURRENCY_NAMES:
        return CURRENCY_NAMES[s]
    head = re.split(r"[/ ]", s)[0]
    if head in CURRENCY_NAMES:
        return CURRENCY_NAMES[head]
    return s.upper() if s.upper() in MKT_CURRENCIES else None


def norm_uom(text) -> str | None:
    s = str(text or "").lower()
    if "dmtu" in s:
        return "dmtu"
    if re.search(r"\bdmt\b|dry metric", s):
        return "dmt"
    if re.search(r"\bwmt\b|wet metric", s):
        return "wmt"
    if re.search(r"\b(mt|t|tonne|tonnes|ton|tons|metric ton)\b", s):
        return "t"
    return None


def _same_uom(a: str, b: str) -> bool:
    return a == b or {a, b} == {"t", "mt"}


def _store_date(inst: MktInstrument, d: date) -> date:
    if inst.frequency in MONTHLY or inst.calc_type == "monthly_avg":
        return d.replace(day=1)
    return d


def _check_value(inst: MktInstrument, raw) -> tuple[float | None, str | None]:
    try:
        v = to_number(raw)
    except ValueError:
        return None, f"مقدار عددی نیست: «{raw}»."
    if v is None:
        return None, None
    if v <= 0 and not inst.allow_negative:
        return None, f"مقدار باید مثبت باشد: {v:g}."
    return v, None


def _check_date(inst: MktInstrument, raw, order: str | None) -> tuple[date | None, str | None]:
    try:
        d = parse_date(raw, order)
    except AmbiguousDate:
        return None, f"ترتیب روز و ماه تاریخ «{raw}» معلوم نیست."
    except ValueError:
        return None, f"تاریخ نامعتبر است: «{raw}»."
    if d is None:
        return None, "تاریخ خالی است."
    d = _store_date(inst, d)
    if d > clock.tehran_date():
        return None, f"تاریخ {d.isoformat()} در آینده است."
    return d, None


def _date_order(cands: list[Cand], given: str | None) -> str | None:
    raws = [c.date_raw for c in cands]
    if not has_slash_dates(raws):
        return given
    found = infer_order(raws)
    if found == "conflict":
        raise GlobalImportError("تاریخ‌های فایل هم به ترتیب روز/ماه و هم ماه/روز نوشته شده‌اند؛ "
                                "تاریخ‌ها را یکدست کنید.", 422)
    if given:
        if found and found != given:
            raise GlobalImportError(f"ترتیب تاریخ داده‌شده ({given}) با تاریخ‌های فایل ({found}) "
                                    f"نمی‌خواند.", 422)
        return given
    if found is None:
        for r in raws:
            try:
                parse_date(r)
            except AmbiguousDate:
                raise GlobalImportError(
                    "ترتیب روز و ماه در تاریخ‌های فایل (مثل «03/04/2026») معلوم نیست؛ "
                    "date_order را dmy (روز/ماه/سال) یا mdy (ماه/روز/سال) بفرستید.", 422) from None
            except ValueError:
                continue
    return found


def _resolve(catalog: Catalog, cands: list[Cand], order: str | None
             ) -> tuple[list[Item], set[str], list[tuple[str, str]]]:
    items, unknown, problems = [], set(), []
    for c in cands:
        it = Item(c.row_ref, c.symbol, c.bate, corrected=c.corrected, preliminary=c.preliminary,
                  file_revision=c.revision)
        items.append(it)
        m = catalog.match(c.symbol, provider=c.provider, bate=c.bate, calc_type=c.calc_type,
                          pool=c.pool)
        if m.error:
            it.status = "skipped"
            sym = norm_symbol(c.symbol)
            if m.error == "unknown_symbol":
                unknown.add(sym)
            elif m.error == "other_provider":
                it.message = (f"نماد {sym} در فهرست برای {m.detail} است، نه {c.provider}؛ "
                              f"آن را با قالب درست بفرستید.")
            elif m.error == "unknown_bate":
                it.message = f"«{m.detail}» برای نماد {sym} در فهرست نیست."
            else:
                it.message = f"نماد {sym} چند ابزار دارد ({m.detail})؛ ستون bate را پر کنید."
            continue
        inst = it.inst = m.inst
        it.symbol, it.bate = inst.symbol, inst.bate
        d, err = _check_date(inst, c.date_raw, order)
        if err:
            it.status, it.message = "rejected", err
            continue
        v, err = _check_value(inst, c.value_raw)
        if err:
            it.status, it.message = "rejected", err
            continue
        if v is None:
            it.status = "skipped"
            continue
        if c.currency and inst.currency != "rate":
            cur = norm_currency(c.currency)
            if cur and cur != inst.currency:
                it.status = "rejected"
                it.message = f"ارز فایل ({c.currency}) با ارز ابزار در فهرست ({inst.currency}) نمی‌خواند."
                continue
        if c.unit and inst.uom:
            u = norm_uom(c.unit)
            if u and not _same_uom(u, inst.uom):
                it.status = "rejected"
                it.message = f"واحد فایل ({c.unit}) با واحد ابزار در فهرست ({inst.uom}) نمی‌خواند."
                continue
        it.gdate, it.value = d, v
    _within_file(items)
    return items, unknown, problems


def _within_file(items: list[Item]) -> None:
    groups: dict[tuple, list[Item]] = {}
    for it in items:
        if not it.status:
            groups.setdefault((it.inst.id, it.gdate), []).append(it)
    for lst in groups.values():
        if len(lst) == 1:
            continue
        if any(it.file_revision is not None for it in lst):
            best = max(lst, key=lambda it: (it.file_revision if it.file_revision is not None
                                            else -1))
            for it in lst:
                if it is not best:
                    it.status = "skipped"
            continue
        if all(same_value(it.value, lst[0].value) for it in lst):
            for it in lst[1:]:
                it.status = "unchanged"
            continue
        vals = "، ".join(f"{it.value:g}" for it in lst)
        for it in lst:
            it.status = "rejected"
            it.message = f"در همین فایل برای یک تاریخ چند مقدار متفاوت آمده است ({vals})."


def _classify(session: Session, items: list[Item]) -> None:
    todo = [it for it in items if not it.status]
    if not todo:
        return
    ids = {it.inst.id for it in todo}
    lo, hi = min(it.gdate for it in todo), max(it.gdate for it in todo)
    existing: dict[tuple, list[MktObs]] = {}
    for o in session.scalars(select(MktObs).where(MktObs.instrument_id.in_(ids),
                                                  MktObs.assess_date >= lo,
                                                  MktObs.assess_date <= hi)):
        existing.setdefault((o.instrument_id, o.assess_date), []).append(o)
    for it in todo:
        rows = existing.get((it.inst.id, it.gdate), [])
        if not rows:
            it.status, it.revision = "new", 0
            continue
        cur = next((r for r in rows if r.status == "current"), None)
        it.old_value = cur.value if cur else None
        if cur is not None and same_value(cur.value, it.value):
            it.status = "unchanged"
        elif any(r.status in ("pending", "rejected") and same_value(r.value, it.value)
                 for r in rows):
            it.status = "unchanged"
        else:
            it.status = "revised"
            it.revision = max(r.revision for r in rows) + 1


def _problems(items: list[Item], extra: list[tuple[str, str]]) -> list[dict]:
    out = [{"row_ref": ref, "message_fa": msg} for ref, msg in extra]
    out += [{"row_ref": it.row_ref, "message_fa": it.message} for it in items if it.message]
    if len(out) > PROBLEMS_MAX:
        n = len(out) - PROBLEMS_MAX
        out = out[:PROBLEMS_MAX] + [{"row_ref": None, "message_fa": f"و {n} مورد دیگر."}]
    return out


def _summary(catalog: Catalog, items: list[Item], unknown: set[str],
             problems: list[tuple[str, str]], preset: str, sha: str, dry_run: bool,
             import_id: int | None) -> dict:
    counts = Counter(it.status for it in items)
    preview = []
    for it in items:
        if it.status == "skipped" or len(preview) >= PREVIEW_MAX:
            continue
        preview.append({
            "row_ref": it.row_ref,
            "series": catalog.series_of(it.inst).code if it.inst else None,
            "symbol": it.symbol, "bate": it.bate, "instrument_id": it.inst.id if it.inst else None,
            "date": jdate_str(it.gdate) if it.gdate else None,
            "gdate": it.gdate.isoformat() if it.gdate else None,
            "value": it.value, "status": it.status,
            "old_value": it.old_value if it.status == "revised" else None,
            "corrected": it.corrected, "message_fa": it.message})
    return {"import_id": import_id, "dry_run": dry_run, "preset": preset, "sha256": sha,
            "rows": len(items), "inserted": counts["new"], "unchanged": counts["unchanged"],
            "revised": counts["revised"], "rejected": counts["rejected"],
            "skipped": counts["skipped"], "unknown_symbols": sorted(unknown),
            "problems": _problems(items, problems), "preview": preview}


def _refuse_duplicate(session: Session, sha: str) -> None:
    old = session.scalar(select(MktImport).where(MktImport.sha256 == sha))
    if old is not None:
        raise GlobalImportError(
            f"این فایل قبلاً وارد شده است (ورود شمارهٔ {old.id}، {clock.tehran_day(old.imported_at)}، "
            f"به‌دست {old.imported_by})؛ چیزی تغییر نکرد.", 409, "duplicate")


def _refuse_empty(items: list[Item], unknown: set[str]) -> None:
    if any(it.status in ("new", "unchanged", "revised") for it in items):
        return
    counts = Counter(it.status for it in items)
    first = next((it.message for it in items if it.message), None)
    parts = [f"ردشده: {counts['rejected']}", f"نادیده: {counts['skipped']}"]
    if unknown:
        parts.append("نماد ناشناخته: " + "، ".join(sorted(unknown)[:5]))
    raise GlobalImportError("هیچ ردیف قابل‌ثبتی در فایل نیست؛ چیزی ذخیره نشد ("
                            + "؛ ".join(parts) + ")" + (f". نمونه: {first}" if first else "."),
                            422, "empty")


def _store(session: Session, items: list[Item], unknown: set[str], *, kind: str,
           file_name: str, content: bytes, sha: str, preset: str, provider: str | None,
           user: str, source_url: str | None = None, note: str | None = None,
           evidence: tuple[str, str, int] | None = None) -> MktImport:
    doc = save_raw(session, RAW_SOURCE, f"{preset}:{file_name}"[:255], content)
    now = clock.now()
    counts = Counter(it.status for it in items)
    problems = counts["rejected"] or counts["skipped"] or unknown
    imp = MktImport(kind=kind, file_name=file_name[:255], sha256=sha, size=len(content),
                    raw_document_id=doc.id, preset=preset, provider=provider,
                    source_url=source_url, imported_by=user, imported_at=now, rows=len(items),
                    inserted=counts["new"], unchanged=counts["unchanged"],
                    revised=counts["revised"], rejected=counts["rejected"],
                    skipped=counts["skipped"], status="problems" if problems else "ok",
                    note=note, parser_version=PARSER_VERSION)
    if evidence:
        imp.evidence_name, imp.evidence_sha256, imp.evidence_raw_document_id = evidence
    session.add(imp)
    session.flush()
    for it in items:
        if it.status not in ("new", "revised"):
            continue
        y, m = jym(it.gdate)
        session.add(MktObs(instrument_id=it.inst.id, import_id=imp.id, assess_date=it.gdate,
                           jdate=jdate_str(it.gdate), jyear=y, jmonth=m, value=it.value,
                           revision=it.revision,
                           status="current" if it.status == "new" else "pending",
                           corrected=it.corrected, preliminary=it.preliminary,
                           recorded_at=now, row_ref=it.row_ref[:64]))
    session.flush()
    return imp


def import_file(session: Session, content: bytes, file_name: str, preset: str, user: str,
                dry_run: bool = True, date_order: str | None = None, kind: str = "file",
                source_url: str | None = None, note: str | None = None) -> dict:
    """Dry run (``dry_run=True``: nothing stored) or apply one file; returns the summary."""
    if preset not in PRESETS:
        raise GlobalImportError(f"قالب (preset) نامعتبر است: «{preset}»؛ مقدارهای مجاز: "
                                f"{', '.join(PRESETS)}.", 422)
    if date_order is not None and date_order not in DATE_ORDERS:
        raise GlobalImportError("ترتیب تاریخ (date_order) باید dmy یا mdy باشد.", 422)
    sha = hashlib.sha256(content or b"").hexdigest()
    _refuse_duplicate(session, sha)
    sheets = read_book(content, file_name)
    catalog = Catalog.load(session)
    det = detect(sheets, preset, catalog)
    order = _date_order(det.cands, date_order)
    items, unknown, problems = _resolve(catalog, det.cands, order)
    unknown |= det.unknown_symbols
    problems = det.problems + problems
    _classify(session, items)
    import_id = None
    if not dry_run:
        _refuse_empty(items, unknown)
        provider = PRESET_INFO[preset]["provider"]
        if provider is None:
            provs = {it.inst.provider for it in items if it.inst is not None}
            provider = provs.pop() if len(provs) == 1 else None
        imp = _store(session, items, unknown, kind=kind, file_name=file_name, content=content,
                     sha=sha, preset=preset, provider=provider, user=user,
                     source_url=source_url, note=note)
        import_id = imp.id
    return _summary(catalog, items, unknown, problems, preset, sha, dry_run, import_id)


# --- manual entry ----------------------------------------------------------------------

def check_evidence(name: str | None, content: bytes | None) -> str:
    if not content:
        raise GlobalImportError("سند (evidence) لازم است: فایل PDF، PNG، JPG یا XLSX منبع عدد را "
                                "پیوست کنید.", 422)
    ext = "." + (name or "").rsplit(".", 1)[-1].lower() if "." in (name or "") else ""
    magic = EVIDENCE_TYPES.get(ext)
    if magic is None or not content.startswith(magic):
        raise GlobalImportError("سند باید فایل PDF، PNG، JPG یا XLSX باشد.", 400)
    if len(content) > MAX_BYTES:
        raise GlobalImportError(f"حجم سند بیش از {MAX_BYTES // (1024 * 1024)} مگابایت است.", 400)
    return ext


def manual_entry(session: Session, instrument_id: int, day: str, value, note: str | None,
                 evidence_name: str | None, evidence: bytes | None, user: str,
                 dry_run: bool = False) -> dict:
    """One value typed by an editor, with the source document (stored too)."""
    check_evidence(evidence_name, evidence)
    inst = session.get(MktInstrument, instrument_id)
    if inst is None:
        raise GlobalImportError(f"ابزاری با شناسهٔ {instrument_id} در فهرست نیست.", 422)
    catalog = Catalog.load(session)
    inst = catalog.instruments[inst.id]
    it = Item("manual", inst.symbol, inst.bate, inst=inst)
    gdate = _store_date(inst, to_gregorian(day))
    if gdate > clock.tehran_date():
        it.status, it.message = "rejected", f"تاریخ {day} در آینده است."
    else:
        v, err = _check_value(inst, value)
        if err or v is None:
            it.status, it.message = "rejected", err or "مقدار لازم است."
        it.gdate, it.value = gdate, v
    items = [it]
    _classify(session, items)
    now = clock.now()
    ev_sha = hashlib.sha256(evidence).hexdigest()
    record = {"kind": "manual", "instrument_id": inst.id, "provider": inst.provider,
              "symbol": inst.symbol, "bate": inst.bate, "calc_type": inst.calc_type,
              "date": jdate_str(gdate), "gdate": gdate.isoformat(), "value": it.value,
              "note": note, "entered_by": user, "entered_at": now.isoformat(),
              "evidence_name": evidence_name, "evidence_sha256": ev_sha}
    content = json.dumps(record, ensure_ascii=False, sort_keys=True).encode("utf-8")
    sha = hashlib.sha256(content).hexdigest()
    import_id = None
    if not dry_run:
        if it.status == "rejected":
            raise GlobalImportError(it.message, 422)
        ev_doc = save_raw(session, EVIDENCE_SOURCE, (evidence_name or "evidence")[:255], evidence)
        imp = _store(session, items, set(), kind="manual",
                     file_name=f"manual-{inst.symbol}-{gdate.isoformat()}.json", content=content,
                     sha=sha, preset="manual", provider=inst.provider, user=user, note=note,
                     evidence=((evidence_name or "evidence")[:255], ev_sha, ev_doc.id))
        import_id = imp.id
    return _summary(catalog, items, set(), [], "manual", sha, dry_run, import_id)


# --- revisions -------------------------------------------------------------------------

REVISION_FILTERS = ("pending", "accepted", "rejected")


def _old_value(session: Session, o: MktObs) -> float | None:
    if o.status == "current":  # an accepted revision: the value it replaced
        q = select(MktObs.value).where(MktObs.instrument_id == o.instrument_id,
                                       MktObs.assess_date == o.assess_date,
                                       MktObs.status == "superseded",
                                       MktObs.revision < o.revision).order_by(
            MktObs.revision.desc()).limit(1)
    else:
        q = select(MktObs.value).where(MktObs.instrument_id == o.instrument_id,
                                       MktObs.assess_date == o.assess_date,
                                       MktObs.status == "current").limit(1)
    return session.scalar(q)


def revision_dict(session: Session, catalog: Catalog, o: MktObs) -> dict:
    inst = catalog.instruments[o.instrument_id]
    old = _old_value(session, o)
    change = round((o.value - old) / old * 100, 2) if old else None
    return {"id": o.id, "series": catalog.series_of(inst).code,
            "instrument": {"id": inst.id, "provider": inst.provider, "symbol": inst.symbol,
                           "bate": inst.bate, "calc_type": inst.calc_type},
            "date": o.jdate, "gdate": o.assess_date.isoformat(), "old_value": old,
            "new_value": o.value, "change_pct": change, "corrected": bool(o.corrected),
            "import_id": o.import_id, "recorded_at": iso_utc(o.recorded_at),
            "status": {"current": "accepted"}.get(o.status, o.status), "revision": o.revision,
            "decided_by": o.decided_by}


def list_revisions(session: Session, status: str = "pending") -> list[dict]:
    db_status = {"accepted": "current"}.get(status, status)
    catalog = Catalog.load(session)
    rows = session.scalars(select(MktObs).where(MktObs.status == db_status, MktObs.revision > 0)
                           .order_by(MktObs.recorded_at.desc(), MktObs.id.desc()))
    return [revision_dict(session, catalog, o) for o in rows]


def decide_revision(session: Session, obs_id: int, accept: bool, user: str) -> dict:
    o = session.get(MktObs, obs_id)
    if o is None:
        raise GlobalImportError("بازبینی‌ای با این شناسه نیست.", 404)
    if o.status != "pending":
        raise GlobalImportError(f"دربارهٔ این بازبینی قبلاً تصمیم گرفته شده است (وضعیت: "
                                f"{STATUS_FA.get(o.status, o.status)}).", 409)
    now = clock.now()
    if accept:
        for r in session.scalars(select(MktObs).where(MktObs.instrument_id == o.instrument_id,
                                                      MktObs.assess_date == o.assess_date,
                                                      MktObs.status == "current")):
            r.status = "superseded"
        o.status = "current"
    else:
        o.status = "rejected"
    o.decided_by, o.decided_at = user, now
    session.flush()
    return revision_dict(session, Catalog.load(session), o)
