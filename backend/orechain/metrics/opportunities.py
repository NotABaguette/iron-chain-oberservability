"""Opportunities ("deals") for the phone app, web and MCP: ``GET /api/opportunities``.

Everything is computed as of the Tehran day of ``clock.now()``: month ``upto`` is the last
complete Jalali month; months after it are never used. Prices are IME benchmark monthly
prices (``prices.monthly_prices(ime)``), the reference billet is Khuzestan Steel's Codal
domestic rate (``codal_domestic``), spreads come from ``margins.link_months(ime)``.

Freshness (``freshness.THRESHOLD_DAYS``, relative to the clock) gates every family: a stale
or empty source yields a ``warnings`` entry and none of its signals.

- IME stale/empty: no ``cheap_vs_chain`` or ``margin_swing`` items, no company rate items.
- Codal stale/empty: no ``company`` items; ratios use the IME billet price as the reference.

Families and scores (0–100, rounded; items sorted by score, ties by id):

``cheap_vs_chain`` (subject: product), month m = latest month ≤ upto (at most one month
older) with both the product's price and the reference:
  r = price ÷ reference billet; p = percentile rank of r in the product's own history
  before m (at least ``MIN_HISTORY`` = 24 months, else no ratio signal), where
  rank(v) = 100 × (#{h < v} + ½·#{h = v}) ÷ n.
  q = percentile of the product's link spread share s = (P_out − Σ tons × P_in) ÷ P_out
  (the link whose output is the product), same rule, same month.
  band: the official band in force in m (vs the reference billet, or vs IME rebar for bands
  set against rebar); d = percentage points outside it (0 inside).
  P = p (q when there is no ratio signal); direction ``cheap`` when P < 50.
  score = min(100, 1.7·|P − 50| + B + C) with B = min(15, 5 + d) when the price is outside
  the band on the side of the direction (above the cap and expensive, below the floor and
  cheap), C = 5 when q agrees with p (q ≤ 30 cheap, q ≥ 70 expensive).
  Listed when P ≤ 20, P ≥ 80, or the price is outside the band.

``margin_swing`` (subject: chain link), month m = latest month ≤ upto with a spread (at
most one month older); s = spread share in percent (inflation-neutral):
  Δ = s(m) − s(m−1) (consecutive months); z = (Δ − mean) ÷ sd of the link's earlier Δs
  (at least 24); flip = s changed sign; extreme = s(m) is the highest (lowest) of at least
  the previous 24 months with data, run = how many months back that goes (≤ 60).
  score = min(100, 65·min(|z|, 3.5)/3.5 + 15·flip + 20·min(run, 60)/60·extreme).
  Listed when |z| ≥ 1.5, a flip, or extreme. Direction ``improving`` when Δ > 0.

``company`` (subject: company; tracked companies with Codal rows), month m = the company's
latest month (at most two months before upto). Rows of one product and market are summed
(rate = Σ amount ÷ Σ tons):
  rate (domestic, products with an IME price in m): gap = (Codal rate ÷ IME price − 1)·100,
  z of gap against its own history (≥ 6 months, else 0), mom = rate change vs the previous
  month in %. score = min(100, 3·min(|gap|, 15) + 30·min(|z|, 2.5)/2.5 + 15·min(|mom|, 20)/20).
  Listed when |gap| ≥ 3. Direction ``discount`` (gap < 0) or ``premium``.
  volume (sales ≥ 1,000 t in m): yoy and mom changes of tons sold in %.
  score = min(100, 40·min(|yoy|, 100)/100 + 25·min(|mom|, 100)/100 + 15 when they agree).
  Listed when |yoy| ≥ 20 or |mom| ≥ 30. Direction ``growth`` / ``decline`` (sign of yoy,
  else of mom).
"""
from __future__ import annotations

import math
from datetime import date

from sqlalchemy.orm import Session

from orechain.core import clock
from orechain.core import fa
from orechain.metrics import freshness as m_fresh
from orechain.metrics.codal import company_view
from orechain.metrics.common import (band_in_force, cached, companies, current_ym, links,
                                     month_grid, official_ratios, prev_ym, product_maps)
