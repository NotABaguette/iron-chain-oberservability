"""Question templates, generated from real data (``market.snapshot``).

Each template is ``fn(mk, rng, difficulty, ctx) -> spec | None``; ``None`` when the data
cannot support it today (thin or stale data simply means fewer templates). A spec holds the
prompt, 3–4 options, the correct key, the explanation, a question chart that never gives the
answer away (``None`` when any chart would), the chart revealed with the answer, provenance
refs and, when the subject has a current opportunity item, its id.

Questions avoid borderline cases: a value within a small margin of a threshold (e.g. a 1.9%
change against a ±2% "flat" band), or a leader within a small margin of the runner-up, is
not asked about. A question's ``concept`` is built from its template and subject
(``quiz.concept``), so the app can bring a missed one back on another day.

| area | template | difficulty |
|---|---|---|
| prices | ``price_direction`` (up / flat / down, ±2%) | 1 |
| prices | ``moved_most`` (which product rose or fell most) | 2 |
| prices | ``price_range`` (which price band) | 2, 3 |
| ratios | ``ratio_vs_mean`` (above / below the 2-year mean, ±3%) | 1 |
| ratios | ``nearest_band`` (closest to its official cap or floor) | 2 |
| ratios | ``ratio_estimate`` (price as % of the reference billet) | 3 |
| margins | ``spread_sign`` (spread positive / about zero / negative) | 1 |
| margins | ``top_spread`` (which link has the largest spread share) | 2 |
| margins | ``what_if_input`` (spread after a 10% dearer input) | 3 |
| companies | ``sold_vs_ime`` (Codal rate above / near / below IME, ±2%) | 1 |
| companies | ``volume_leader`` (which product or company sold most tons) | 2 |
| companies | ``volume_yoy`` (tons sold vs a year earlier, ±15%) | 2 |
| companies | ``company_rate_gap`` (how far from IME, in %) | 3 |
| fx | ``fx_month`` (free dollar's monthly mean up / flat / down, ±2%) | 1 |
| fx | ``fx_gap`` (did the free–NIMA gap widen, ±1 point) | 2 |
| fx | ``billet_usd`` (IME billet in USD per ton) | 3 |
| fx | ``fx_estimate`` (free dollar's monthly mean in toman) | 3 |
"""
from __future__ import annotations

import math
import random
from collections.abc import Callable

from orechain.core import fa
from orechain.game.market import MAIN_PRODUCTS, opportunity_for, ref_name
from orechain.metrics.common import band_in_force, month_grid, prev_ym

KEYS = ("a", "b", "c", "d")


# --- helpers -------------------------------------------------------------------------

def _oldest(mk: dict) -> str:
    return prev_ym(mk["upto"], 2)


def change_month(series: dict[str, dict[str, float]], mk: dict, need: int = 1) -> str | None:
    """Latest month ≤ upto (at most 2 months older) where ``need`` series have it and the
    month before."""
    m = mk["upto"]
    while m >= _oldest(mk):
        n = sum(1 for s in series.values() if m in s and prev_ym(m) in s)
        if n >= need:
            return m
        m = prev_ym(m)
    return None


def level_month(series: dict[str, dict[str, float]], mk: dict, need: int = 1) -> str | None:
    m = mk["upto"]
    while m >= _oldest(mk):
        if sum(1 for s in series.values() if s.get(m) is not None) >= need:
            return m
        m = prev_ym(m)
    return None


def nice(x: float) -> float:
    """Smallest of 1, 2, 2.5, 5 × 10^k that is ≥ x."""
    if x <= 0:
        return 1.0
    k = math.floor(math.log10(x))
    for f in (1, 2, 2.5, 5, 10):
        if f * 10 ** k >= x - 1e-9:
            return f * 10 ** k
    return 10 ** (k + 1)


def pick(rng: random.Random, items: list, weights: list[float] | None = None):
    if not items:
        return None
    if weights is None:
        return items[rng.randrange(len(items))]
    return rng.choices(items, weights=weights, k=1)[0]


def chart(mk: dict, keys: list[tuple[str, str, dict]], end: str, n: int, unit: str,
          scale: float = 1.0, nd: int = 4) -> dict | None:
    """Monthly chart of up to ``n`` months ending at ``end`` (inclusive)."""
    x = month_grid(prev_ym(end, n - 1), end)
    series = []
    for key, name, data in keys:
        vals = [round(data[m] * scale, nd) if data.get(m) is not None else None for m in x]
        if any(v is not None for v in vals):
            series.append({"key": key, "name_fa": name, "data": vals})
    if not series:
        return None
    return {"x": x, "series": series, "unit": unit}


def finish(rng: random.Random, spec: dict, opts: list[tuple[str, bool]],
           order: str = "keep") -> dict:
    """Assign keys a–d; ``order``: keep (ordinal), shuffle (choices) or as given."""
    opts = list(opts)
    if order == "shuffle":
        rng.shuffle(opts)
    spec["options"] = [{"key": KEYS[i], "label_fa": label} for i, (label, _) in enumerate(opts)]
    spec["correct"] = next(KEYS[i] for i, (_, ok) in enumerate(opts) if ok)
    return spec


def base(name: str, area: str, d: int, subject: str | None) -> dict:
    return {"template": name, "skill": area, "difficulty": d, "concept": name,
            "subject": subject, "chart": None, "reveal_chart": None, "provenance": [],
            "opportunity_id": None}


def _subject_weights(mk: dict, ctx: dict, subjects: list[str], month: str,
                     kind: str = "product") -> list[float]:
    out = []
    for s in subjects:
        w = 2.0 if kind == "product" and s in MAIN_PRODUCTS else 1.0
        if kind == "product" and opportunity_for(mk, product=s, ym=month):
            w *= 3
        if kind == "link" and opportunity_for(mk, link=s, ym=month):
            w *= 3
        if s in ctx.get("avoid_subjects", ()):
            w *= 0.05
        out.append(w)
    return out


