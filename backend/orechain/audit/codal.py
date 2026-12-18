"""Codal checks: printed vs computed rate, company identity, amendments, letter backlog.

- ``rate``: for every resolved ``company_month`` row with a one-month column, the rate the
  report prints (``codal_fact``, read with the resolver's own ``_load_letter`` and unit
  conversion) against ``company_month.rate`` (amount × 10⁶ ÷ tonnage). They agree when
  the difference is at most ``RATE_TOL_RIAL`` (1 rial) or ``RATE_TOL_REL`` (one part per
  million, for rates converted from a thousand-ton unit). warn on any mismatch. Rows
  without a printed one-month rate (year-to-date derived, merged rows, no sales) are
  counted, not judged.
- ``identity``: company name and symbol printed on the newest stored report pages
  (``ctl00_txbCompanyName`` / ``ctl00_txbSymbol``, up to ``IDENTITY_PAGES`` per ticker)
  against ``seeds/companies.yaml``: ``confirmed`` (same name after normalisation, or one
  contains the other), ``mismatch`` (another name or symbol), ``unknown`` (no page
  fetched yet). fail on a mismatch, warn on an unknown.
- ``amendments``: for every company-month with more than one one-month letter, whether
  the rows in use come from the latest letter (the canonical one). warn when an older
  version is in use or none is; months whose letters are all deferred (before Codal's
  data-bearing format) are counted, not judged.
- ``letters``: per ticker, letters and months queued for fetching, failed, needing review
  and deferred. warn while any is queued, failed or needs review.
"""
from __future__ import annotations

import html
import re
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from orechain.audit.base import fmt, result
from orechain.core.config import get_settings
from orechain.core.rawstore import load_raw
from orechain.core.textnorm import normalize_fa
from orechain.models import CodalLetter, Company, CompanyMonth, RawDocument
from orechain.parsers.codal.resolve import _load_letter, unit_factor

SOURCE = "codal"
RATE_TOL_RIAL = 1.0
RATE_TOL_REL = 1e-6
IDENTITY_PAGES = 3

_NAME_RE = re.compile(r'id="ctl00_txbCompanyName"[^>]*>(.*?)</span>', re.S)
_SYMBOL_RE = re.compile(r'id="ctl00_txbSymbol"[^>]*>(.*?)</span>', re.S)
_TAG_RE = re.compile(r"<[^>]+>")
_NOISE = ("شرکت", "سهامی عام", "سهامی خاص", "سهامی", "(", ")", "«", "»", "-", "،", ".")


# --- identity -------------------------------------------------------------------------

def _text(fragment: str) -> str:
    return normalize_fa(html.unescape(_TAG_RE.sub(" ", fragment)))


def page_identity(page: str) -> tuple[str | None, str | None]:
    """(company name, symbol) printed on a Codal report page, or None where absent."""
    m, s = _NAME_RE.search(page), _SYMBOL_RE.search(page)
    name = _text(m.group(1)) if m else ""
    sym = _text(s.group(1)) if s else ""
    return name or None, sym or None


def _key(name: str | None) -> str:
    t = normalize_fa(name)
    for w in _NOISE:
        t = t.replace(w, " ")
    return "".join(t.split())


def names_match(seed: str | None, codal: str | None) -> bool:
    a, b = _key(seed), _key(codal)
    return bool(a and b) and (a == b or a in b or b in a)


@lru_cache(maxsize=4)
def _seed_companies(path: str, mtime: float) -> dict[str, dict]:
    doc = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return {normalize_fa(c["ticker"]): c for c in doc.get("companies") or [] if c.get("ticker")}


def seed_companies() -> dict[str, dict]:
    """ticker → entry of ``seeds/companies.yaml`` (empty when the file is missing)."""
    p = get_settings().seeds_dir / "companies.yaml"
    if not p.is_file():
        return {}
    return dict(_seed_companies(str(p), p.stat().st_mtime))


def _pages(session: Session, company_id: int, limit: int) -> list[tuple[CodalLetter, str]]:
    q = (select(CodalLetter, RawDocument).join(RawDocument,
                                                RawDocument.id == CodalLetter.raw_document_id)
         .where(CodalLetter.company_id == company_id)
         .order_by(CodalLetter.publish_dt.desc(), CodalLetter.tracing_no.desc()).limit(limit))
    out = []
    for letter, doc in session.execute(q):
        try:
            out.append((letter, load_raw(doc).decode("utf-8", errors="replace")))
        except OSError:
            continue
    return out