from orechain.metrics.margins import link_months
from orechain.metrics.prices import monthly_prices, ref_billet

FAMILIES = ("cheap_vs_chain", "margin_swing", "company")
FAMILY_FA = {"cheap_vs_chain": "ارزان یا گران نسبت به زنجیره",
             "margin_swing": "چرخش حاشیه سود",
             "company": "فروش شرکت‌ها در کدال"}
DIRECTIONS = ("cheap", "expensive", "improving", "worsening", "discount", "premium",
              "growth", "decline")
MIN_HISTORY = 24
SPARK_MONTHS = 24
SOURCE = "ime"
REF = "codal_domestic"
METHOD = "norm"
DEFAULT_LIMIT = 20
MAX_LIMIT = 100

SHORT_FA = {"ore": "سنگ آهن", "concentrate": "کنسانتره", "pellet": "گندله",
            "dri": "آهن اسفنجی", "hbi": "آهن اسفنجی فشرده", "scrap": "قراضه",
            "billet": "شمش", "slab": "اسلب", "rebar": "میلگرد", "beam": "تیرآهن",
            "sections": "نبشی و ناودانی", "wire_rod": "مفتول", "hrc": "ورق گرم",
            "crc": "ورق سرد", "galvanized": "ورق گالوانیزه", "pipe": "لوله"}


def short_name(code: str, by_code: dict | None = None) -> str:
    if code in SHORT_FA:
        return SHORT_FA[code]
    return (by_code or {}).get(code, {}).get("name_fa", code)


# --- small statistics --------------------------------------------------------------------

def percentile(hist: list[float], v: float) -> float:
    n = len(hist)
    below = sum(1 for h in hist if h < v)
    equal = sum(1 for h in hist if h == v)
    return 100.0 * (below + 0.5 * equal) / n


def mean_sd(vals: list[float]) -> tuple[float, float]:
    n = len(vals)
    mu = sum(vals) / n
    var = sum((v - mu) ** 2 for v in vals) / (n - 1) if n > 1 else 0.0
    return mu, math.sqrt(var)


def r1(v: float | None, nd: int = 1) -> float | None:
    return None if v is None or (isinstance(v, float) and math.isnan(v)) else round(v, nd)


def _spark(series: dict[str, float], end: str, unit: str, scale: float = 1.0,
           nd: int = 4) -> dict | None:
    x = month_grid(prev_ym(end, SPARK_MONTHS - 1), end)
    data = [round(series[m] * scale, nd) if series.get(m) is not None else None for m in x]
    if sum(1 for d in data if d is not None) < 2:
        return None
    return {"x": x, "data": data, "unit": unit}


def _latest(series: dict[str, float], upto: str, oldest: str) -> str | None:
    ms = [m for m in series if oldest <= m <= upto and series[m] is not None]
    return max(ms) if ms else None


def _rp(v: float | None) -> str:
    """A ratio in prose: one decimal below 100%."""
    return fa.ratio_pct(v, 1 if v is not None and abs(v) < 1 else 0)


def _bucket(p: float) -> int:
    """Percentile → «in the cheapest k%» (5-point steps, at least 5)."""
    return max(5, int(math.ceil(p / 5.0)) * 5)


def _metric(key: str, label: str, value: float | None, unit: str) -> dict:
    return {"key": key, "label_fa": label, "value": value, "unit": unit}


# --- freshness ---------------------------------------------------------------------------

def source_status(session: Session, today: date) -> dict[str, dict]:
    """source → {status, last_date, days} as of ``today`` (Tehran)."""
    from orechain.core.jalali import to_gregorian
    out = {}
    for f in m_fresh.freshness(session, today):
        days = None
        if f["last_date"]:
            days = (today - to_gregorian(f["last_date"])).days
        out[f["source"]] = {"status": f["status"], "last_date": f["last_date"],
                            "days": days, "name_fa": f["name_fa"]}
    return out