def _three_way(value: float, band: float, labels: tuple[str, str, str]) -> list[tuple[str, bool]]:
    up, flat, down = labels
    return [(up, value > band), (flat, -band <= value <= band), (down, value < -band)]


def _numeric(rng: random.Random, value: float, step: float, fmt: Callable[[float], str],
             positive: bool = True) -> list[tuple[str, bool]]:
    """Four options ``step`` apart; the correct one is ``value`` to a fifth of a step."""
    fine = step / 5
    c = round(value / fine) * fine
    ci = rng.randrange(4)
    vals = [c + (k - ci) * step for k in range(4)]
    if positive and vals[0] <= 0:
        shift = math.ceil((step - vals[0]) / step)
        vals = [v + shift * step for v in vals]
        ci = ci + shift
        if ci > 3:
            return []
    return [(fmt(v), k == ci) for k, v in enumerate(vals)]


def _price_ref(p: str, m: str) -> dict:
    return {"kind": "price", "product": p, "source": "ime", "ym": m}


def _ratio_ref(mk: dict, p: str, m: str) -> dict:
    return {"kind": "ratio", "product": p, "ref": mk["ref_code"], "source": "ime", "ym": m}


def _margin_ref(link: str, m: str) -> dict:
    return {"kind": "margin", "link": link, "method": "norm", "source": "ime", "ym": m}


def _changes(mk: dict, m: str) -> list[tuple[str, float]]:
    prev = prev_ym(m)
    out = []
    for p, s in mk["prices"].items():
        if m in s and prev in s and s[prev]:
            out.append((p, (s[m] / s[prev] - 1) * 100))
    return out


# --- prices --------------------------------------------------------------------------

def t_price_direction(mk, rng, d, ctx):
    m = change_month(mk["prices"], mk)
    if not m:
        return None
    prev = prev_ym(m)
    rows = [(p, ch) for p, ch in _changes(mk, m) if abs(abs(ch) - 2) >= 0.4]
    if not rows:
        return None
    subs = [p for p, _ in rows]
    p = pick(rng, subs, _subject_weights(mk, ctx, subs, m))
    ch = dict(rows)[p]
    name = mk["names"][p]
    s = mk["prices"][p]
    spec = base("price_direction", "prices", d, p)
    spec["prompt_fa"] = (f"میانگین قیمت {name} در بورس کالا در {fa.month_name(m)} نسبت به "
                         f"{fa.month_name(prev)} چطور بود؟")
    spec["explanation_fa"] = (f"{name} از {fa.toman_kg(s[prev])} در {fa.month_name(prev)} به "
                              f"{fa.toman_kg(s[m])} در {fa.month_name(m)} رسید "
                              f"({fa.pct(ch, 1, sign=True)}).")
    spec["chart"] = chart(mk, [(p, name, s)], prev, 12, "rial_per_ton", nd=0)
    spec["reveal_chart"] = chart(mk, [(p, name, s)], m, 12, "rial_per_ton", nd=0)
    spec["provenance"] = [_price_ref(p, m), _price_ref(p, prev)]
    spec["opportunity_id"] = opportunity_for(mk, product=p, ym=m)
    return finish(rng, spec, _three_way(ch, 2.0, ("بیش از ۲٪ گران‌تر شد",
                                                  "تقریباً ثابت ماند (کمتر از ۲٪ تغییر)",
                                                  "بیش از ۲٪ ارزان‌تر شد")))


def t_moved_most(mk, rng, d, ctx):
    m = change_month(mk["prices"], mk, need=4)
    if not m:
        return None
    rows = _changes(mk, m)
    variants = []
    if max(ch for _, ch in rows) > 0:
        variants.append("up")
    if min(ch for _, ch in rows) < 0:
        variants.append("down")
    variant = pick(rng, variants)
    sign = 1 if variant == "up" else -1
    rows.sort(key=lambda r: -sign * r[1])
    best, best_ch = rows[0]
    rest = [(p, ch) for p, ch in rows[1:] if sign * (best_ch - ch) >= 1.0]
    if len(rest) < 2:
        return None
    rest_codes = [p for p, _ in rest]
    chosen = []
    pool = list(rest_codes)
    weights = _subject_weights(mk, ctx, pool, m)
    while pool and len(chosen) < 3:
        p = pick(rng, pool, weights)
        i = pool.index(p)
        pool.pop(i)
        weights.pop(i)
        chosen.append(p)
    changes = dict(rows)
    word = "بیشتر گران شد" if variant == "up" else "بیشتر ارزان شد"
    spec = base("moved_most", "prices", d, best)
    spec["prompt_fa"] = (f"در {fa.month_name(m)}، قیمت کدام محصول در بورس کالا نسبت به ماه قبل "
                         f"{word}؟")
    shown = sorted([best, *chosen], key=lambda p: -sign * changes[p])
    spec["explanation_fa"] = "تغییر نسبت به ماه قبل: " + "، ".join(
        f"{mk['names'][p]} {fa.pct(changes[p], 1, sign=True)}" for p in shown) + "."
    prev = prev_ym(m)
    idx = {p: {prev: 100.0, m: 100.0 + changes[p]} for p in shown}
    spec["reveal_chart"] = chart(mk, [(p, mk["names"][p], idx[p]) for p in shown], m, 2,
                                 "pct", nd=1)
    spec["provenance"] = [_price_ref(best, m), _price_ref(best, prev)]
    spec["opportunity_id"] = opportunity_for(mk, product=best, ym=m)
    opts = [(mk["names"][p], p == best) for p in [best, *chosen]]
    return finish(rng, spec, opts, order="shuffle")