def company_identity(session: Session, pages: int = 1) -> list[dict]:
    """Per ticker (seeds first, then other companies in the database)::

        {ticker, seed_name, db_name, codal_name, codal_symbol, identity, tracing_no,
         pages, names}
    """
    seeds = seed_companies()
    comps = {normalize_fa(c.ticker): c for c in session.scalars(select(Company).order_by(Company.id))}
    tickers = list(seeds) + [t for t in comps if t not in seeds]
    out = []
    for t in tickers:
        seed = seeds.get(t, {})
        c = comps.get(t)
        seed_name = seed.get("name_fa") or (c.name_fa if c else None)
        found = _pages(session, c.id, pages) if c is not None else []
        names, symbols = Counter(), Counter()
        first_tracing = None
        for letter, page in found:
            n, s = page_identity(page)
            if n:
                names[n] += 1
                first_tracing = first_tracing or letter.tracing_no
            if s:
                symbols[s] += 1
        codal_name = names.most_common(1)[0][0] if names else None
        codal_symbol = symbols.most_common(1)[0][0] if symbols else None
        if codal_name is None:
            identity = "unknown"
        elif (all(names_match(seed_name, n) for n in names)
              and all(normalize_fa(s) == t for s in symbols)):
            identity = "confirmed"
        else:
            identity = "mismatch"
        out.append({"ticker": t, "seed_name": seed_name,
                    "db_name": c.name_fa if c is not None else None,
                    "codal_name": codal_name, "codal_symbol": codal_symbol,
                    "identity": identity, "tracing_no": first_tracing, "pages": len(found),
                    "names": dict(names)})
    return out


def check_identity(session: Session) -> dict:
    rows = company_identity(session, IDENTITY_PAGES)
    counts = Counter(r["identity"] for r in rows)
    counts = {"tickers": len(rows), "confirmed": counts["confirmed"],
              "mismatch": counts["mismatch"], "unknown": counts["unknown"]}
    samples = [{k: r[k] for k in ("ticker", "seed_name", "codal_name", "codal_symbol",
                                  "identity", "tracing_no", "pages")} for r in rows]
    params = {"pages_per_ticker": IDENTITY_PAGES, "seed_file": "seeds/companies.yaml"}
    mism = [r["ticker"] for r in rows if r["identity"] == "mismatch"]
    unk = [r["ticker"] for r in rows if r["identity"] == "unknown"]
    parts = [f"{counts['confirmed']} نماد از {counts['tickers']} با نام ثبت‌شده در کدال تأیید شد"]
    if mism:
        parts.append("نام یا نماد این شرکت‌ها با فهرست شرکت‌ها نمی‌خواند: " + "، ".join(mism))
    if unk:
        parts.append("هنوز گزارشی از این نمادها گرفته نشده و نامشان تأیید نشده است: "
                     + "، ".join(unk))
    status = "fail" if mism else ("warn" if unk else "ok")
    return result(SOURCE, "identity", status, "؛ ".join(parts) + ".", counts, samples, params)


# --- rate -----------------------------------------------------------------------------

def rate_rows(session: Session) -> tuple[list[dict], Counter]:
    """Printed vs computed rate per resolved row with a printed one-month rate."""
    tickers = {c.id: c.ticker for c in session.scalars(select(Company))}
    cache: dict[int, object] = {}
    stats: Counter = Counter(rows=0, compared=0, no_printed_rate=0)
    out = []
    for r in session.scalars(select(CompanyMonth).order_by(CompanyMonth.jyear, CompanyMonth.jmonth,
                                                           CompanyMonth.id)):
        stats["rows"] += 1
        printed = None
        if r.letter_id is not None and r.derivation == "month_column":
            if r.letter_id not in cache:
                letter = session.get(CodalLetter, r.letter_id)
                cache[r.letter_id] = _load_letter(session, letter) if letter else None
            ld = cache[r.letter_id]
            rv = ld.sales.get((r.market, r.raw_name)) if ld is not None else None
            if rv is not None and rv.merged <= 1:
                printed = rv.get("month", "rate")
                factor = unit_factor(rv.unit)
                if printed and factor and factor != 1.0:
                    printed = printed / factor
        if not printed or r.rate is None:
            stats["no_printed_rate"] += 1
            continue
        stats["compared"] += 1
        diff = r.rate - printed
        out.append({"ticker": tickers.get(r.company_id), "ym": f"{r.jyear:04d}/{r.jmonth:02d}",
                    "raw_name": r.raw_name, "market": r.market, "computed": round(r.rate, 2),
                    "printed": printed, "diff": round(diff, 2),
                    "ok": abs(diff) <= RATE_TOL_RIAL or abs(diff) <= RATE_TOL_REL * abs(printed),
                    "tracing_no": r.letter_id, "check_note": r.check_note})
    return out, stats