def warning_text(source: str, st: dict) -> str:
    name = st["name_fa"]
    if st["status"] == "empty":
        if source == "codal":
            return "از کدال داده‌ای ثبت نشده؛ فرصت‌های شرکت‌ها حساب نشد."
        return f"از {name} داده‌ای ثبت نشده؛ فرصت‌های آن حساب نشد."
    days = fa.num(max(st["days"] or 0, 0))
    if source == "codal":
        return (f"آخرین گزارش کدال برای {fa.month_name(st['last_date'][:7])} است؛ فرصت‌های "
                "شرکت‌ها کنار گذاشته شد و نسبت‌ها با شمش بورس حساب شد.")
    if source == "fx":
        return f"دلار آزاد {days} روز است به‌روز نشده."
    return f"داده {name} {days} روز است به‌روز نشده؛ فرصت‌های آن کنار گذاشته شد."


# --- cheap_vs_chain ----------------------------------------------------------------------

def _link_share(session: Session, upto: str) -> dict[str, dict[str, float]]:
    """link code → {ym: spread ÷ output price} for months ≤ upto."""
    out = {}
    for code, rows in link_months(session, SOURCE).items():
        out[code] = {m: r["spread"] / r["pout"] for m, r in rows.items()
                     if m <= upto and r["pout"]}
    return out


def _cheap_vs_chain(session: Session, upto: str, ref: str) -> list[dict]:
    _, by_code = product_maps(session)
    prices = monthly_prices(session, SOURCE)
    refv = ref_billet(session, ref)
    bands = official_ratios(session)
    shares = _link_share(session, upto)
    link_by_output = {}
    for lk in links(session):
        link_by_output.setdefault(lk["output"], lk)
    rebar = prices.get("rebar", {})
    oldest = prev_ym(upto, 1)
    items = []
    for code in by_code:
        if code == "billet" and ref == "ime_billet":
            continue
        series = prices.get(code, {})
        ratio = {m: v / refv[m] for m, v in series.items() if m <= upto and refv.get(m)}
        lk = link_by_output.get(code)
        share = shares.get(lk["code"], {}) if lk else {}
        m = _latest(ratio, upto, oldest)
        p = q = None
        hist: list[float] = []
        if m is not None:
            hist = [v for k, v in ratio.items() if k < m]
            if len(hist) >= MIN_HISTORY:
                p = percentile(hist, ratio[m])
        if m is None:
            m = _latest(share, upto, oldest)
        if m is None:
            continue
        if m in share:
            sh = [v for k, v in share.items() if k < m]
            if len(sh) >= MIN_HISTORY:
                q = percentile(sh, share[m])
        primary = p if p is not None else q
        # official band
        band = band_in_force(bands, code, m)
        band_val = None
        dist = 0.0
        side = None
        if band:
            if band["ref_product"] == "billet" and m in ratio:
                band_val = ratio[m] * 100
            elif band["ref_product"] == "rebar" and m in series and rebar.get(m):
                band_val = series[m] / rebar[m] * 100
            if band_val is not None:
                if band["max_pct"] is not None and band_val > band["max_pct"]:
                    dist, side = band_val - band["max_pct"], "above"
                elif band["min_pct"] is not None and band_val < band["min_pct"]:
                    dist, side = band["min_pct"] - band_val, "below"
        if primary is None and side is None:
            continue
        if primary is None:
            direction = "expensive" if side == "above" else "cheap"
            e = 0.0
        else:
            direction = "cheap" if primary < 50 else "expensive"
            e = 1.7 * abs(primary - 50)
        b = 0.0
        if (side == "above" and direction == "expensive") or \
                (side == "below" and direction == "cheap"):
            b = min(15.0, 5.0 + dist)
        c = 0.0
        if p is not None and q is not None and \
                ((direction == "cheap" and q <= 30) or (direction == "expensive" and q >= 70)):
            c = 5.0
        notable = primary is not None and (primary <= 20 or primary >= 80)
        if not notable and side is None:
            continue
        score = int(round(min(100.0, e + b + c)))
        items.append(_cvc_item(code, by_code, m, ref, ratio, p, q, share, lk, band,
                               band_val, side, direction, score, primary if notable else None))
    return items


