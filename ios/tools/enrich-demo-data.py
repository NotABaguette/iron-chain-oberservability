#!/usr/bin/env python3
"""Makes the iOS demo bundle (demo.json) richer for the analytics screens.

The web mock prices every product as a fixed multiple of the billet price plus small noise, so
ratios are almost constant, chain links move in lock-step and there is no seasonality. This script
starts from that exported bundle and rebuilds the monthly product prices with a deterministic,
internally consistent market model (DEMO DATA, not real prices):

  price(product, t) = billet_anchor(t) * base_ratio(product)
                      * exp(cycle)            common steel cycle
                      * exp(idio)             AR(1) idiosyncratic deviation per chain stage
                      * (1 + seasonality)     Jalali-month seasonality
                      * pass-through of the free-dollar change with a lag per stage
                      * a few injected shocks / data glitches (for anomaly detection)

Downstream prices follow upstream ones with a lag, and margins/ratios/overview are recomputed from
the new prices with the same formulas as the mock. Gaps (null) in the original data are kept.
Usage: python3 ios/tools/enrich-demo-data.py [path/to/demo.json]
"""
import json, math, random, sys, os

path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), '..', 'IronChain', 'Resources', 'DemoData', 'demo.json')
d = json.load(open(path, encoding='utf-8'))

STAGE = {'ore': 0, 'concentrate': 1, 'pellet': 2, 'dri': 3, 'hbi': 3, 'scrap': 3,
         'billet': 4, 'slab': 4, 'rebar': 5, 'beam': 5, 'sections': 5, 'wire_rod': 5,
         'hrc': 5, 'crc': 6, 'galvanized': 7, 'pipe': 6}
SEASON = {1: -0.035, 2: -0.01, 3: 0.015, 4: 0.02, 5: 0.01, 6: 0.0, 7: 0.005, 8: -0.005, 9: 0.0, 10: 0.01, 11: 0.005, 12: -0.015}
BETA = [0.55, 0.62, 0.68, 0.78, 0.88, 0.9, 0.92, 0.92]  # FX pass-through by stage


def month_of(x):
    return int(x.split('/')[1])


prices = d['prices_ime_rial_month']
X = prices['x']
T = len(X)
fx = d['fx_month']
fx_by_month = {x[:7]: v for x, v in zip(fx['x'], fx['series'][[s['key'] for s in fx['series']].index('free')]['data'])}
FX = [fx_by_month.get(m) for m in X]

rng = random.Random(14040915)

# common cycle (log)
cycle = [0.07 * math.sin(2 * math.pi * t / 26 + 0.8) for t in range(T)]
# idiosyncratic AR(1) per stage, upstream stages lead
idio = {}
for s in range(8):
    r = random.Random(1000 + s)
    v, out = 0.0, []
    for t in range(T):
        v = 0.82 * v + r.gauss(0, 0.035)
        out.append(v)
    idio[s] = out

# FX impulse with pass-through and lag: cumulative effect of dollar changes over the last months
fxret = [0.0] + [math.log(FX[t] / FX[t - 1]) if FX[t] and FX[t - 1] else 0.0 for t in range(1, T)]
fxlevel = []
acc = 0.0
for t in range(T):
    acc += fxret[t]
    fxlevel.append(acc)


def factor(product, t):
    s = STAGE.get(product, 4)
    lag = min(s, 3)
    up = idio[max(s - 1, 0)][max(t - 1, 0)] if s > 0 else 0.0
    idv = 0.55 * idio[s][t] + 0.45 * up
    fxl = fxlevel[max(t - lag, 0)] - fxlevel[t]
    seas = SEASON[month_of(X[t])] * (1.3 if s >= 5 else 0.8)
    return math.exp(cycle[t] + idv + BETA[s] * fxl) * (1 + seas)