def check_rate(session: Session) -> dict:
    params = {"tolerance_rial": RATE_TOL_RIAL, "tolerance_rel": RATE_TOL_REL}
    rows, stats = rate_rows(session)
    bad = [r for r in rows if not r["ok"]]
    max_diff = max((abs(r["diff"]) for r in rows), default=0.0)
    counts = {**dict(stats), "within_tolerance": len(rows) - len(bad), "mismatch": len(bad),
              "max_abs_diff_rial": round(max_diff, 2)}
    samples = [{k: v for k, v in r.items() if k != "ok"}
               for r in sorted(bad, key=lambda r: -abs(r["diff"]))]
    if not stats["rows"]:
        return result(SOURCE, "rate", "ok", "هنوز ردیفی از کدال پردازش نشده است.", counts,
                      params=params)
    if bad:
        return result(SOURCE, "rate", "warn",
                      f"در {len(bad)} ردیف از {stats['compared']} ردیف، نرخ چاپ‌شده در گزارش با "
                      f"مبلغ ÷ مقدار بیش از {RATE_TOL_RIAL:g} ریال فرق دارد.", counts, samples,
                      params)
    return result(SOURCE, "rate", "ok",
                  f"در هر {stats['compared']} ردیفی که گزارش نرخ یک‌ماهه دارد، نرخ چاپ‌شده با مبلغ ÷ "
                  f"مقدار حداکثر {fmt(max_diff, 2)} ریال فرق دارد (مجاز: {RATE_TOL_RIAL:g} ریال). "
                  f"{stats['no_printed_rate']} ردیف نرخ یک‌ماههٔ چاپ‌شده ندارد.",
                  counts, samples, params)


# --- amendments -----------------------------------------------------------------------

def amendment_groups(session: Session) -> list[dict]:
    """Company-months with more than one one-month letter, and which one is applied."""
    tickers = {c.id: c.ticker for c in session.scalars(select(Company))}
    groups: dict[tuple, list[CodalLetter]] = defaultdict(list)
    for lt in session.scalars(select(CodalLetter).where(CodalLetter.period_months == 1,
                                                        CodalLetter.jyear.is_not(None))):
        groups[(lt.company_id, lt.jyear, lt.jmonth)].append(lt)
    applied: dict[tuple, set] = defaultdict(set)
    for cid, y, m, lid in session.execute(select(CompanyMonth.company_id, CompanyMonth.jyear,
                                                 CompanyMonth.jmonth, CompanyMonth.letter_id)):
        if lid is not None:
            applied[(cid, y, m)].add(lid)
    out = []
    for key, letters in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2])):
        if len(letters) < 2:
            continue
        letters.sort(key=lambda lt: (lt.publish_dt or "", lt.tracing_no))
        canonical = [lt for lt in letters if lt.superseded_by is None] or letters[-1:]
        latest = canonical[-1]
        used = sorted(applied.get(key, ()))
        if used == [latest.tracing_no]:
            state = "latest"
        elif used:
            state = "older"
        elif all(lt.parse_status == "deferred" for lt in letters):
            state = "deferred"  # before Codal's data-bearing format: not parsed on purpose
        else:
            state = "none"
        out.append({"ticker": tickers.get(key[0]), "ym": f"{key[1]:04d}/{key[2]:02d}",
                    "letters": len(letters),
                    "amendments": sum(1 for lt in letters if lt.is_amendment),
                    "latest_tracing_no": latest.tracing_no, "latest_status": latest.parse_status,
                    "latest_publish_dt": latest.publish_dt, "applied_tracing_no": used[0] if used else None,
                    "applied": state})
    return out