def _cvc_item(code, by_code, m, ref, ratio, p, q, share, lk, band, band_val, side,
              direction, score, primary) -> dict:
    """``primary`` is the percentile behind the item, None for a band-only item."""
    name = short_name(code, by_code)
    ref_fa = "نرخ کدال فولاد خوزستان" if code == "billet" else "شمش"
    if code == "billet":
        name = "شمش بورس"
    cheap = direction == "cheap"
    word = "ارزان‌ترین" if cheap else "گران‌ترین"
    metrics = []
    recent = [ratio[k] for k in month_grid(prev_ym(m, 24), prev_ym(m)) if k in ratio]
    mean2 = sum(recent) / len(recent) if recent else None
    if primary is not None and p is not None:
        tail = p if cheap else 100 - p
        title = (f"{name} نسبت به {ref_fa} در {word} سطح تاریخ خود است" if tail == 0 else
                 f"{name} نسبت به {ref_fa} در {word} {fa.digits(_bucket(tail))}٪ تاریخ خود است")
    elif primary is not None:
        inp = short_name(lk["inputs"][0]["product"], by_code) if lk else ""
        tail = primary if cheap else 100 - primary
        title = (f"{name} نسبت به ورودی‌اش ({inp}) در {word} سطح تاریخ خود است" if tail == 0
                 else f"{name} نسبت به ورودی‌اش ({inp}) در {word} "
                      f"{fa.digits(_bucket(tail))}٪ تاریخ خود است")
    else:
        where = "بالاتر از سقف" if side == "above" else "پایین‌تر از کف"
        title = f"{name} {where} نسبت رسمی است"
    parts = []
    if m in ratio:
        parts.append(f"نسبت {name} به {ref_fa} {_rp(ratio[m])} است")
        metrics.append(_metric("ratio", f"نسبت به {ref_fa}", r1(ratio[m], 4), "ratio"))
    if p is not None:
        metrics.append(_metric("percentile", "صدک تاریخی", r1(p, 0), "percentile"))
    if mean2 is not None and m in ratio:
        parts.append(f"میانگین ۲ سال {_rp(mean2)}")
        metrics.append(_metric("mean_2y", "میانگین ۲ سال", r1(mean2, 4), "ratio"))
    if band and band_val is not None:
        lim = band["max_pct"] if side == "above" or band["min_pct"] is None else band["min_pct"]
        if side == "above":
            parts.append(f"سقف رسمی {fa.pct(band['max_pct'], 1)}")
        elif side == "below":
            parts.append(f"کف رسمی {fa.pct(band['min_pct'], 1)}")
        metrics.append(_metric("official_gap", "فاصله از نسبت رسمی (واحد درصد)",
                               r1((band_val - lim) if side else 0.0, 1), "pct"))
    if m in share:
        metrics.append(_metric("spread_share", f"اسپرد {lk['name_fa']}", r1(share[m] * 100, 1),
                               "pct"))
        if not parts:
            parts.append(f"اسپرد {lk['name_fa']} {fa.pct(share[m] * 100)} قیمت {name} است")
    if q is not None:
        metrics.append(_metric("spread_percentile", "صدک اسپرد", r1(q, 0), "percentile"))
    summary = (parts[0] + "؛ " + " و ".join(parts[1:]) + ".") if len(parts) > 1 else \
        (parts[0] + "." if parts else "")
    if cheap:
        why = (f"{name} نسبت به {ref_fa} ارزان‌تر از اغلب ماه‌های گذشته است. اگر نسبت به "
               "میانگینش برگردد، خرید امروز به‌صرفه است و حاشیه تولیدکننده‌اش کم است.")
    else:
        why = (f"{name} نسبت به {ref_fa} گران‌تر از اغلب ماه‌های گذشته است. خریدار گران "
               "می‌خرد و اگر نسبت به میانگین برگردد، جای افت دارد؛ برای فروشنده فرصت فروش است.")
    if side == "above" and not cheap:
        why = (f"{name} از سقف نسبت رسمی بالاتر رفته است. قیمت‌گذار ممکن است وارد شود؛ "
               "خریدار عجله نکند و فروشنده از قیمت فعلی استفاده کند.")
    elif side == "below" and cheap:
        why = (f"{name} زیر کف نسبت رسمی است. معمولاً فشار برای برگشت به کف رسمی هست؛ "
               "برای خریدار فرصت است.")
    prov = []
    if m in ratio:
        prov.append({"kind": "ratio", "product": code, "ref": ref, "source": SOURCE, "ym": m})
    prov.append({"kind": "price", "product": code, "source": SOURCE, "ym": m})
    if lk and m in share:
        prov.append({"kind": "margin", "link": lk["code"], "method": METHOD, "source": SOURCE,
                     "ym": m})
    spark = _spark(ratio, m, "ratio") if m in ratio else _spark(share, m, "pct", 100.0, 2)
    return {"id": f"cheap_vs_chain:{code}:{m}", "family": "cheap_vs_chain",
            "family_fa": FAMILY_FA["cheap_vs_chain"], "direction": direction, "score": score,
            "ym": m, "title_fa": title, "summary_fa": summary, "why_fa": why,
            "subject": {"type": "product", "code": code, "name_fa": by_code[code]["name_fa"]},
            "metrics": metrics, "spark": spark, "provenance": prov}


