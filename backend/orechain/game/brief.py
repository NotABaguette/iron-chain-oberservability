"""The 60-second brief: 5–7 cards for the day, from data as of that day.

Cards, in order (at most 7; when there are more, the later opportunity cards and the fact
give way first). The same for everyone on a day; the app adds its own ``recap`` card (the
player's results) if it wants one:

- ``warning``: the sources behind the game (IME, dollar, Codal) that are stale or empty.
- ``mood``: how many IME products got dearer, cheaper or stayed flat (±1%) over the 7 days
  to the last trade day vs the 7 days before (volume-weighted benchmark trades).
- ``mover``: the biggest of those moves (at least 1,000 t traded in each window).
- ``opportunity``: the top item of each opportunity family (fresh sources only).
- ``fx``: the free dollar's latest close and its change over a week.
- ``fact``: one fact about the chain (a ratio vs its official band, a link's margin, a
  company's sales), the same for everyone on a day.
"""
from __future__ import annotations

import hashlib
import random
from datetime import date, timedelta

from orechain.core import fa
from orechain.core.jalali import format_jdate, to_gregorian
from orechain.game import market, templates
from orechain.metrics.common import prev_ym

MAX_CARDS = 7
MOOD_FLAT_PCT = 1.0
MOVER_MIN_TONS = 1000.0
GAME_SOURCES = ("ime", "fx", "codal")
UP_DIRECTIONS = ("expensive", "improving", "premium", "growth")


def card(kind: str, cid: str, title: str, line: str, **kw) -> dict:
    return {"id": cid, "kind": kind, "title_fa": title, "line_fa": line,
            "value": kw.get("value"), "unit": kw.get("unit"),
            "change_pct": None if kw.get("change_pct") is None else round(kw["change_pct"], 2),
            "tone": kw.get("tone", "neutral"), "spark": kw.get("spark"),
            "extra": kw.get("extra") or {}, "provenance": kw.get("provenance"),
            "opportunity_id": kw.get("opportunity_id")}


def stale_sources(mk: dict) -> list[str]:
    return [s for s in GAME_SOURCES if mk["status"].get(s, {}).get("status") != "ok"]


def _warning(mk: dict, day: str) -> dict | None:
    bad = stale_sources(mk)
    if not bad:
        return None
    st = {s: mk["status"].get(s, {"status": "empty", "name_fa": s, "days": None,
                                    "last_date": None}) for s in bad}
    parts = []
    for s in bad:
        if st[s]["status"] == "empty" or not st[s]["last_date"]:
            parts.append(f"از {st[s]['name_fa']} داده‌ای نیست")
        elif s == "codal":
            parts.append(f"کدال تا {fa.month_name(st[s]['last_date'][:7])}")
        else:
            parts.append(f"{st[s]['name_fa']} {fa.num(max(st[s]['days'] or 0, 0))} روز پیش")
    line = "آخرین داده: " + "، ".join(parts) + "؛ کارت‌ها و سؤال‌های آن کمتر است."
    return card("warning", f"warning:{day}", "داده به‌روز نیست", line, tone="warn",
                extra={"sources": [{"source": s, "status": st[s]["status"],
                                    "last_date": st[s]["last_date"], "days": st[s]["days"]}
                                   for s in bad]})


def _week_moves(mk: dict) -> tuple[date, list[tuple[str, float, float, float]]] | None:
    """(last trade day, [(product, change %, price now, tons now)])."""
    last = max((rows[-1][0] for rows in mk["daily"].values() if rows), default=None)
    if last is None:
        return None
    now_from, prev_from = last - timedelta(days=6), last - timedelta(days=13)
    out = []
    for p in mk["daily"]:
        a = market.window_avg(mk, p, now_from, last)
        b = market.window_avg(mk, p, prev_from, now_from - timedelta(days=1))
        if a and b and b[0]:
            out.append((p, (a[0] / b[0] - 1) * 100, a[0], min(a[1], b[1])))
    return last, out