def check_amendments(session: Session) -> dict:
    rows = amendment_groups(session)
    c = Counter(r["applied"] for r in rows)
    counts = {"months_with_versions": len(rows),
              "amendment_letters": sum(r["amendments"] for r in rows),
              "latest_applied": c["latest"], "older_applied": c["older"],
              "none_applied": c["none"], "deferred": c["deferred"]}
    samples = [r for r in rows if r["applied"] in ("older", "none")]
    samples.sort(key=lambda r: r["ym"], reverse=True)
    if len(rows) == c["deferred"]:
        return result(SOURCE, "amendments", "ok", "ماهی با بیش از یک نسخهٔ خواندنی گزارش نیست.",
                      counts)
    if c["older"] or c["none"]:
        months = "، ".join(f"{r['ticker']} {r['ym']}" for r in samples[:8])
        return result(SOURCE, "amendments", "warn",
                      f"در {c['older']} ماه نسخهٔ قدیمی‌تر گزارش به کار رفته چون اصلاحیهٔ آخر هنوز "
                      f"گرفته یا خوانده نشده است، و {c['none']} ماه هیچ نسخهٔ خوانده‌شده‌ای ندارد "
                      f"({months}).", counts, samples)
    return result(SOURCE, "amendments", "ok",
                  f"در هر {len(rows) - c['deferred']} ماهی که اصلاحیه دارد، آخرین نسخه به کار رفته است.",
                  counts, samples)


# --- letters --------------------------------------------------------------------------

def letter_backlog(session: Session) -> list[dict]:
    """Per company: letter counts by state and months by state."""
    comps = list(session.scalars(select(Company).order_by(Company.id)))
    resolved: dict[int, set] = defaultdict(set)
    for cid, y, m in session.execute(select(CompanyMonth.company_id, CompanyMonth.jyear,
                                            CompanyMonth.jmonth).distinct()):
        resolved[cid].add((y, m))
    per: dict[int, list[CodalLetter]] = defaultdict(list)
    for lt in session.scalars(select(CodalLetter)):
        per[lt.company_id].append(lt)
    out = []
    for c in comps:
        letters = per.get(c.id, [])
        lc = Counter()
        months: dict[tuple, set] = defaultdict(set)
        for lt in letters:
            if lt.raw_document_id is None and lt.parse_status != "deferred" and lt.url:
                state = "queued"
            elif lt.parse_status in ("failed", "needs_review", "deferred", "pending", "parsed"):
                state = lt.parse_status
            else:
                state = "other"
            lc[state] += 1
            if lt.period_months == 1 and lt.jyear:
                months[(lt.jyear, lt.jmonth)].add(state)
        mc = Counter()
        for ym, states in months.items():
            if ym in resolved[c.id]:
                mc["resolved"] += 1
                if "needs_review" in states:
                    mc["needs_review"] += 1
                continue
            for state in ("queued", "failed", "needs_review", "pending", "deferred"):
                if state in states:
                    mc[state] += 1
                    break
        out.append({"ticker": c.ticker, "name_fa": c.name_fa, "tracked": bool(c.tracked),
                    "letters": len(letters),
                    "letters_by_status": {k: lc[k] for k in sorted(lc)},
                    "months_known": len(months), "months_resolved": mc["resolved"],
                    "months_queued": mc["queued"], "months_failed": mc["failed"],
                    "months_needs_review": mc["needs_review"], "months_pending": mc["pending"],
                    "months_deferred": mc["deferred"]})
    return out


def check_letters(session: Session) -> dict:
    rows = letter_backlog(session)
    tot = Counter()
    for r in rows:
        for k in ("letters", "months_known", "months_resolved", "months_queued",
                  "months_failed", "months_needs_review", "months_deferred"):
            tot[k] += r[k]
    counts = {"tickers": len(rows), **dict(tot),
              "tickers_without_letters": sum(1 for r in rows if not r["letters"])}
    open_ = tot["months_queued"] + tot["months_failed"] + tot["months_needs_review"]
    no_letters = [r["ticker"] for r in rows if not r["letters"] and r["tracked"]]
    parts = [f"{tot['months_resolved']} ماه از {tot['months_known']} ماهِ دارای نامه پردازش شده است"]
    if open_:
        parts.append(f"{tot['months_queued']} ماه در صف گرفتن، {tot['months_failed']} ماه خطای "
                     f"خواندن و {tot['months_needs_review']} ماه نیازمند بازبینی است")
    if tot["months_deferred"]:
        parts.append(f"{tot['months_deferred']} ماه (پیش از قالب داده‌دار کدال) کنار گذاشته شده است")
    if no_letters:
        parts.append("برای این نمادها هنوز نامه‌ای جست‌وجو نشده است: " + "، ".join(no_letters))
    status = "warn" if open_ or no_letters else "ok"
    return result(SOURCE, "letters", status, "؛ ".join(parts) + ".", counts, rows)


__all__ = ["check_rate", "check_identity", "check_amendments", "check_letters",
           "company_identity", "page_identity", "names_match", "seed_companies",
           "rate_rows", "amendment_groups", "letter_backlog"]