# --- margin_swing ------------------------------------------------------------------------

def _margin_swing(session: Session, upto: str) -> list[dict]:
    _, by_code = product_maps(session)
    shares = _link_share(session, upto)
    items = []
    for lk in links(session):
        s = {m: v * 100 for m, v in shares.get(lk["code"], {}).items()}
        m = _latest(s, upto, prev_ym(upto, 1))
        if m is None or prev_ym(m) not in s:
            continue
        prev = prev_ym(m)
        delta = s[m] - s[prev]
        deltas = [s[k] - s[prev_ym(k)] for k in sorted(s) if k < m and prev_ym(k) in s]
        z = None
        if len(deltas) >= MIN_HISTORY:
            mu, sd = mean_sd(deltas)
            z = (delta - mu) / sd if sd > 0 else None
        flip = (s[m] > 0) != (s[prev] > 0) and s[m] != 0 and s[prev] != 0
        earlier = [s[k] for k in sorted(s, reverse=True) if k < m]
        run = 0
        extreme = None
        if len(earlier) >= MIN_HISTORY:
            if s[m] > max(earlier[:MIN_HISTORY]):
                extreme = "high"
                run = next((i for i, v in enumerate(earlier) if v >= s[m]), len(earlier))
            elif s[m] < min(earlier[:MIN_HISTORY]):
                extreme = "low"
                run = next((i for i, v in enumerate(earlier) if v <= s[m]), len(earlier))
        big = z is not None and abs(z) >= 1.5
        if not (big or flip or extreme):
            continue
        zz = min(abs(z), 3.5) if z is not None else 0.0
        score = 65 * zz / 3.5 + (15 if flip else 0) + \
            (20 * min(run, 60) / 60 if extreme else 0)
        direction = "improving" if delta > 0 else "worsening"
        items.append(_ms_item(lk, by_code, m, prev, s, delta, z, flip, extreme, run, direction,
                              int(round(min(100.0, score)))))
    return items