def t_price_range(mk, rng, d, ctx):
    m = level_month(mk["prices"], mk)
    if not m:
        return None
    subs = [p for p, s in mk["prices"].items() if s.get(m) and s[m] > 0]
    p = pick(rng, subs, _subject_weights(mk, ctx, subs, m))
    s = mk["prices"][p]
    v = s[m] / 10_000  # toman per kg
    w = nice(v * (0.06 if d <= 2 else 0.03))
    ci = rng.randrange(4)
    u = rng.uniform(0.35, 0.65)
    start = round((v - (ci + u) * w) / (w / 2)) * (w / 2)
    if start < 0:
        start = 0.0
    ci = int((v - start) // w)
    if not 0 <= ci <= 3:
        return None
    opts = []
    for k in range(4):
        lo, hi = start + k * w, start + (k + 1) * w
        opts.append((f"{fa.num(lo)} تا {fa.num(hi)} تومان/کیلو", k == ci))
    name = mk["names"][p]
    prev = prev_ym(m)
    spec = base("price_range", "prices", d, p)
    hint = ""
    if d <= 2 and s.get(prev):
        hint = f" (ماه قبل: {fa.toman_kg(s[prev])})"
        spec["chart"] = chart(mk, [(p, name, s)], prev, 12, "rial_per_ton", nd=0)
    spec["prompt_fa"] = (f"میانگین قیمت {name} در بورس کالا در {fa.month_name(m)} در کدام "
                         f"بازه بود؟{hint}")
    expl = f"میانگین {name} در {fa.month_name(m)} {fa.toman_kg(s[m])} بود"
    if s.get(prev):
        ch = (s[m] / s[prev] - 1) * 100
        expl += f"؛ ماه قبل {fa.toman_kg(s[prev])} ({fa.pct(ch, 1, sign=True)})"
    spec["explanation_fa"] = expl + "."
    spec["reveal_chart"] = chart(mk, [(p, name, s)], m, 12, "rial_per_ton", nd=0)
    spec["provenance"] = [_price_ref(p, m)]
    spec["opportunity_id"] = opportunity_for(mk, product=p, ym=m)
    return finish(rng, spec, opts)


# --- ratios --------------------------------------------------------------------------

def _mean_2y(series: dict[str, float], m: str) -> tuple[float, int] | None:
    vals = [series[k] for k in month_grid(prev_ym(m, 24), prev_ym(m)) if k in series]
    if len(vals) < 12:
        return None
    return sum(vals) / len(vals), len(vals)


def t_ratio_vs_mean(mk, rng, d, ctx):
    m = level_month(mk["ratios"], mk)
    if not m:
        return None
    rows = []
    for p, s in mk["ratios"].items():
        if m not in s:
            continue
        mm = _mean_2y(s, m)
        if not mm:
            continue
        dev = (s[m] / mm[0] - 1) * 100
        if abs(abs(dev) - 3) < 0.7:
            continue
        rows.append((p, dev, mm[0]))
    if not rows:
        return None
    subs = [p for p, _, _ in rows]
    p = pick(rng, subs, _subject_weights(mk, ctx, subs, m))
    _, dev, mean = next(r for r in rows if r[0] == p)
    s = mk["ratios"][p]
    name = mk["names"][p]
    rn = ref_name(mk)
    spec = base("ratio_vs_mean", "ratios", d, p)
    spec["prompt_fa"] = (f"نسبت قیمت {name} به {rn} در {fa.month_name(m)} نسبت به میانگین ۲ "
                         "سال گذشته‌اش کجا بود؟")
    where = "بالاتر" if dev > 0 else "پایین‌تر"
    spec["explanation_fa"] = (f"نسبت {name} به شمش {fa.ratio_pct(s[m], 1)} بود و میانگین ۲ سال "
                              f"{fa.ratio_pct(mean, 1)}؛ یعنی {fa.pct(abs(dev), 0)} {where}. "
                              "دوری از میانگین یعنی یکی از دو طرف از دیگری جلو افتاده است.")
    mean_line = {k: mean for k in month_grid(prev_ym(m, 24), m)}
    spec["chart"] = chart(mk, [(p, f"نسبت {name} به شمش", s),
                               ("mean_2y", "میانگین ۲ سال", mean_line)], prev_ym(m), 24,
                          "ratio")
    spec["reveal_chart"] = chart(mk, [(p, f"نسبت {name} به شمش", s),
                                      ("mean_2y", "میانگین ۲ سال", mean_line)], m, 25, "ratio")
    spec["provenance"] = [_ratio_ref(mk, p, m)]
    spec["opportunity_id"] = opportunity_for(mk, product=p, ym=m)
    return finish(rng, spec, _three_way(dev, 3.0, ("بالاتر از میانگین",
                                                   "تقریباً برابر میانگین (کمتر از ۳٪ فاصله)",
                                                   "پایین‌تر از میانگین")))


def band_rows(mk: dict, m: str) -> list[dict]:
    """Products with an official band in force in ``m`` and a value to compare."""
    out = []
    rebar = mk["prices"].get("rebar", {})
    for p in mk["names"]:
        band = band_in_force(mk["bands"], p, m)
        if not band:
            continue
        if band["ref_product"] == "billet":
            r = mk["ratios"].get(p, {}).get(m)
            val = r * 100 if r is not None else None
        elif band["ref_product"] == "rebar":
            pr = mk["prices"].get(p, {}).get(m)
            val = pr / rebar[m] * 100 if pr and rebar.get(m) else None
        else:
            val = None
        if val is None:
            continue
        bounds = [b for b in (band["min_pct"], band["max_pct"]) if b is not None]
        dist = min(abs(val - b) for b in bounds)
        nearest = min(bounds, key=lambda b: abs(val - b))
        out.append({"product": p, "value": val, "band": band, "dist": dist,
                    "bound": nearest})
    return out


def t_nearest_band(mk, rng, d, ctx):
    m = mk["upto"]
    rows = []
    while m >= _oldest(mk):
        rows = band_rows(mk, m)
        if len(rows) >= 3:
            break
        m = prev_ym(m)
    if len(rows) < 3:
        return None
    rows.sort(key=lambda r: r["dist"])
    if rows[1]["dist"] - rows[0]["dist"] < 0.5:
        return None
    shown = rows[:4]
    best = shown[0]["product"]
    spec = base("nearest_band", "ratios", d, best)
    spec["prompt_fa"] = (f"در {fa.month_name(m)}، قیمت کدام محصول به نزدیک‌ترین حد رسمی‌اش (سقف "
                         "یا کف نسبت به شمش یا میلگرد) نزدیک‌تر بود؟")
    parts = []
    for r in shown:
        refp = "شمش" if r["band"]["ref_product"] == "billet" else "میلگرد"
        kind = "سقف" if r["bound"] == r["band"]["max_pct"] else "کف"
        parts.append(f"{mk['names'][r['product']]} {fa.pct(r['value'], 1)} {refp} ({kind} "
                     f"{fa.pct(r['bound'], 1)}، فاصله {fa.num(r['dist'], 1)} واحد)")
    spec["explanation_fa"] = "، ".join(parts) + "."
    gaps: dict[str, dict[str, float]] = {r["product"]: {} for r in shown}
    for mm in month_grid(prev_ym(m, 11), m):
        for r in band_rows(mk, mm):
            if r["product"] in gaps:
                gaps[r["product"]][mm] = r["value"] - r["bound"]
    spec["reveal_chart"] = chart(mk, [(p, f"{mk['names'][p]}: فاصله از حد رسمی (واحد)", g)
                                      for p, g in gaps.items()], m, 12, "pct", nd=2)
    spec["provenance"] = [
        _ratio_ref(mk, r["product"], m) if r["band"]["ref_product"] == "billet" else
        {"kind": "ratio", "product": r["product"], "b": r["band"]["ref_product"],
         "source": "ime", "ym": m} for r in shown]
    spec["opportunity_id"] = opportunity_for(mk, product=best, ym=m)
    opts = [(mk["names"][r["product"]], r["product"] == best) for r in shown]
    return finish(rng, spec, opts, order="shuffle")


def t_ratio_estimate(mk, rng, d, ctx):
    m = level_month(mk["ratios"], mk)
    if not m:
        return None
    subs = [p for p, s in mk["ratios"].items() if s.get(m)]
    if not subs:
        return None
    p = pick(rng, subs, _subject_weights(mk, ctx, subs, m))
    v = mk["ratios"][p][m] * 100
    step = nice(max(1.0, v * 0.06))
    nd = 1 if v < 30 else 0
    opts = _numeric(rng, v, step, lambda x: fa.pct(x, nd))
    if not opts:
        return None
    name = mk["names"][p]
    spec = base("ratio_estimate", "ratios", d, p)
    spec["prompt_fa"] = (f"قیمت {name} در بورس کالا در {fa.month_name(m)} حدوداً چند درصدِ "
                         f"قیمت {ref_name(mk)} بود؟")
    spec["explanation_fa"] = (f"{name} {fa.toman_kg(mk['prices'][p][m])} و شمش "
                              f"{fa.toman_kg(mk['ref'][m])}؛ نسبت {fa.pct(v, 1)}.")
    spec["reveal_chart"] = chart(mk, [(p, f"نسبت {name} به شمش", mk["ratios"][p])], m, 24,
                                 "ratio")
    spec["provenance"] = [_ratio_ref(mk, p, m)]
    spec["opportunity_id"] = opportunity_for(mk, product=p, ym=m)
    return finish(rng, spec, opts)


# --- margins -------------------------------------------------------------------------

def _link(mk: dict, code: str) -> dict:
    return next(lk for lk in mk["links"] if lk["code"] == code)


def _inputs_fa(mk: dict, lk: dict) -> str:
    return " و ".join(mk["names"][i["product"]] for i in lk["inputs"])


def t_spread_sign(mk, rng, d, ctx):
    m = change_month(mk["shares"], mk)
    if not m:
        return None
    prev = prev_ym(m)
    rows = [(c, s[m], s[prev]) for c, s in mk["shares"].items()
            if m in s and prev in s and abs(abs(s[m]) - 2) >= 0.5]
    if not rows:
        return None
    flipped = [c for c, a, b in rows if (a > 0) != (b > 0)]
    subs = [c for c, _, _ in rows]
    if flipped and rng.random() < 0.7:
        subs = flipped
    c = pick(rng, subs, _subject_weights(mk, ctx, subs, m, kind="link"))
    s = mk["shares"][c]
    lk = _link(mk, c)
    out = mk["names"][lk["output"]]
    spec = base("spread_sign", "margins", d, c)
    spec["prompt_fa"] = (f"اسپرد {lk['name_fa']} در {fa.month_name(m)} چطور بود؟ (اسپرد = قیمت "
                         f"{out} منهای هزینه {_inputs_fa(mk, lk)})")
    state = "مثبت" if s[m] > 2 else "منفی" if s[m] < -2 else "نزدیک صفر"
    spec["explanation_fa"] = (f"اسپرد {lk['name_fa']} {fa.pct(s[m], 1)} قیمت {out} بود ({state})؛ "
                              f"ماه قبل {fa.pct(s[prev], 1)}.")
    if (s[m] > 0) != (s[prev] > 0):
        spec["explanation_fa"] += " علامت اسپرد عوض شد؛ این معمولاً نشانه یک جابه‌جایی مهم است."
    spec["chart"] = chart(mk, [(c, f"اسپرد {lk['name_fa']}", s)], prev, 12, "pct", nd=2)
    spec["reveal_chart"] = chart(mk, [(c, f"اسپرد {lk['name_fa']}", s)], m, 12, "pct", nd=2)
    spec["provenance"] = [_margin_ref(c, m)]
    spec["opportunity_id"] = opportunity_for(mk, link=c, ym=m)
    return finish(rng, spec, _three_way(s[m], 2.0, ("مثبت (محصول گران‌تر از ورودی‌هایش)",
                                                    "نزدیک صفر (کمتر از ۲٪ قیمت)",
                                                    "منفی (محصول ارزان‌تر از ورودی‌هایش)")))


def t_top_spread(mk, rng, d, ctx):
    m = level_month(mk["shares"], mk, need=3)
    if not m:
        return None
    rows = sorted(((c, s[m]) for c, s in mk["shares"].items() if m in s), key=lambda r: -r[1])
    if len(rows) < 3 or rows[0][1] - rows[1][1] < 1.0:
        return None
    best = rows[0][0]
    others = [c for c, v in rows[1:] if rows[0][1] - v >= 1.0]
    chosen = []
    pool = list(others)
    while pool and len(chosen) < 3:
        c = pick(rng, pool)
        pool.remove(c)
        chosen.append(c)
    if len(chosen) < 2:
        return None
    vals = dict(rows)
    shown = sorted([best, *chosen], key=lambda c: -vals[c])
    spec = base("top_spread", "margins", d, best)
    spec["prompt_fa"] = (f"در {fa.month_name(m)}، اسپرد کدام حلقه زنجیره (به درصدی از قیمت "
                         "محصولش) بیشتر بود؟")
    spec["explanation_fa"] = ("، ".join(f"{_link(mk, c)['name_fa']} {fa.pct(vals[c])}"
                                        for c in shown) +
                              ". اسپرد = قیمت محصول منهای هزینه ورودی‌ها، بدون انرژی.")
    spec["reveal_chart"] = chart(mk, [(c, _link(mk, c)["name_fa"], mk["shares"][c])
                                      for c in shown], m, 12, "pct", nd=2)
    spec["provenance"] = [_margin_ref(c, m) for c in shown]
    spec["opportunity_id"] = opportunity_for(mk, link=best, ym=m)
    opts = [(_link(mk, c)["name_fa"], c == best) for c in [best, *chosen]]
    return finish(rng, spec, opts, order="shuffle")


def t_what_if_input(mk, rng, d, ctx):
    m = level_month(mk["shares"], mk, need=1)
    if not m:
        return None
    rows = []
    for lk in mk["links"]:
        s = mk["shares"].get(lk["code"], {})
        po = mk["prices"].get(lk["output"], {}).get(m)
        if m not in s or not po or not lk["inputs"]:
            continue
        main = max(lk["inputs"], key=lambda i: i["tons_per_ton"] *
                   (mk["prices"].get(i["product"], {}).get(m) or 0))
        pi = mk["prices"].get(main["product"], {}).get(m)
        if not pi:
            continue
        a = main["tons_per_ton"] * pi / po * 100
        rows.append((lk["code"], s[m], a, main["product"]))
    if not rows:
        return None
    subs = [r[0] for r in rows]
    c = pick(rng, subs, _subject_weights(mk, ctx, subs, m, kind="link"))
    _, s, a, inp = next(r for r in rows if r[0] == c)
    lk = _link(mk, c)
    out, inn = mk["names"][lk["output"]], mk["names"][inp]
    correct = s - a / 10
    cands = [s - 10, s, s - 2 * a / 10, s * 0.9, s + a / 10]
    picked = []
    for v in cands:
        if all(abs(v - u) >= 1.0 for u in [correct, *picked]):
            picked.append(v)
        if len(picked) == 3:
            break
    if len(picked) < 2:
        return None
    vals = sorted([correct, *picked])
    opts = [(fa.pct(v, 1), v == correct) for v in vals]
    spec = base("what_if_input", "margins", d, c)
    spec["prompt_fa"] = (f"در {fa.month_name(m)} اسپرد {lk['name_fa']} {fa.pct(s, 1)} قیمت {out} "
                         f"بود و هزینه {inn} {fa.pct(a, 1)} قیمت {out}. اگر {inn} ۱۰٪ گران شود و "
                         f"{out} ثابت بماند، اسپرد حدوداً چند درصد قیمت {out} می‌شود؟")
    spec["explanation_fa"] = (f"۱۰٪ گرانی {inn} یعنی {fa.pct(a / 10, 1)} قیمت {out} هزینه بیشتر؛ "
                              f"اسپرد از {fa.pct(s, 1)} به {fa.pct(correct, 1)} می‌رسد. هرچه سهم "
                              "ورودی بیشتر باشد، حاشیه به قیمت آن حساس‌تر است.")
    spec["reveal_chart"] = chart(mk, [(c, f"اسپرد {lk['name_fa']}", mk["shares"][c])], m, 12,
                                 "pct", nd=2)
    spec["provenance"] = [_margin_ref(c, m), _price_ref(inp, m), _price_ref(lk["output"], m)]
    spec["opportunity_id"] = opportunity_for(mk, link=c, ym=m)
    return finish(rng, spec, opts)


# --- companies -----------------------------------------------------------------------

def _company_month(mk: dict, comp: dict) -> str | None:
    months = [m for d in comp["series"].values() for m in d]
    if not months:
        return None
    m = max(months)
    return m if m >= _oldest(mk) else None


def _codal_ref(ticker: str, m: str, p: str | None = None) -> dict:
    ref = {"kind": "codal", "ticker": ticker, "ym": m}
    if p:
        ref["product"] = p
    return ref


def _rate_rows(mk: dict) -> list[tuple[dict, str, str, float]]:
    """(company, product, month, gap %) for domestic sales with an IME price that month."""
    out = []
    for comp in mk["companies"]:
        m = _company_month(mk, comp)
        if not m:
            continue
        for (p, market), d in comp["series"].items():
            ime = mk["prices"].get(p, {}).get(m)
            if market == "domestic" and m in d and ime:
                out.append((comp, p, m, (d[m]["rate"] / ime - 1) * 100))
    return out


def t_sold_vs_ime(mk, rng, d, ctx):
    rows = [r for r in _rate_rows(mk) if abs(abs(r[3]) - 2) >= 0.5]
    if not rows:
        return None
    comp, p, m, gap = pick(rng, rows, [3.0 if r[1] in ("billet", "slab") else 1.0
                                       for r in rows])
    name = mk["names"][p]
    d_ = comp["series"][(p, "domestic")]
    ime = mk["prices"][p]
    hist = {k: (e["rate"] / ime[k] - 1) * 100 for k, e in d_.items() if ime.get(k)}
    spec = base("sold_vs_ime", "companies", d, f"{comp['ticker']}:{p}")
    spec["prompt_fa"] = (f"{comp['name_fa']} در {fa.month_name(m)}، {name} داخلی را نسبت به "
                         "میانگین بورس کالا چطور فروخت؟")
    where = "بالاتر از" if gap > 2 else "پایین‌تر از" if gap < -2 else "تقریباً برابر"
    spec["explanation_fa"] = (f"نرخ کدال {fa.toman_kg(d_[m]['rate'])} و میانگین بورس "
                              f"{fa.toman_kg(ime[m])}؛ یعنی {fa.pct(abs(gap), 1)} {where} بورس.")
    spec["chart"] = chart(mk, [("gap", "فاصله نرخ کدال با بورس (٪)", hist)], prev_ym(m), 12,
                          "pct", nd=2)
    spec["reveal_chart"] = chart(mk, [("gap", "فاصله نرخ کدال با بورس (٪)", hist)], m, 12,
                                 "pct", nd=2)
    spec["provenance"] = [_codal_ref(comp["ticker"], m, p), _price_ref(p, m)]
    spec["opportunity_id"] = opportunity_for(mk, ticker=comp["ticker"], product=p, ym=m)
    return finish(rng, spec, _three_way(gap, 2.0, ("بالاتر از بورس (بیش از ۲٪)",
                                                   "تقریباً برابر بورس (کمتر از ۲٪ فاصله)",
                                                   "پایین‌تر از بورس (بیش از ۲٪)")))


def _tons(comp: dict, p: str, m: str) -> float:
    return sum(d[m]["qty"] for (pp, _), d in comp["series"].items() if pp == p and m in d)


def _tons_chart(mk: dict, keys: list[tuple[str, str, dict, str]], m: str) -> dict | None:
    """12 months of tons sold: one series per (key, name, company, product)."""
    x = month_grid(prev_ym(m, 11), m)
    return chart(mk, [(k, name, {mm: _tons(comp, p, mm) for mm in x})
                      for k, name, comp, p in keys], m, 12, "ton", nd=0)


def t_volume_leader(mk, rng, d, ctx):
    # across companies when at least three sold the same product; else within one company
    by_prod: dict[tuple[str, str], list[tuple[dict, float]]] = {}
    for comp in mk["companies"]:
        m = _company_month(mk, comp)
        if not m:
            continue
        for (p, _market) in comp["series"]:
            t = _tons(comp, p, m)
            if t > 0:
                lst = by_prod.setdefault((p, m), [])
                if all(c["ticker"] != comp["ticker"] for c, _ in lst):
                    lst.append((comp, t))
    across = [(k, v) for k, v in by_prod.items() if len(v) >= 3]
    if across:
        (p, m), rows = pick(rng, across)
        rows = sorted(rows, key=lambda r: -r[1])[:4]
        if rows[0][1] < rows[1][1] * 1.05:
            return None
        spec = base("volume_leader", "companies", d, p)
        spec["prompt_fa"] = (f"در {fa.month_name(m)}، کدام شرکت بیشترین فروش {mk['names'][p]} "
                             "(تن) را داشت؟")
        spec["explanation_fa"] = "، ".join(f"{c['name_fa']} {fa.tons(t)}" for c, t in rows) + "."
        spec["reveal_chart"] = _tons_chart(mk, [(c["ticker"], c["name_fa"], c, p)
                                                for c, _ in rows], m)
        spec["provenance"] = [_codal_ref(c["ticker"], m, p) for c, _ in rows]
        opts = [(c["name_fa"], i == 0) for i, (c, _) in enumerate(rows)]
        return finish(rng, spec, opts, order="shuffle")
    cands = []
    for comp in mk["companies"]:
        m = _company_month(mk, comp)
        if not m:
            continue
        prods = sorted(set(comp["reported"].get(m, [])) |
                       {p for (p, _), dd in comp["series"].items() if m in dd})
        rows = sorted(((p, _tons(comp, p, m)) for p in prods), key=lambda r: -r[1])
        if len(rows) >= 3 and rows[0][1] > 0 and rows[0][1] >= rows[1][1] * 1.05:
            cands.append((comp, m, rows[:4]))
    if not cands:
        return None
    comp, m, rows = pick(rng, cands)
    best = rows[0][0]
    spec = base("volume_leader", "companies", d, f"{comp['ticker']}:{best}")
    spec["prompt_fa"] = (f"{comp['name_fa']} در {fa.month_name(m)} از کدام محصول بیشترین فروش "
                         "(تن، داخلی و صادراتی) را داشت؟")
    spec["explanation_fa"] = ("فروش: " + "، ".join(f"{mk['names'][p]} {fa.tons(t)}"
                                                   for p, t in rows) +
                              ". محصولی که تولید می‌شود ولی فروخته نمی‌شود، خوراک مرحله بعدی همان "
                              "کارخانه است.")
    spec["reveal_chart"] = _tons_chart(mk, [(p, mk["names"][p], comp, p) for p, _ in rows], m)
    spec["provenance"] = [_codal_ref(comp["ticker"], m)]
    spec["opportunity_id"] = opportunity_for(mk, ticker=comp["ticker"], product=best, ym=m)
    opts = [(mk["names"][p], p == best) for p, _ in rows]
    return finish(rng, spec, opts, order="shuffle")


def t_volume_yoy(mk, rng, d, ctx):
    rows = []
    for comp in mk["companies"]:
        m = _company_month(mk, comp)
        if not m:
            continue
        ly = prev_ym(m, 12)
        for (p, market), dd in comp["series"].items():
            if m in dd and ly in dd and dd[m]["qty"] >= 1000:
                ch = (dd[m]["qty"] / dd[ly]["qty"] - 1) * 100
                if abs(abs(ch) - 15) >= 3:
                    rows.append((comp, p, market, m, ch))
    if not rows:
        return None
    comp, p, market, m, ch = pick(rng, rows)
    dd = comp["series"][(p, market)]
    ly = prev_ym(m, 12)
    mk_fa = "داخلی" if market == "domestic" else "صادراتی"
    spec = base("volume_yoy", "companies", d, f"{comp['ticker']}:{p}")
    spec["prompt_fa"] = (f"فروش {mk_fa} {mk['names'][p]} {comp['name_fa']} در {fa.month_name(m)} "
                         f"نسبت به {fa.month_name(ly)} چطور بود؟")
    spec["explanation_fa"] = (f"{fa.tons(dd[m]['qty'])} در برابر {fa.tons(dd[ly]['qty'])} "
                              f"({fa.pct(ch, 0, sign=True)}). مقایسه با همان ماه پارسال اثر فصل را "
                              "حذف می‌کند.")
    qty = {k: e["qty"] for k, e in dd.items()}
    spec["chart"] = chart(mk, [("qty", "فروش (تن)", qty)], prev_ym(m), 12, "ton", nd=0)
    spec["reveal_chart"] = chart(mk, [("qty", "فروش (تن)", qty)], m, 13, "ton", nd=0)
    spec["provenance"] = [_codal_ref(comp["ticker"], m, p), _codal_ref(comp["ticker"], ly, p)]
    spec["opportunity_id"] = opportunity_for(mk, ticker=comp["ticker"], product=p, ym=m)
    return finish(rng, spec, _three_way(ch, 15.0, ("بیش از ۱۵٪ بیشتر",
                                                   "تقریباً همان (کمتر از ۱۵٪ تغییر)",
                                                   "بیش از ۱۵٪ کمتر")))


def t_company_rate_gap(mk, rng, d, ctx):
    rows = _rate_rows(mk)
    if not rows:
        return None
    comp, p, m, gap = pick(rng, rows, [3.0 if r[1] in ("billet", "slab") else 1.0
                                       for r in rows])

    def fmt(v: float) -> str:
        if abs(v) < 0.5:
            return "تقریباً برابر بورس"
        return f"{fa.pct(abs(v), 0)} {'بالاتر' if v > 0 else 'پایین‌تر'} از بورس"

    step = 3.0
    c = round(gap)
    ci = rng.randrange(4)
    vals = [c + (k - ci) * step for k in range(4)]
    opts = [(fmt(v), k == ci) for k, v in enumerate(vals)]
    if len({o[0] for o in opts}) < 4:
        return None
    d_ = comp["series"][(p, "domestic")]
    spec = base("company_rate_gap", "companies", d, f"{comp['ticker']}:{p}")
    spec["prompt_fa"] = (f"نرخ فروش داخلی {mk['names'][p]} {comp['name_fa']} در "
                         f"{fa.month_name(m)} حدوداً چقدر با میانگین بورس کالا فاصله داشت؟")
    spec["explanation_fa"] = (f"کدال {fa.toman_kg(d_[m]['rate'])} و بورس "
                              f"{fa.toman_kg(mk['prices'][p][m])}؛ فاصله "
                              f"{fa.pct(gap, 1, sign=True)}.")
    spec["reveal_chart"] = chart(mk, [("codal", f"نرخ کدال {comp['name_fa']}",
                                       {k: e["rate"] for k, e in d_.items()}),
                                      ("ime", "میانگین بورس کالا", mk["prices"][p])], m, 12,
                                 "rial_per_ton", nd=0)
    spec["provenance"] = [_codal_ref(comp["ticker"], m, p), _price_ref(p, m)]
    spec["opportunity_id"] = opportunity_for(mk, ticker=comp["ticker"], product=p, ym=m)
    return finish(rng, spec, opts)


# --- fx ------------------------------------------------------------------------------

def _fx_ref(kind: str, m: str) -> dict:
    return {"kind": "fx", "fx": kind, "ym": m}


def t_fx_month(mk, rng, d, ctx):
    f = mk["fxm"]["free"]
    m = change_month({"free": f}, mk)
    if not m:
        return None
    prev = prev_ym(m)
    ch = (f[m] / f[prev] - 1) * 100
    if abs(abs(ch) - 2) < 0.4:
        return None
    spec = base("fx_month", "fx", d, "usd_free")
    spec["prompt_fa"] = (f"میانگین دلار آزاد در {fa.month_name(m)} نسبت به {fa.month_name(prev)} "
                         "چطور بود؟")
    spec["explanation_fa"] = (f"از {fa.toman(f[prev])} به {fa.toman(f[m])} "
                              f"({fa.pct(ch, 1, sign=True)}). دلار گران‌تر معمولاً قیمت ریالی "
                              "فولاد صادراتی را بالا می‌کشد.")
    spec["chart"] = chart(mk, [("free", "دلار آزاد", f)], prev, 12, "rial", nd=0)
    spec["reveal_chart"] = chart(mk, [("free", "دلار آزاد", f)], m, 12, "rial", nd=0)
    spec["provenance"] = [_fx_ref("free", m), _fx_ref("free", prev)]
    return finish(rng, spec, _three_way(ch, 2.0, ("بیش از ۲٪ گران‌تر شد",
                                                  "تقریباً ثابت ماند (کمتر از ۲٪ تغییر)",
                                                  "بیش از ۲٪ ارزان‌تر شد")))


def t_fx_gap(mk, rng, d, ctx):
    f, n = mk["fxm"]["free"], mk["fxm"]["nima"]
    gap = {m: (f[m] / n[m] - 1) * 100 for m in f if n.get(m)}
    m = change_month({"gap": gap}, mk)
    if not m:
        return None
    prev = prev_ym(m)
    dg = gap[m] - gap[prev]
    if abs(abs(dg) - 1) < 0.3:
        return None
    spec = base("fx_gap", "fx", d, "usd_gap")
    spec["prompt_fa"] = (f"فاصله دلار آزاد و نیما در {fa.month_name(m)} نسبت به "
                         f"{fa.month_name(prev)} چه تغییری کرد؟")
    spec["explanation_fa"] = (f"فاصله از {fa.pct(gap[prev], 1)} به {fa.pct(gap[m], 1)} رسید. "
                              "فاصله بیشتر یعنی صادرکننده‌ای که ارزش را نیمایی می‌فروشد، کمتر "
                              "می‌گیرد.")
    spec["chart"] = chart(mk, [("gap_pct", "فاصله آزاد و نیما (٪)", gap)], prev, 12, "pct", nd=2)
    spec["reveal_chart"] = chart(mk, [("gap_pct", "فاصله آزاد و نیما (٪)", gap)], m, 12, "pct",
                                 nd=2)
    spec["provenance"] = [_fx_ref("free", m), _fx_ref("nima", m)]
    return finish(rng, spec, _three_way(dg, 1.0, ("بیشتر شد (بیش از ۱ واحد)",
                                                  "تقریباً ثابت ماند",
                                                  "کمتر شد (بیش از ۱ واحد)")))


def t_billet_usd(mk, rng, d, ctx):
    f = mk["fxm"]["free"]
    cands = [p for p in ("billet", "rebar", "hrc") if p in mk["prices"]]
    rows = []
    for p in cands:
        m = level_month({p: {k: v for k, v in mk["prices"][p].items() if f.get(k)}}, mk)
        if m:
            rows.append((p, m))
    if not rows:
        return None
    p, m = pick(rng, rows, [3.0 if r[0] == "billet" else 1.0 for r in rows])
    usd = mk["prices"][p][m] / f[m]
    step = nice(usd * 0.07)
    opts = _numeric(rng, usd, step, lambda v: f"حدود {fa.num(v)} دلار در تن")
    if not opts:
        return None
    name = mk["names"][p]
    spec = base("billet_usd", "fx", d, p)
    spec["prompt_fa"] = (f"میانگین قیمت {name} بورس کالا در {fa.month_name(m)} با دلار آزاد همان "
                         "ماه حدوداً چند دلار در تن بود؟")
    spec["explanation_fa"] = (f"{fa.toman_kg(mk['prices'][p][m])} ÷ دلار {fa.toman(f[m])} ≈ "
                              f"{fa.num(usd)} دلار در تن. قیمت دلاری نشان می‌دهد فولاد داخلی نسبت "
                              "به بازار جهانی ارزان است یا گران.")
    usd_series = {k: v / f[k] for k, v in mk["prices"][p].items() if f.get(k)}
    spec["reveal_chart"] = chart(mk, [(p, f"{name} (دلار در تن)", usd_series)], m, 12,
                                 "usd_per_ton", nd=1)
    spec["provenance"] = [_price_ref(p, m), _fx_ref("free", m)]
    spec["opportunity_id"] = opportunity_for(mk, product=p, ym=m)
    return finish(rng, spec, opts)


def t_fx_estimate(mk, rng, d, ctx):
    f = mk["fxm"]["free"]
    m = level_month({"free": f}, mk)
    if not m:
        return None
    v = f[m] / 10  # toman
    step = nice(v * 0.04)
    opts = _numeric(rng, v, step, lambda x: f"حدود {fa.num(x)} تومان")
    if not opts:
        return None
    spec = base("fx_estimate", "fx", d, "usd_free")
    spec["prompt_fa"] = f"میانگین دلار آزاد در {fa.month_name(m)} حدوداً چند تومان بود؟"
    spec["explanation_fa"] = f"میانگین دلار آزاد در {fa.month_name(m)} {fa.toman(f[m])} بود."
    spec["reveal_chart"] = chart(mk, [("free", "دلار آزاد", f)], m, 12, "rial", nd=0)
    spec["provenance"] = [_fx_ref("free", m)]
    return finish(rng, spec, opts)


# --- registry ------------------------------------------------------------------------

Template = Callable[[dict, random.Random, int, dict], dict | None]

TEMPLATES: list[tuple[str, str, int, Template]] = [
    ("price_direction", "prices", 1, t_price_direction),
    ("moved_most", "prices", 2, t_moved_most),
    ("price_range", "prices", 2, t_price_range),
    ("price_range", "prices", 3, t_price_range),
    ("ratio_vs_mean", "ratios", 1, t_ratio_vs_mean),
    ("nearest_band", "ratios", 2, t_nearest_band),
    ("ratio_estimate", "ratios", 3, t_ratio_estimate),
    ("spread_sign", "margins", 1, t_spread_sign),
    ("top_spread", "margins", 2, t_top_spread),
    ("what_if_input", "margins", 3, t_what_if_input),
    ("sold_vs_ime", "companies", 1, t_sold_vs_ime),
    ("volume_leader", "companies", 2, t_volume_leader),
    ("volume_yoy", "companies", 2, t_volume_yoy),
    ("company_rate_gap", "companies", 3, t_company_rate_gap),
    ("fx_month", "fx", 1, t_fx_month),
    ("fx_gap", "fx", 2, t_fx_gap),
    ("billet_usd", "fx", 3, t_billet_usd),
    ("fx_estimate", "fx", 3, t_fx_estimate),
]


def templates_for(area: str, max_d: int, min_d: int = 1) -> list[tuple[str, str, int, Template]]:
    return [t for t in TEMPLATES if t[1] == area and min_d <= t[2] <= max_d]


def by_name(name: str) -> list[tuple[str, str, int, Template]]:
    return [t for t in TEMPLATES if t[0] == name]