def _mood(mk: dict, day: str, moves) -> dict | None:
    if not moves or not moves[1]:
        return None
    last, rows = moves
    up = sum(1 for r in rows if r[1] > MOOD_FLAT_PCT)
    down = sum(1 for r in rows if r[1] < -MOOD_FLAT_PCT)
    flat = len(rows) - up - down
    bits = [f"{fa.digits(up)} کالا گران‌تر", f"{fa.digits(down)} ارزان‌تر"]
    if flat:
        bits.append(f"{fa.digits(flat)} بی‌تغییر")
    line = f"هفته منتهی به {fa.day_name(format_jdate(last))}: " + "، ".join(bits) + "."
    tone = "up" if up > down else "down" if down > up else "neutral"
    return card("mood", f"mood:{day}", "حال بازار بورس کالا", line, tone=tone,
                extra={"up": up, "down": down, "flat": flat,
                       "from": format_jdate(last - timedelta(days=6)),
                       "to": format_jdate(last)})


def _mover(mk: dict, day: str, moves) -> dict | None:
    if not moves:
        return None
    last, rows = moves
    rows = [r for r in rows if r[3] >= MOVER_MIN_TONS]
    if not rows:
        return None
    p, ch, price, _ = max(rows, key=lambda r: (abs(r[1]), r[0]))
    name = mk["names"].get(p, p)
    word = "گران‌تر" if ch > 0 else "ارزان‌تر"
    line = f"{name} در یک هفته {fa.pct(abs(ch), 1)} {word} شد؛ میانگین {fa.toman_kg(price)}."
    days = mk["daily"][p][-30:]
    return card("mover", f"mover:{day}", "بیشترین تغییر هفته", line, value=round(price),
                unit="rial_per_ton", change_pct=ch, tone="up" if ch > 0 else "down",
                spark={"x": [r[1] for r in days], "data": [round(r[2]) for r in days],
                       "unit": "rial_per_ton"},
                extra={"product": p},
                provenance={"kind": "price", "product": p, "source": "ime",
                            "day": days[-1][1]},
                opportunity_id=market.opportunity_for(mk, product=p))


def _opportunity_cards(mk: dict) -> list[dict]:
    out, seen = [], set()
    for it in mk["opportunities"]:
        if it["family"] in seen:
            continue
        seen.add(it["family"])
        metric = it["metrics"][0] if it["metrics"] else {}
        out.append(card("opportunity", f"opportunity:{it['id']}", it["title_fa"],
                        it["summary_fa"], value=metric.get("value"), unit=metric.get("unit"),
                        tone="up" if it["direction"] in UP_DIRECTIONS else "down",
                        spark=it.get("spark"),
                        extra={"family": it["family"], "score": it["score"],
                               "direction": it["direction"]},
                        provenance=it["provenance"][0] if it["provenance"] else None,
                        opportunity_id=it["id"]))
    return out


def _fx(mk: dict, day: str) -> dict | None:
    today = to_gregorian(day)
    rows = [r for r in mk["fx"].get("free", []) if r[0] <= today]
    if not rows:
        return None
    g, jd, close = rows[-1]
    before = market.fx_close_on_or_before(mk, g - timedelta(days=7), "free")
    ch = (close / before[2] - 1) * 100 if before else None
    line = f"دلار آزاد {fa.toman(close)}"
    if ch is not None:
        line += f"؛ {fa.pct(ch, 1, sign=True)} در یک هفته"
    nima = market.fx_close_on_or_before(mk, g, "nima", max_back=7)
    extra = {"day": jd}
    if nima:
        gap = (close / nima[2] - 1) * 100
        line += f"؛ {fa.pct(gap)} بالاتر از نیما"
        extra.update(nima=round(nima[2]), gap_pct=round(gap, 2))
    tone = "neutral" if ch is None or abs(ch) < 0.3 else "up" if ch > 0 else "down"
    days = rows[-30:]
    return card("fx", f"fx:{day}", "دلار", line + ".", value=round(close), unit="rial",
                change_pct=ch, tone=tone,
                spark={"x": [r[1] for r in days], "data": [round(r[2]) for r in days],
                       "unit": "rial"},
                extra=extra, provenance={"kind": "fx", "fx": "free", "day": jd})