def _ms_item(lk, by_code, m, prev, s, delta, z, flip, extreme, run, direction, score) -> dict:
    name = lk["name_fa"]
    out = short_name(lk["output"], by_code)
    inp = short_name(lk["inputs"][0]["product"], by_code) if lk["inputs"] else ""
    years = run / 12
    if flip:
        title = (f"اسپرد {name} منفی شد" if s[m] < 0 else f"اسپرد {name} دوباره مثبت شد")
    elif extreme and run >= 24:
        span = f"{fa.digits(int(years))} سال" if years >= 2 else f"{fa.digits(run)} ماه"
        title = (f"اسپرد {name} در بالاترین سطح {span} اخیر" if extreme == "high"
                 else f"اسپرد {name} در پایین‌ترین سطح {span} اخیر")
    else:
        title = (f"جهش غیرعادی اسپرد {name}" if delta > 0 else f"افت غیرعادی اسپرد {name}")
    summary = (f"اسپرد {name} {fa.pct(s[m])} قیمت {out} است؛ "
               f"{fa.month_name(prev)} {fa.pct(s[prev])} بود.")
    if flip and s[m] < 0:
        why = (f"{out} حالا از هزینه ورودی‌اش ({inp}) ارزان‌تر است. این وضع معمولاً دوام "
               f"ندارد: یا {out} گران می‌شود یا تولیدکننده‌ها کمتر {inp} می‌خرند.")
    elif direction == "improving":
        why = (f"تولیدکننده‌های {out} پرسودتر از معمول شده‌اند. تقاضا برای {inp} می‌تواند "
               f"قوی‌تر شود؛ خریدار {out} بداند که جای تخفیف هست.")
    else:
        why = (f"حاشیه تولید {out} غیرعادی کم شد. تولیدکننده‌ها زیر فشارند و ممکن است تولید "
               f"را کم کنند یا برای {inp} کمتر بپردازند.")
    metrics = [_metric("spread_share", "اسپرد (درصد قیمت محصول)", r1(s[m], 1), "pct"),
               _metric("change", "تغییر نسبت به ماه قبل (واحد درصد)", r1(delta, 1), "pct")]
    if z is not None:
        metrics.append(_metric("z", "شدت تغییر", r1(z, 2), "z"))
    if extreme:
        metrics.append(_metric("run_months", "رکورد چند ماهه", run, "count"))
    prov = [{"kind": "margin", "link": lk["code"], "method": METHOD, "source": SOURCE, "ym": m},
            {"kind": "margin", "link": lk["code"], "method": METHOD, "source": SOURCE,
             "ym": prev}]
    return {"id": f"margin_swing:{lk['code']}:{m}", "family": "margin_swing",
            "family_fa": FAMILY_FA["margin_swing"], "direction": direction, "score": score,
            "ym": m, "title_fa": title, "summary_fa": summary, "why_fa": why,
            "subject": {"type": "link", "code": lk["code"], "name_fa": name},
            "metrics": metrics, "spark": _spark(s, m, "pct", 1.0, 2), "provenance": prov}


# --- company -----------------------------------------------------------------------------

def company_series(view: dict) -> dict[tuple[str, str], dict[str, dict]]:
    """(product, market) → {ym: {qty, amount, rate}} with rows of one product summed."""
    x = view["x"]
    acc: dict[tuple[str, str], dict[str, dict]] = {}
    for row in view["products"]:
        if not row["product"] or row["market"] not in ("domestic", "export"):
            continue
        d = acc.setdefault((row["product"], row["market"]), {})
        for i, month in enumerate(x):
            q, a = row["sales_qty"][i], row["amount"][i]
            if q and a and q > 0 and a > 0:
                e = d.setdefault(month, {"qty": 0.0, "amount": 0.0})
                e["qty"] += q
                e["amount"] += a
    for d in acc.values():
        for e in d.values():
            e["rate"] = e["amount"] * 1e6 / e["qty"]
    return acc


def _company(session: Session, upto: str, ime_ok: bool) -> list[dict]:
    _, by_code = product_maps(session)
    prices = monthly_prices(session, SOURCE) if ime_ok else {}
    items = []
    for c in companies(session):
        if not c["tracked"]:
            continue
        view = company_view(session, c["ticker"])
        if not view or not view["x"]:
            continue
        series = company_series(view)
        months = [m for d in series.values() for m in d if m <= upto]
        if not months:
            continue
        m = max(months)
        if m < prev_ym(upto, 2):
            continue
        for (prod, market), d in series.items():
            if m not in d:
                continue
            ime = prices.get(prod, {})
            if market == "domestic" and ime.get(m):
                it = _company_rate(c, prod, by_code, m, d, ime)
                if it:
                    items.append(it)
            it = _company_volume(c, prod, market, by_code, m, d)
            if it:
                items.append(it)
    return items