# shocks (real market events) and one data glitch
SHOCKS = {('rebar', 44): 1.14, ('ore', 30): 0.86, ('dri', 52): 1.10, ('hrc', 20): 1.12, ('concentrate', 37): 0.80}

orig = {}
for key in list(d.keys()):
    if key.startswith('prices_') and key.endswith('_month'):
        orig[key] = {s['key']: list(s['data']) for s in d[key]['series']}

new_rial = {}
for src in ['ime', 'codal', 'bazaar']:
    key = 'prices_%s_rial_month' % src
    if key not in d:
        continue
    for s in d[key]['series']:
        p = s['key']
        out = []
        for t, v in enumerate(s['data']):
            if v is None:
                out.append(None)
                continue
            f = factor(p, t) * SHOCKS.get((p, t), 1.0)
            out.append(round(v * f))
        s['data'] = out
        new_rial[(src, p)] = out

# USD prices = rial / free dollar of that month
for src in ['ime', 'codal', 'bazaar']:
    kr, ku = 'prices_%s_rial_month' % src, 'prices_%s_usd_month' % src
    if ku not in d:
        continue
    rmap = {s['key']: s['data'] for s in d[kr]['series']}
    for s in d[ku]['series']:
        rr = rmap.get(s['key'], [])
        s['data'] = [None if (i >= len(rr) or rr[i] is None or not FX[i]) else round(rr[i] / FX[i], 1) for i in range(len(s['data']))]

# daily series: scale each day by its month's factor
for key in list(d.keys()):
    if key.startswith('prices_') and key.endswith('_day'):
        src = key.split('_')[1]
        if src == 'global':
            continue
        rmap = {s['key']: s['data'] for s in d.get('prices_%s_rial_month' % src, {'series': []})['series']}
        omap = orig.get('prices_%s_rial_month' % src, {})
        unit = d[key]['unit']
        for s in d[key]['series']:
            out = []
            for day, v in zip(d[key]['x'], s['data']):
                m = day[:7]
                if v is None or m not in X:
                    out.append(v); continue
                t = X.index(m)
                o = omap.get(s['key'], [None] * T)[t]
                n = rmap.get(s['key'], [None] * T)[t]
                out.append(v if not o or n is None else round(v * n / o, 1 if unit == 'usd' else 0))
            s['data'] = out

# ratios to reference: product price / reference value (reference = codal billet etc., unchanged)
for key in list(d.keys()):
    if key.startswith('ratios_ref_'):
        _, _, src, ref = key.split('_', 3)
        rr = d[key]
        refp = d['prices_%s_rial_month' % src]
        billet = {s['key']: s['data'] for s in refp['series']}
        for s in rr['series']:
            prod = billet.get(s['key'])
            if prod is None:
                continue
            out = []
            for i, ym in enumerate(rr['x']):
                t = X.index(ym) if ym in X else None
                old = s['data'][i]
                if old is None or t is None or prod[t] is None:
                    out.append(old); continue
                # old ratio = old product / ref  →  ref = old product / old ratio
                op = orig['prices_%s_rial_month' % src][s['key']][t]
                if not op:
                    out.append(old); continue
                refv = op / old
                out.append(round(prod[t] / refv, 4))
            s['data'] = out

# margins recomputed from the new prices (same formulas as the web mock)
meta = d['meta']
links = {l['code']: l for l in meta['links']}
tar = d.get('admin_tariffs', [])


def tariff(carrier, ym):
    rows = sorted([r for r in tar if r['carrier'] == carrier and r['ym'] <= ym], key=lambda r: r['ym'], reverse=True)
    return rows[0]['rial_per_unit'] if rows else (12000 if carrier == 'gas' else 6000)


def price(src, p, ym):
    for s_ in (src, 'ime'):
        arr = new_rial.get((s_, p))
        if arr is not None and ym in X and arr[X.index(ym)] is not None:
            return arr[X.index(ym)]
    return None