def _facts(mk: dict) -> list[dict]:
    m = mk["upto"]
    out = []
    for row in templates.band_rows(mk, m):
        b = row["band"]
        ref = "شمش" if b["ref_product"] == "billet" else mk["names"].get(b["ref_product"], "")
        if b["max_pct"] is not None and row["value"] > b["max_pct"]:
            tail = f"بالاتر از سقف رسمی {fa.pct(b['max_pct'], 1)}"
        elif b["min_pct"] is not None and row["value"] < b["min_pct"]:
            tail = f"پایین‌تر از کف رسمی {fa.pct(b['min_pct'], 1)}"
        else:
            tail = "داخل دامنه نسبت رسمی"
        name = mk["names"].get(row["product"], row["product"])
        prov = ({"kind": "ratio", "product": row["product"], "ref": mk["ref_code"],
                 "source": "ime", "ym": m} if b["ref_product"] == "billet" else
                {"kind": "ratio", "product": row["product"], "b": b["ref_product"],
                 "source": "ime", "ym": m})
        out.append({"line": f"قیمت {name} در {fa.month_name(m)} {fa.pct(row['value'], 1)} "
                            f"قیمت {ref} بود؛ {tail}.",
                    "value": round(row["value"] / 100, 4), "unit": "ratio", "provenance": prov,
                    "subject": row["product"]})
    for lk in mk["links"]:
        v = mk["shares"].get(lk["code"], {}).get(m)
        if v is None:
            continue
        out.append({"line": f"در {fa.month_name(m)} حاشیه {lk['name_fa']} "
                            f"{fa.pct(v, 1)} قیمت {mk['names'].get(lk['output'], '')} بود.",
                    "value": round(v, 2), "unit": "pct",
                    "provenance": {"kind": "margin", "link": lk["code"], "method": "norm",
                                   "source": "ime", "ym": m},
                    "subject": lk["code"]})
    for comp in mk["companies"]:
        months = [ym for k, s in comp["series"].items() if k[1] == "domestic" for ym in s]
        cm = max(months, default=None)
        if cm is None or cm < prev_ym(m, 3):
            continue
        rows = [(k, s[cm]) for k, s in comp["series"].items()
                if k[1] == "domestic" and cm in s and s[cm].get("qty")]
        if not rows:
            continue
        (prod, _), e = max(rows, key=lambda r: r[1]["qty"])
        out.append({"line": f"{comp['name_fa']} در {fa.month_name(cm)} {fa.tons(e['qty'])} "
                            f"{mk['names'].get(prod, prod)} در داخل فروخت.",
                    "value": round(e["qty"]), "unit": "ton",
                    "provenance": {"kind": "codal", "ticker": comp["ticker"], "ym": cm,
                                   "product": prod},
                    "subject": comp["ticker"]})
    return out


def _fact(mk: dict, day: str) -> dict | None:
    facts = _facts(mk)
    if not facts:
        return None
    seed = int(hashlib.sha256(f"fact|{day}".encode()).hexdigest()[:12], 16)
    f = facts[random.Random(seed).randrange(len(facts))]
    return card("fact", f"fact:{day}", "یک نکته از زنجیره", f["line"], value=f["value"],
                unit=f["unit"], provenance=f["provenance"], extra={"subject": f["subject"]})


def cards(mk: dict, day: str) -> list[dict]:
    moves = _week_moves(mk)
    opp = _opportunity_cards(mk)
    # (priority, card) in display order; lower priority numbers are kept first
    cand = [(0, _warning(mk, day)), (1, _mood(mk, day, moves)), (2, _mover(mk, day, moves))]
    cand += [(3 if i == 0 else 4 + i, c) for i, c in enumerate(opp)]
    cand += [(4, _fx(mk, day)), (7, _fact(mk, day))]
    cand = [(pr, i, c) for i, (pr, c) in enumerate(cand) if c is not None]
    keep = sorted(cand, key=lambda t: (t[0], t[1]))[:MAX_CARDS]
    return [c for _, _, c in sorted(keep, key=lambda t: t[1])]


def opportunity_ids(cs: list[dict]) -> list[str]:
    return [c["opportunity_id"] for c in cs if c["kind"] == "opportunity" and c["opportunity_id"]]