MARKET_FA = {"domestic": "داخلی", "export": "صادراتی"}


def _codal_ref(ticker: str, m: str, prod: str) -> dict:
    return {"kind": "codal", "ticker": ticker, "ym": m, "product": prod}


def _company_rate(c, prod, by_code, m, d, ime) -> dict | None:
    gaps = {k: (e["rate"] / ime[k] - 1) * 100 for k, e in d.items() if ime.get(k) and k <= m}
    gap = gaps[m]
    if abs(gap) < 3:
        return None
    hist = [v for k, v in gaps.items() if k < m]
    z = 0.0
    if len(hist) >= 6:
        mu, sd = mean_sd(hist)
        z = (gap - mu) / sd if sd > 0 else 0.0
    prev = prev_ym(m)
    mom = (d[m]["rate"] / d[prev]["rate"] - 1) * 100 if prev in d else None
    score = 3 * min(abs(gap), 15) + 30 * min(abs(z), 2.5) / 2.5 + \
        (15 * min(abs(mom), 20) / 20 if mom is not None else 0)
    name = short_name(prod, by_code)
    disc = gap < 0
    direction = "discount" if disc else "premium"
    title = (f"{c['name_fa']} {name} را {fa.pct(abs(gap))} زیر قیمت بورس فروخت" if disc else
             f"{c['name_fa']} {name} را {fa.pct(abs(gap))} بالاتر از قیمت بورس فروخت")
    summary = (f"نرخ فروش داخلی در {fa.month_name(m)} {fa.toman_kg(d[m]['rate'])}، "
               f"میانگین بورس {fa.toman_kg(ime[m])}.")
    if disc:
        why = (f"تخفیف بزرگ‌تر از معمول یعنی یا تقاضای مستقیم ضعیف است یا شرکت برای فروش "
               f"عجله دارد. خریدار عمده {name} می‌تواند در مذاکره تخفیف بخواهد.")
    else:
        why = (f"شرکت مستقیم گران‌تر از بورس فروخته؛ یعنی تقاضای واقعی قوی است و قیمت بورس "
               f"{name} ممکن است عقب مانده باشد.")
    mean_gap = sum(hist) / len(hist) if hist else None
    metrics = [_metric("rate", "نرخ فروش کدال", r1(d[m]["rate"], 0), "rial_per_ton"),
               _metric("ime_price", "میانگین بورس", r1(ime[m], 0), "rial_per_ton"),
               _metric("gap", "فاصله با بورس", r1(gap, 1), "pct")]
    if mean_gap is not None:
        metrics.append(_metric("gap_mean", "میانگین فاصله در گذشته", r1(mean_gap, 1), "pct"))
    if mom is not None:
        metrics.append(_metric("rate_mom", "تغییر نرخ نسبت به ماه قبل", r1(mom, 1), "pct"))
    spark = _spark(gaps, m, "pct", 1.0, 2)
    return {"id": f"company:{c['ticker']}:{prod}:domestic:rate:{m}", "family": "company",
            "family_fa": FAMILY_FA["company"], "direction": direction,
            "score": int(round(min(100.0, score))), "ym": m, "title_fa": title,
            "summary_fa": summary, "why_fa": why,
            "subject": {"type": "company", "code": c["ticker"], "name_fa": c["name_fa"],
                        "product": prod, "market": "domestic"},
            "metrics": metrics, "spark": spark,
            "provenance": [_codal_ref(c["ticker"], m, prod),
                           {"kind": "price", "product": prod, "source": SOURCE, "ym": m}]}