for key in list(d.keys()):
    if key.startswith('margins_'):
        _, src, method, unit = key.split('_')
        mg = d[key]
        for l in mg['links']:
            L = links.get(l['code'])
            if not L:
                continue
            for i, ym in enumerate(mg['x']):
                out = price(src, L['output'], ym)
                cost, ok = 0.0, True
                for inp in L['inputs']:
                    pv = price(src, inp['product'], ym)
                    if pv is None:
                        ok = False
                        break
                    cost += pv * inp['tons_per_ton']
                if out is None or not ok or l['spread'][i] is None:
                    continue
                spread = out - cost
                energy = l['energy'][i]
                if energy is None:
                    continue
                if unit == 'usd':
                    fxv = FX[X.index(ym)]
                    spread_u, energy_u = spread / fxv, energy
                    margin = spread_u - energy_u
                    l['spread'][i] = round(spread_u, 1)
                    l['margin'][i] = round(margin, 1)
                else:
                    margin = spread - energy
                    l['spread'][i] = round(spread)
                    l['margin'][i] = round(margin)
                l['margin_pct'][i] = round(margin / (out / (FX[X.index(ym)] if unit == 'usd' else 1)) * 100, 2)

# overview nodes and links from the new series
for key in list(d.keys()):
    if not key.startswith('overview_'):        continue
    parts = key.split('_'); src, unit, method = parts[1], parts[-1], parts[-2]; ref = '_'.join(parts[2:-2])
    ov = d[key]
    pm = {s['key']: s['data'] for s in d['prices_%s_%s_month' % (src, unit)]['series']}
    pr = {s['key']: s['data'] for s in d['prices_%s_rial_month' % src]['series']}
    for n in ov['nodes']:
        arr = pm.get(n['product'])
        if not arr or not n.get('price_ym') or n['price_ym'] not in X:
            continue
        t = X.index(n['price_ym'])
        if arr[t] is None:
            continue
        n['price'] = arr[t]
        if t > 0 and arr[t - 1]:
            n['change_pct'] = round((arr[t] / arr[t - 1] - 1) * 100, 1)
        rr = d.get('ratios_ref_%s_%s' % (src, ref))
        if rr and n['price_ym'] in rr['x']:
            s = next((s for s in rr['series'] if s['key'] == n['product']), None)
            if s:
                n['ratio_to_ref'] = s['data'][rr['x'].index(n['price_ym'])]
    mg = d.get('margins_%s_%s_%s' % (src, method, unit))
    if mg:
        for l in ov['links']:
            m = next((m for m in mg['links'] if m['code'] == l['code']), None)
            if m and l.get('ym') in mg['x']:
                i = mg['x'].index(l['ym'])
                l['spread'], l['energy_cost'], l['margin'], l['margin_pct'] = m['spread'][i], m['energy'][i], m['margin'][i], m['margin_pct'][i]

# Codal company reports: company-specific pricing drift and seasonality so peer comparison is meaningful
for key in list(d.keys()):
    if key.startswith('codal_company_'):
        c = d[key]
        r = random.Random(hash(c['ticker']) % 100000)
        drift = r.uniform(-0.004, 0.004)
        amp = r.uniform(0.6, 1.4)
        level = r.uniform(0.96, 1.04)
        for p in c['products']:
            for i, ym in enumerate(c['x']):
                f = level * math.exp(drift * i) * (1 + SEASON[month_of(ym)] * amp + 0.015 * r.uniform(-1, 1))
                if p['rate'][i] is not None:
                    p['rate'][i] = round(p['rate'][i] * f)
                if p['amount'][i] is not None:
                    p['amount'][i] = round(p['amount'][i] * f)
                g = 1 + 0.06 * math.sin(2 * math.pi * (month_of(ym) - 3) / 12) * amp
                for fld in ('sales_qty', 'prod_qty'):
                    if p[fld][i] is not None:
                        p[fld][i] = round(p[fld][i] * g)

json.dump(d, open(path, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
print('enriched', path)