def _company_volume(c, prod, market, by_code, m, d) -> dict | None:
    q = d[m]["qty"]
    if q < 1000:
        return None
    ly, prev = prev_ym(m, 12), prev_ym(m)
    yoy = (q / d[ly]["qty"] - 1) * 100 if ly in d else None
    mom = (q / d[prev]["qty"] - 1) * 100 if prev in d else None
    if not ((yoy is not None and abs(yoy) >= 20) or (mom is not None and abs(mom) >= 30)):
        return None
    agree = yoy is not None and mom is not None and (yoy > 0) == (mom > 0)
    score = (40 * min(abs(yoy), 100) / 100 if yoy is not None else 0) + \
        (25 * min(abs(mom), 100) / 100 if mom is not None else 0) + (15 if agree else 0)
    lead = yoy if yoy is not None else mom
    direction = "growth" if lead > 0 else "decline"
    name = short_name(prod, by_code)
    mk = MARKET_FA[market]
    span = "پارسال" if yoy is not None else "ماه قبل"
    title = (f"فروش {mk} {name} {c['name_fa']} {fa.pct(abs(lead))} بیشتر از {span}"
             if lead > 0 else
             f"فروش {mk} {name} {c['name_fa']} {fa.pct(abs(lead))} کمتر از {span}")
    bits = [f"{fa.tons(q)} در {fa.month_name(m)}"]
    if yoy is not None:
        bits.append(f"پارسال {fa.tons(d[ly]['qty'])}")
    if mom is not None:
        bits.append(f"ماه قبل {fa.tons(d[prev]['qty'])}")
    summary = "؛ ".join(bits) + "."
    if direction == "growth":
        why = (f"عرضه بیشتر {name} از یک تولیدکننده بزرگ معمولاً بازار را آرام‌تر می‌کند؛ "
               "خریدار عجله نکند.")
    else:
        why = (f"عرضه کمتر {name} از یک تولیدکننده بزرگ می‌تواند بازار را تشنه‌تر کند؛ "
               "فروشنده موجودی دارد، قیمت را زود نشکند.")
    metrics = [_metric("sales_qty", "فروش ماه", r1(q, 0), "ton")]
    if yoy is not None:
        metrics.append(_metric("yoy", "نسبت به پارسال", r1(yoy, 1), "pct"))
    if mom is not None:
        metrics.append(_metric("mom", "نسبت به ماه قبل", r1(mom, 1), "pct"))
    qty = {k: e["qty"] for k, e in d.items()}
    return {"id": f"company:{c['ticker']}:{prod}:{market}:volume:{m}", "family": "company",
            "family_fa": FAMILY_FA["company"], "direction": direction,
            "score": int(round(min(100.0, score))), "ym": m, "title_fa": title,
            "summary_fa": summary, "why_fa": why,
            "subject": {"type": "company", "code": c["ticker"], "name_fa": c["name_fa"],
                        "product": prod, "market": market},
            "metrics": metrics, "spark": _spark(qty, m, "ton", 1.0, 0),
            "provenance": [_codal_ref(c["ticker"], m, prod)]}


# --- assembled ---------------------------------------------------------------------------

@cached
def compute(session: Session, today: date) -> dict:
    """All items (sorted) and warnings as of the Tehran day ``today``."""
    upto = prev_ym(current_ym(today))
    st = source_status(session, today)
    warnings = []
    ime_ok = st["ime"]["status"] == "ok"
    codal_ok = st["codal"]["status"] == "ok"
    for src in ("ime", "codal"):
        if st[src]["status"] != "ok":
            warnings.append({"source": src, "message_fa": warning_text(src, st[src])})
    items: list[dict] = []
    if ime_ok:
        items += _cheap_vs_chain(session, upto, REF if codal_ok else "ime_billet")
        items += _margin_swing(session, upto)
    if codal_ok:
        items += _company(session, upto, ime_ok)
    items.sort(key=lambda it: (-it["score"], it["id"]))
    return {"as_of": current_ym(today), "items": items, "warnings": warnings}


def opportunities(session: Session, family: str | None = None,
                  limit: int = DEFAULT_LIMIT) -> dict:
    """Response of ``GET /api/opportunities`` (``family`` None = all)."""
    now = clock.now()
    res = compute(session, clock.tehran_date(now))
    items = [it for it in res["items"] if family is None or it["family"] == family]
    return {"as_of": res["as_of"], "generated_at": clock.iso(now), "items": items[:limit],
            "warnings": res["warnings"]}


__all__ = ["FAMILIES", "FAMILY_FA", "DIRECTIONS", "opportunities", "compute", "percentile"]
