#!/usr/bin/env python3
"""Writes the demo game data and the mobile-endpoint test fixtures.

  ios/IronChain/Resources/DemoData/game.json   demo mode's game (DemoGame.swift)
  ios/IronChainTests/Fixtures/backend/*.json   hand-made responses for the mobile endpoints

The Persian content below is written by hand; every number and series is taken from demo.json
(the web mock, enriched by enrich-demo-data.py) so the game agrees with the rest of the demo:
the game day is 1405/09/15, the last IME / FX day in demo.json, a Sunday (game week from
Saturday 1405/09/14). DEMO DATA, not real prices.

game.json is keyed by endpoint like Endpoint.cacheKey ("/game/today", "/opportunities", ...),
plus `_answers`, `_provenance` and `_placement` (see DemoGame.swift). It can be replaced by
responses captured from the real backend in the same format.

Usage: python3 ios/tools/make-game-demo.py
"""
import copy, json, os

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
DEMO = os.path.join(ROOT, 'IronChain', 'Resources', 'DemoData', 'demo.json')
OUT = os.path.join(ROOT, 'IronChain', 'Resources', 'DemoData', 'game.json')
FIX = os.path.join(ROOT, 'IronChainTests', 'Fixtures', 'backend')

d = json.load(open(DEMO, encoding='utf-8'))
DAY, WEEK, NEXT_WEEK = '1405/09/15', '1405/09/14', '1405/09/21'
NOW = '2026-12-06T05:00:00Z'          # 08:30 Tehran on 1405/09/15
CLOSES_WEEK = '2026-12-11T20:29:59Z'  # Friday 1405/09/20 23:59:59 Tehran
CLOSES_DAY = '2026-12-06T20:29:59Z'


def series(key, name):
    s = d[key]
    return s['x'], {k['key']: k['data'] for k in s['series']}


mx, M = series('prices_ime_rial_month', 'm')
dx, D = series('prices_ime_rial_day', 'd')
fx_dx, FXD = series('fx_day', 'f')
fx_mx, FXM = series('fx_month', 'f')
rx, R = series('ratios_ref_ime_codal_domestic', 'r')
mg = d['margins_ime_norm_rial']
MG = {l['code']: l for l in mg['links']}
I8 = mx.index('1405/08')


def last(xs, data, n):
    return {'x': xs[-n:], 'data': data[-n:]}


def upto(xs, data, end, n):
    i = xs.index(end) + 1
    return {'x': xs[max(0, i - n):i], 'data': data[max(0, i - n):i]}


def r4(v):
    return None if v is None else round(v, 4)


def ratio_series(a, b, end='1405/08', n=24):
    i = mx.index(end) + 1
    xs = mx[i - n:i]
    return {'x': xs, 'data': [r4(M[a][k] / M[b][k]) if M[a][k] and M[b][k] else None for k in range(i - n, i)], 'unit': 'ratio'}


def margin_series(code, n=24):
    i = mg['x'].index('1405/08') + 1
    return {'x': mg['x'][i - n:i], 'data': MG[code]['margin_pct'][i - n:i], 'unit': 'pct'}


def avg(vals):
    vals = [v for v in vals if v is not None]
    return round(sum(vals) / len(vals)) if vals else None


def day_avg(key, days):
    return avg([D[key][dx.index(x)] for x in days if x in dx])


this_week = [x for x in dx if '1405/09/14' <= x <= '1405/09/20']
billet_base = day_avg('billet', this_week)
rebar_base = day_avg('rebar', this_week)
hrc_base = day_avg('hrc', this_week)
conc_base = day_avg('concentrate', this_week)
usd_today = FXD['free'][fx_dx.index(DAY)]
billet_today = D['billet'][dx.index(DAY)]

# ------------------------------------------------------------------ provenance references
P = {
    'rebar_price': {'kind': 'price', 'product': 'rebar', 'source': 'ime', 'ym': '1405/08'},
    'billet_price': {'kind': 'price', 'product': 'billet', 'source': 'ime', 'ym': '1405/08'},
    'billet_day': {'kind': 'price', 'product': 'billet', 'source': 'ime', 'day': DAY},
    'fx_day': {'kind': 'fx', 'fx': 'free', 'day': DAY},
    'fakhouz': {'kind': 'codal', 'ticker': 'فخوز', 'ym': '1405/08', 'product': 'billet'},
    'rebar_ratio': {'kind': 'ratio', 'product': 'rebar', 'ref': 'codal_domestic', 'source': 'ime', 'ym': '1405/08'},
    'pellet_ratio': {'kind': 'ratio', 'product': 'pellet', 'ref': 'codal_domestic', 'source': 'ime', 'ym': '1405/08'},
    'scrap_dri': {'kind': 'ratio', 'product': 'scrap', 'b': 'dri', 'source': 'ime', 'ym': '1405/08'},
    'billet_dri': {'kind': 'ratio', 'product': 'billet', 'b': 'dri', 'source': 'ime', 'ym': '1405/08'},
    'dri_billet_margin': {'kind': 'margin', 'link': 'dri_to_billet', 'method': 'norm', 'source': 'ime', 'ym': '1405/08'},
    'crc_margin': {'kind': 'margin', 'link': 'hrc_to_crc', 'method': 'norm', 'source': 'ime', 'ym': '1405/08'},
    'rebar_margin': {'kind': 'margin', 'link': 'billet_to_rebar', 'method': 'norm', 'source': 'ime', 'ym': '1405/08'},
    'bazaar_rebar': {'kind': 'price', 'product': 'rebar', 'source': 'bazaar', 'ym': '1405/08'},
}


def qs(ref):
    return '&'.join(k + '=' + str(ref[k]) for k in sorted(ref))


# ------------------------------------------------------------------ brief cards
cards = [
    {'id': 'recap-1405/09/15', 'kind': 'recap', 'title_fa': 'پیش‌بینی هفته قبل: برد',
     'line_fa': 'شمش بورس را «بالا» زده بودی و میانگین هفته ۱۲٫۴٪ بالا رفت؛ ۲۰ امتیاز لیگ گرفتی.',
     'value': None, 'unit': None, 'change_pct': 12.4, 'tone': 'up', 'spark': None,
     'extra': {'prediction_id': 'pred-38', 'points': 20}, 'provenance': None, 'opportunity_id': None},
    {'id': 'mood-1405/09/15', 'kind': 'mood', 'title_fa': 'حال بازار امروز',
     'line_fa': 'از ۱۵ محصول بورس کالا، ۹ محصول نسبت به هفته قبل گران‌تر، ۴ ارزان‌تر و ۲ بدون تغییر معامله شدند.',
     'value': None, 'unit': None, 'change_pct': None, 'tone': 'up', 'spark': None,
     'extra': {'up': 9, 'down': 4, 'flat': 2}, 'provenance': None, 'opportunity_id': None},
    {'id': 'mover-billet', 'kind': 'mover', 'title_fa': 'شمش بورس کالا',
     'line_fa': 'آخرین معامله ۷۸۱٫۲ میلیون ریال؛ از ابتدای آذر حدود ۱۴٪ بالاتر از میانگین آبان.',
     'value': billet_today, 'unit': 'rial_per_ton', 'change_pct': 0.5, 'tone': 'up',
     'spark': dict(last(dx, D['billet'], 20), unit='rial_per_ton'),
     'extra': {}, 'provenance': P['billet_day'], 'opportunity_id': None},
    {'id': 'opp-rebar', 'kind': 'opportunity', 'title_fa': 'فرصت: میلگرد زیر کف رسمی',
     'line_fa': 'میلگرد ۹۴٫۶٪ نرخ شمش فخوز است؛ دستورالعمل ۱۱۱ تا ۱۲۰٪ می‌گوید. ارزان‌ترین ۱۲٪ تاریخ خودش.',
     'value': 0.946, 'unit': 'ratio', 'change_pct': -16.7, 'tone': 'up',
     'spark': dict(upto(rx, R['rebar'], '1405/08', 12), unit='ratio'),
     'extra': {'score': 87}, 'provenance': P['rebar_ratio'], 'opportunity_id': 'cheap_vs_chain:rebar:1405/08'},
    {'id': 'fx-free', 'kind': 'fx', 'title_fa': 'دلار آزاد',
     'line_fa': '۲٬۹۳۴٬۰۰۰ ریال؛ ۰٫۴٪ بالاتر از دیروز. شکاف با نیما ۴۸٫۸٪ است.',
     'value': usd_today, 'unit': 'rial', 'change_pct': 0.4, 'tone': 'neutral',
     'spark': dict(last(fx_dx, FXD['free'], 15), unit='rial'),
     'extra': {'gap_pct': 48.8}, 'provenance': P['fx_day'], 'opportunity_id': None},
    {'id': 'fact-margin', 'kind': 'fact', 'title_fa': 'حاشیه فولادسازی کمترین در ۲ سال',
     'line_fa': 'شمش‌سازی از آهن اسفنجی در آبان ۲۹٫۲٪ حاشیه داشت؛ ۵٫۷ واحد درصد کمتر از مهر.',
     'value': 29.19, 'unit': 'pct', 'change_pct': None, 'tone': 'warn',
     'spark': margin_series('dri_to_billet', 14),
     'extra': {'link': 'dri_to_billet'}, 'provenance': P['dri_billet_margin'], 'opportunity_id': 'margin_swing:dri_to_billet:1405/08'},
    {'id': 'warn-stale', 'kind': 'warning', 'title_fa': 'بازار آزاد و جهانی عقب‌اند',
     'line_fa': 'آخرین قیمت بازار آزاد ۲۰ آبان و جهانی ۳۰ مهر است؛ این دو منبع در فرصت‌های امروز نیامده‌اند.',
     'value': None, 'unit': None, 'change_pct': None, 'tone': 'warn', 'spark': None,
     'extra': {'sources': ['bazaar', 'global']}, 'provenance': None, 'opportunity_id': None},
]

# ------------------------------------------------------------------ questions
def chart_prices(keys, end='1405/08', n=6):
    i = mx.index(end) + 1
    names = {p['code']: p['name_fa'] for p in d['meta']['products']}
    return {'x': mx[i - n:i], 'series': [{'key': k, 'name_fa': names[k], 'data': M[k][i - n:i]} for k in keys], 'unit': 'rial_per_ton'}


def chart_ratio(key, end, n=8):
    i = rx.index(end) + 1
    return {'x': rx[i - n:i], 'series': [{'key': key, 'name_fa': 'نسبت به شمش فخوز', 'data': R[key][i - n:i]}], 'unit': 'ratio'}


def chart_margins(codes, n=6):
    i = mg['x'].index('1405/08') + 1
    return {'x': mg['x'][i - n:i], 'series': [{'key': c, 'name_fa': MG[c]['name_fa'], 'data': MG[c]['margin_pct'][i - n:i]} for c in codes], 'unit': 'pct'}


def opts(*labels):
    return [{'key': k, 'label_fa': l} for k, l in zip('abcd', labels)]


daily = [
    {'id': 'd-1405/09/15-1', 'round': 'daily', 'skill': 'prices', 'difficulty': 1, 'template': 'biggest_drop',
     'prompt_fa': 'کدام محصول در آبان ۱۴۰۵ بیشترین افت ماهانه قیمت را در بورس کالا داشت؟',
     'options': opts('شمش', 'میلگرد', 'ورق گرم', 'قراضه'), 'time_limit_s': 20, 'chart': None},
    {'id': 'd-1405/09/15-2', 'round': 'daily', 'skill': 'ratios', 'difficulty': 2, 'template': 'ratio_band',
     'prompt_fa': 'نسبت گندله به نرخ شمش فخوز در آبان چقدر بود؟ سقف رسمی ۲۳٫۵٪ است.',
     'options': opts('۱۸ تا ۲۰ درصد', '۲۰ تا ۲۲ درصد', '۲۲ تا ۲۴ درصد', 'بالای ۲۴ درصد'), 'time_limit_s': 25,
     'chart': chart_ratio('pellet', '1405/07', 8)},
    {'id': 'd-1405/09/15-3', 'round': 'daily', 'skill': 'margins', 'difficulty': 3, 'template': 'margin_change',
     'prompt_fa': 'حاشیه سود کدام حلقه زنجیره در آبان نسبت به مهر بیشتر شد؟',
     'options': opts('فولادسازی (شمش)', 'نورد میلگرد', 'نورد سرد', 'فولادسازی (اسلب)'), 'time_limit_s': 30, 'chart': None},
]
boss = [
    {'id': 'b-1405/09/14-1', 'round': 'boss', 'skill': 'fx', 'difficulty': 3, 'template': 'fx_gap',
     'prompt_fa': 'شکاف دلار آزاد و نیما در آذر ۱۴۰۵ حدوداً چند درصد است؟',
     'options': opts('۳۸ درصد', '۴۹ درصد', '۵۸ درصد', '۶۵ درصد'), 'time_limit_s': 20, 'chart': None},
    {'id': 'b-1405/09/14-2', 'round': 'boss', 'skill': 'companies', 'difficulty': 3, 'template': 'codal_vs_ime',
     'prompt_fa': 'فولاد خوزستان در آبان شمش داخلی را چند درصد بالاتر از میانگین بورس کالا فروخت؟',
     'options': opts('حدود ۵ درصد', 'حدود ۱۲ درصد', 'حدود ۲۰ درصد', 'حدود ۳۰ درصد'), 'time_limit_s': 25, 'chart': None},
    {'id': 'b-1405/09/14-3', 'round': 'boss', 'skill': 'ratios', 'difficulty': 3, 'template': 'percentile',
     'prompt_fa': 'نسبت قراضه به آهن اسفنجی الان در کدام بخش تاریخ خودش است؟',
     'options': opts('پایین‌ترین ۱۰ درصد', 'حوالی میانه', 'بالاترین ۱۵ درصد', 'دقیقاً روی میانگین'), 'time_limit_s': 25, 'chart': None},
    {'id': 'b-1405/09/14-4', 'round': 'boss', 'skill': 'margins', 'difficulty': 3, 'template': 'margin_change',
     'prompt_fa': 'حاشیه کدام حلقه در آبان بیشترین افت را نسبت به مهر داشت؟',
     'options': opts('فولادسازی (شمش)', 'فولادسازی (اسلب)', 'نورد میلگرد', 'نورد گرم'), 'time_limit_s': 25, 'chart': None},
    {'id': 'b-1405/09/14-5', 'round': 'boss', 'skill': 'prices', 'difficulty': 3, 'template': 'month_change',
     'prompt_fa': 'میانگین قیمت شمش بورس در دو هفته اول آذر نسبت به آبان چقدر تغییر کرد؟',
     'options': opts('حدود ۵+ درصد', 'حدود ۱۵+ درصد', 'حدود ۵− درصد', 'تقریباً بدون تغییر'), 'time_limit_s': 25, 'chart': None},
]
placement = [
    {'id': 'p-1', 'round': 'placement', 'skill': 'prices', 'difficulty': 1, 'template': 'most_expensive',
     'prompt_fa': 'گران‌ترین محصول زنجیره در آبان ۱۴۰۵ کدام بود؟',
     'options': opts('ورق سرد', 'ورق گالوانیزه', 'تیرآهن', 'ورق گرم'), 'time_limit_s': 20, 'chart': None},
    {'id': 'p-2', 'round': 'placement', 'skill': 'ratios', 'difficulty': 1, 'template': 'official_band',
     'prompt_fa': 'طبق دستورالعمل، قیمت میلگرد باید چند درصد قیمت شمش باشد؟',
     'options': opts('۹۰ تا ۱۰۰ درصد', '۱۰۰ تا ۱۱۰ درصد', '۱۱۱ تا ۱۲۰ درصد', '۱۲۰ تا ۱۳۰ درصد'), 'time_limit_s': 20, 'chart': None},
    {'id': 'p-3', 'round': 'placement', 'skill': 'margins', 'difficulty': 2, 'template': 'best_margin',
     'prompt_fa': 'کدام حلقه در آبان بیشترین حاشیه سود درصدی را داشت؟',
     'options': opts('فولادسازی (اسلب)', 'احیا مستقیم', 'تغلیظ', 'نورد میلگرد'), 'time_limit_s': 25,
     'chart': None},
    {'id': 'p-4', 'round': 'placement', 'skill': 'companies', 'difficulty': 1, 'template': 'company_product',
     'prompt_fa': 'کدام شرکت بورسی کنسانتره و گندله می‌فروشد؟',
     'options': opts('فخوز', 'ذوب', 'کگل', 'فولاد'), 'time_limit_s': 20, 'chart': None},
    {'id': 'p-5', 'round': 'placement', 'skill': 'fx', 'difficulty': 2, 'template': 'fx_level',
     'prompt_fa': 'دلار آزاد در ۱۵ آذر ۱۴۰۵ حدوداً چند ریال بود؟',
     'options': opts('۱٫۹۷ میلیون', '۲٫۵ میلیون', '۲٫۹۳ میلیون', '۳٫۴ میلیون'), 'time_limit_s': 20, 'chart': None},
]

answers = {
    'd-1405/09/15-1': {'correct_choice': 'b', 'xp': 10,
                       'explanation_fa': 'میلگرد ۱۱٫۲٪ افت کرد؛ ورق گرم ۸٫۸٪ و شمش ۷٫۶٪. قراضه برعکس ۳٫۷٪ گران شد، چون عرضه آن کم بود.',
                       'chart': chart_prices(['rebar', 'hrc', 'billet', 'scrap']), 'provenance': [P['rebar_price'], P['billet_price']]},
    'd-1405/09/15-2': {'correct_choice': 'b', 'xp': 20,
                       'explanation_fa': '۲۱٫۹٪ — زیر سقف ۲۳٫۵٪. در مهر ۲۴٫۴٪ بود و از سقف رد شده بود؛ افت نرخ شمش فخوز نسبت را پایین آورد.',
                       'chart': chart_ratio('pellet', '1405/08', 8), 'provenance': [P['pellet_ratio'], P['fakhouz']]},
    'd-1405/09/15-3': {'correct_choice': 'c', 'xp': 30,
                       'explanation_fa': 'نورد سرد از ۷٫۵٪ به ۱۰٫۶٪ رسید (۳٫۱ واحد بیشتر). فولادسازی شمش ۵٫۷ و اسلب ۴٫۳ واحد افت کردند و نورد میلگرد ۳٫۷ واحد.',
                       'chart': chart_margins(['hrc_to_crc', 'billet_to_rebar', 'dri_to_billet', 'dri_to_slab']),
                       'provenance': [P['crc_margin'], P['dri_billet_margin']]},
    'b-1405/09/14-1': {'correct_choice': 'b', 'explanation_fa': 'میانگین آذر: آزاد ۲٬۹۴۰٬۰۰۰ و نیما ۱٬۹۷۱٬۴۶۳ ریال — شکاف ۴۹٫۱٪.',
                       'chart': None, 'provenance': [P['fx_day']]},
    'b-1405/09/14-2': {'correct_choice': 'c', 'explanation_fa': 'نرخ داخلی فخوز ۸۲۱٫۴ میلیون ریال و میانگین بورس ۶۸۳٫۴ — حدود ۲۰٪ بالاتر، بیشترین فاصله در ۲ سال.',
                       'chart': None, 'provenance': [P['fakhouz'], P['billet_price']]},
    'b-1405/09/14-3': {'correct_choice': 'c', 'explanation_fa': 'نسبت ۸۷٫۹٪ در صدک ۸۹ تاریخ است؛ قراضه نسبت به آهن اسفنجی گران است.',
                       'chart': None, 'provenance': [P['scrap_dri']]},
    'b-1405/09/14-4': {'correct_choice': 'a', 'explanation_fa': 'فولادسازی شمش از ۳۴٫۹٪ به ۲۹٫۲٪ رسید (۵٫۷ واحد افت)؛ اسلب ۴٫۳، میلگرد ۳٫۷ و نورد گرم ۲٫۴ واحد.',
                       'chart': None, 'provenance': [P['dri_billet_margin']]},
    'b-1405/09/14-5': {'correct_choice': 'b', 'explanation_fa': 'میانگین معاملات آذر تا امروز ۷۸۶ میلیون ریال در برابر ۶۸۳٫۴ در آبان — حدود ۱۵٪ بیشتر.',
                       'chart': None, 'provenance': [P['billet_day'], P['billet_price']]},
    'p-1': {'correct_choice': 'b', 'explanation_fa': 'ورق گالوانیزه با ۱٬۲۵۲ میلیون ریال در هر تن گران‌ترین بود؛ ورق سرد ۱٬۰۸۸.',
            'chart': chart_prices(['galvanized', 'crc', 'beam', 'hrc']), 'provenance': []},
    'p-2': {'correct_choice': 'c', 'explanation_fa': 'دستورالعمل زنجیره از ۱۴۰۳/۰۷: میلگرد بین ۱۱۱ و ۱۲۰ درصد شمش بلوم.', 'chart': None, 'provenance': []},
    'p-3': {'correct_choice': 'a', 'explanation_fa': 'فولادسازی اسلب ۳۵٫۹٪ و احیا مستقیم ۳۴٫۰٪؛ تغلیظ ۸٫۵٪ و نورد میلگرد ۷٫۱٪.',
            'chart': chart_margins(['dri_to_slab', 'pellet_to_dri', 'ore_to_concentrate', 'billet_to_rebar']), 'provenance': []},
    'p-4': {'correct_choice': 'c', 'explanation_fa': 'گل‌گهر (کگل) کنسانتره و گندله می‌فروشد؛ فخوز و ذوب و فولاد مبارکه فولادساز هستند.', 'chart': None, 'provenance': []},
    'p-5': {'correct_choice': 'c', 'explanation_fa': 'TGJU: ۲٬۹۳۴٬۰۰۰ ریال. ۱٫۹۷ میلیون نرخ نیماست.', 'chart': None, 'provenance': [P['fx_day']]},
}

# ------------------------------------------------------------------ profile, missions, predictions
skills = [
    {'area': 'prices', 'name_fa': 'قیمت‌ها', 'rating': 1064, 'answered': 14, 'correct': 10},
    {'area': 'ratios', 'name_fa': 'نسبت‌ها', 'rating': 1012, 'answered': 11, 'correct': 7},
    {'area': 'margins', 'name_fa': 'حاشیه‌ها', 'rating': 968, 'answered': 9, 'correct': 4},
    {'area': 'companies', 'name_fa': 'شرکت‌ها', 'rating': 1003, 'answered': 7, 'correct': 4},
    {'area': 'fx', 'name_fa': 'دلار', 'rating': 1041, 'answered': 8, 'correct': 6},
]
profile = {'username': 'demo', 'xp': 248, 'level': 2, 'level_title_fa': 'کارآموز', 'level_floor_xp': 100, 'next_level_xp': 300,
           'streak': 6, 'best_streak': 9, 'freezes': 1, 'played_today': False, 'placement_done': True,
           'skills': skills, 'badges_count': 6, 'league_points_week': 140}
missions = [
    {'id': 'brief', 'title_fa': 'خلاصه ۶۰ ثانیه‌ای را ببین', 'progress': 0, 'target': 1, 'xp': 20, 'done': False},
    {'id': 'quiz3', 'title_fa': 'به سه سؤال امروز جواب بده', 'progress': 0, 'target': 3, 'xp': 60, 'done': False},
    {'id': 'call', 'title_fa': 'یک پیش‌بینی ثبت کن', 'progress': 0, 'target': 1, 'xp': 5, 'done': False},
]


def pred(pid, target, name, horizon, period, base_period, direction, stake, base, status, result=None, actual=None, points=None,
         made='2026-11-28T06:40:00Z', resolved=None):
    ch = None if result is None or base is None else round((result / base - 1) * 100, 2)
    return {'id': pid, 'target': target, 'name_fa': name, 'horizon': horizon, 'period': period, 'direction': direction,
            'stake': stake, 'base_value': base, 'base_period': base_period, 'status': status, 'result_value': result,
            'change_pct': ch, 'actual_direction': actual, 'points': points, 'made_at': made, 'resolved_at': resolved}


prev_week = [x for x in dx if '1405/09/07' <= x <= '1405/09/13']
before_week = [x for x in dx if '1405/08/30' <= x <= '1405/09/06']
mine_rebar = pred('pred-44', 'rebar_ime', 'میلگرد (بورس کالا)', 'week', NEXT_WEEK, WEEK, 'up', 2, rebar_base, 'open',
                  made='2026-12-05T18:20:00Z')
recent = [
    pred('pred-38', 'billet_ime', 'شمش (بورس کالا)', 'week', '1405/09/07', '1405/08/30', 'up', 2,
         day_avg('billet', [x for x in dx if '1405/08/23' <= x <= '1405/08/30']), 'won',
         day_avg('billet', before_week), 'up', 20, resolved='2026-11-28T05:00:00Z'),
    pred('pred-41', 'usd_free', 'دلار آزاد', 'day', '1405/09/14', '1405/09/13', 'down', 1, 2930000, 'lost', 2922000, 'flat', -5,
         made='2026-12-04T19:10:00Z', resolved='2026-12-05T13:00:00Z'),
    pred('pred-35', 'rebar_ime', 'میلگرد (بورس کالا)', 'week', '1405/08/30', '1405/08/23', 'flat', 1, None, 'void',
         made='2026-11-14T07:00:00Z', resolved='2026-11-21T05:00:00Z'),
]


def target(t, name, horizon, period, closes, base, base_period, spark, mine=None, locked=False, unlock=1, unit='rial_per_ton'):
    return {'target': t, 'name_fa': name, 'horizon': horizon, 'period': period, 'closes_at': closes, 'unit': unit,
            'base_value': base, 'base_period': base_period, 'spark': spark, 'mine': mine, 'locked': locked, 'unlock_level': unlock}


targets = [
    target('billet_ime', 'شمش (بورس کالا)', 'week', NEXT_WEEK, CLOSES_WEEK, billet_base, WEEK, dict(last(dx, D['billet'], 20), unit='rial_per_ton')),
    target('rebar_ime', 'میلگرد (بورس کالا)', 'week', NEXT_WEEK, CLOSES_WEEK, rebar_base, WEEK, dict(last(dx, D['rebar'], 20), unit='rial_per_ton'), mine=mine_rebar),
    target('usd_free', 'دلار آزاد', 'day', '1405/09/16', CLOSES_DAY, usd_today, DAY, dict(last(fx_dx, FXD['free'], 20), unit='rial'), unit='rial'),
    target('hrc_ime', 'ورق گرم (بورس کالا)', 'week', NEXT_WEEK, CLOSES_WEEK, hrc_base, WEEK, dict(last(dx, D['hrc'], 20), unit='rial_per_ton'), locked=True, unlock=3),
    target('concentrate_ime', 'کنسانتره (بورس کالا)', 'week', NEXT_WEEK, CLOSES_WEEK, conc_base, WEEK, dict(last(dx, D['concentrate'], 20), unit='rial_per_ton'), locked=True, unlock=3),
]

week_rows = [
    {'rank': 1, 'username': 'sara_m', 'points': 210, 'xp': 1840, 'level': 6, 'streak': 23, 'me': False},
    {'rank': 2, 'username': 'demo', 'points': 140, 'xp': 248, 'level': 2, 'streak': 6, 'me': True},
    {'rank': 3, 'username': 'nima.k', 'points': 125, 'xp': 920, 'level': 4, 'streak': 4, 'me': False},
    {'rank': 4, 'username': 'reza.t', 'points': 95, 'xp': 610, 'level': 4, 'streak': 0, 'me': False},
    {'rank': 5, 'username': 'mahsa', 'points': 60, 'xp': 180, 'level': 2, 'streak': 2, 'me': False},
]
all_rows = sorted([dict(r, points=r['xp']) for r in week_rows], key=lambda r: -r['points'])
for i, r in enumerate(all_rows):
    r['rank'] = i + 1

today = {
    'day': DAY, 'week': WEEK, 'now': NOW, 'profile': profile, 'missions': missions,
    'missions_bonus': {'xp': 30, 'claimed': False},
    'brief': {'done': False, 'xp': 20, 'cards': cards},
    'quiz': {'round': 'daily', 'questions': daily, 'answered': {}},
    'boss': {'day': WEEK, 'done': False, 'hp': 5, 'questions': boss},
    'predictions': {'chips_left': 4, 'chips_total': 6, 'targets': targets, 'recent': recent},
    'league': {'period': 'week', 'rank': 2, 'of': 5, 'points': 140, 'top': week_rows[:3]},
    'notifications': [
        {'id': 'pred-41', 'kind': 'prediction_resolved', 'title_fa': 'پیش‌بینی دلار باخت',
         'body_fa': 'دلار آزاد ۰٫۳٪ پایین آمد و در محدوده «ثابت» ماند؛ ۵ امتیاز از دست رفت.', 'at': '2026-12-05T13:00:00Z'},
        {'id': 'opp-cheap_vs_chain:rebar:1405/08', 'kind': 'top_opportunity', 'title_fa': 'فرصت تازه: میلگرد زیر کف رسمی',
         'body_fa': 'میلگرد ۹۴٫۶٪ نرخ شمش فخوز است؛ امتیاز ۸۷.', 'at': '2026-12-06T04:30:00Z'},
    ],
    'stale_sources': ['bazaar', 'global'],
}

badges = [
    {'code': 'first_brief', 'name_fa': 'اولین خلاصه', 'desc_fa': 'خلاصه ۶۰ ثانیه‌ای را تا آخر دیدی.', 'icon': 'book.pages.fill', 'earned_at': '2026-11-18T05:12:00Z'},
    {'code': 'placement', 'name_fa': 'تعیین سطح', 'desc_fa': 'آزمون تعیین سطح را تمام کردی.', 'icon': 'scope', 'earned_at': '2026-11-18T05:16:00Z'},
    {'code': 'streak_3', 'name_fa': 'سه روز پیاپی', 'desc_fa': 'سه روز پشت سر هم بازی کردی.', 'icon': 'flame', 'earned_at': '2026-11-20T06:02:00Z'},
    {'code': 'first_call', 'name_fa': 'اولین پیش‌بینی', 'desc_fa': 'اولین پیش‌بینی هفته را ثبت کردی.', 'icon': 'chart.line.uptrend.xyaxis', 'earned_at': '2026-11-21T07:40:00Z'},
    {'code': 'perfect_round', 'name_fa': 'دور بی‌نقص', 'desc_fa': 'به هر سه سؤال یک روز درست جواب دادی.', 'icon': 'star.circle.fill', 'earned_at': '2026-11-24T05:30:00Z'},
    {'code': 'boss_slayer', 'name_fa': 'غول‌کش', 'desc_fa': 'غول هفته را بدون از دست دادن جان شکست دادی.', 'icon': 'shield.lefthalf.filled', 'earned_at': '2026-11-27T17:05:00Z'},
    {'code': 'streak_7', 'name_fa': 'هفت روز پیاپی', 'desc_fa': 'یک هفته کامل هر روز بازی کن.', 'icon': 'flame.fill', 'earned_at': None},
    {'code': 'sharp_caller', 'name_fa': 'پیش‌بین تیزبین', 'desc_fa': 'پنج پیش‌بینی پشت سر هم درست.', 'icon': 'target', 'earned_at': None},
    {'code': 'deal_hunter', 'name_fa': 'شکارچی فرصت', 'desc_fa': 'ده فرصت را با منبع‌شان بررسی کن.', 'icon': 'binoculars.fill', 'earned_at': None},
    {'code': 'streak_30', 'name_fa': 'یک ماه پیاپی', 'desc_fa': 'سی روز پشت سر هم بازی کن.', 'icon': 'crown.fill', 'earned_at': None},
    {'code': 'level_5', 'name_fa': 'کارشناس زنجیره', 'desc_fa': 'به سطح ۵ برس.', 'icon': 'medal.fill', 'earned_at': None},
    {'code': 'boss_3', 'name_fa': 'شکارچی غول', 'desc_fa': 'سه غول هفته را شکست بده.', 'icon': 'trophy.fill', 'earned_at': None},
]

days14 = ['1405/09/%02d' % k for k in range(1, 15)]
xp_hist = [35, 50, 0, 45, 30, 60, 25, 0, 0, 40, 55, 30, 20, 0]
history = [{'day': dd, 'xp': x} for dd, x in zip(days14, xp_hist) if x > 0]
# A rating path per area ending at today's rating (one point every few days).
paths = {'prices': [1000, 1012, 1030, 1024, 1041, 1052, 1064], 'ratios': [1000, 992, 1004, 990, 1003, 1012, 1012],
         'margins': [1000, 1004, 989, 975, 980, 962, 968], 'companies': [1000, 1010, 1002, 995, 1008, 1003, 1003],
         'fx': [1000, 1015, 1022, 1018, 1030, 1035, 1041]}
hist_days = ['1405/08/27', '1405/09/01', '1405/09/04', '1405/09/07', '1405/09/09', '1405/09/12', '1405/09/14']
skill_history = [{'day': hd, 'area': a, 'rating': r} for a, path in paths.items() for hd, r in zip(hist_days, path)]
profile_resp = {
    'profile': profile, 'badges': badges, 'skill_history': skill_history,
    'forecast': {'made': 12, 'won': 7, 'lost': 4, 'void': 1, 'hit_rate': 0.636, 'baseline_hit_rate': 0.45,
                 'beats_baseline': True, 'best_run': 4},
    'records': {'best_streak': 9, 'perfect_rounds': 2, 'bosses_beaten': 1},
    'history': history,
}

# ------------------------------------------------------------------ opportunities
def metric(key, label, value, unit):
    return {'key': key, 'label_fa': label, 'value': value, 'unit': unit}


codal_rows = {r['ym']: r for r in d['codal_billet']['rows']}
codal_ratio = {'x': mx[I8 - 23:I8 + 1],
               'data': [r4(codal_rows[y]['domestic_rate'] / M['billet'][mx.index(y)]) if y in codal_rows and M['billet'][mx.index(y)] else None for y in mx[I8 - 23:I8 + 1]],
               'unit': 'ratio'}
codal_qty = {'x': mx[I8 - 23:I8 + 1], 'data': [codal_rows[y]['domestic_qty'] if y in codal_rows else None for y in mx[I8 - 23:I8 + 1]], 'unit': 'ton'}
items = [
    {'id': 'cheap_vs_chain:rebar:1405/08', 'family': 'cheap_vs_chain', 'family_fa': 'ارزان نسبت به زنجیره', 'direction': 'cheap', 'score': 87, 'ym': '1405/08',
     'title_fa': 'میلگرد زیر کف رسمی نسبت به شمش فخوز',
     'summary_fa': 'نسبت میلگرد به نرخ شمش فخوز ۹۴٫۶٪ است؛ کف دستورالعمل ۱۱۱٪ و میانگین ۲ سال ۱۰۷٫۵٪.',
     'why_fa': 'قیمت میلگرد در آبان ۱۱٫۲٪ افت کرد اما نرخ شمش فخوز در کدال ۶٫۵٪ بالا رفت. نسبت میلگرد به شمش در ارزان‌ترین ۱۲٪ پنج سال اخیر است و حدود ۱۶ واحد درصد زیر کف دستورالعمل زنجیره. در گذشته چنین فاصله‌ای معمولاً با برگشت قیمت میلگرد یا افت شمش در یکی دو ماه بسته شده است. یادت باشد آذر هنوز تمام نشده و معاملات روزانه آذر میلگرد را حدود ۹۲۵ میلیون ریال نشان می‌دهند.',
     'subject': {'type': 'product', 'code': 'rebar', 'name_fa': 'میلگرد'},
     'metrics': [metric('ratio', 'نسبت به شمش فخوز', 0.946, 'ratio'), metric('percentile', 'صدک تاریخی', 12, 'percentile'),
                 metric('official_min', 'کف رسمی', 111, 'pct'), metric('change', 'تغییر ماهانه قیمت', -11.2, 'pct')],
     'spark': dict(upto(rx, R['rebar'], '1405/08', 24), unit='ratio'),
     'provenance': [P['rebar_ratio'], P['rebar_price'], P['fakhouz']]},
    {'id': 'margin_swing:dri_to_billet:1405/08', 'family': 'margin_swing', 'family_fa': 'نوسان حاشیه', 'direction': 'worsening', 'score': 81, 'ym': '1405/08',
     'title_fa': 'حاشیه فولادسازی به کمترین ۲ سال رسید',
     'summary_fa': 'حاشیه شمش‌سازی از آهن اسفنجی ۲۹٫۲٪ شد؛ ماه قبل ۳۴٫۹٪ و میانگین ۲ سال ۳۶٫۶٪.',
     'why_fa': 'آهن اسفنجی تقریباً ثابت ماند (۰٫۳٪ افت) ولی شمش بورس ۷٫۶٪ ارزان شد، پس فاصله ورودی و خروجی تنگ‌تر شد و هزینه برق ۶۵۰ کیلووات‌ساعت در هر تن سهم بیشتری از اختلاف قیمت را خورد. این حاشیه ۲٫۲ انحراف معیار زیر میانگین ۲ سال است.',
     'subject': {'type': 'link', 'code': 'dri_to_billet', 'name_fa': 'فولادسازی (شمش)'},
     'metrics': [metric('margin_pct', 'حاشیه سود', 29.19, 'pct'), metric('change', 'تغییر نسبت به مهر', -5.67, 'pct'),
                 metric('z', 'فاصله از میانگین', -2.2, 'z')],
     'spark': margin_series('dri_to_billet'),
     'provenance': [P['dri_billet_margin'], P['billet_price']]},
    {'id': 'company:فخوز:premium:1405/08', 'family': 'company', 'family_fa': 'شرکت‌های بورسی', 'direction': 'premium', 'score': 76, 'ym': '1405/08',
     'title_fa': 'فولاد خوزستان ۲۰٪ بالاتر از بورس فروخت',
     'summary_fa': 'نرخ فروش داخلی شمش فخوز ۸۲۱٫۴ میلیون ریال بود؛ میانگین معاملات بورس ۶۸۳٫۴.',
     'why_fa': 'فاصله نرخ کدال فخوز با میانگین بورس در آبان به ۲۰٪ رسید که بیشترین فاصله در ۲ سال است (میانگین ۶٪). یا فروش‌های خارج از بورس با نرخ بالاتر بسته شده یا بورس دیر به افزایش واکنش نشان داده است؛ نامه کدال اصلاحیه دارد، پس عدد را با منبع چک کن.',
     'subject': {'type': 'company', 'code': 'فخوز', 'name_fa': 'فولاد خوزستان'},
     'metrics': [metric('premium', 'فاصله با بورس', 20.2, 'pct'), metric('codal_rate', 'نرخ کدال', 821402507, 'rial_per_ton'),
                 metric('ime_rate', 'میانگین بورس', M['billet'][I8], 'rial_per_ton')],
     'spark': codal_ratio,
     'provenance': [P['fakhouz'], P['billet_price']]},
    {'id': 'margin_swing:hrc_to_crc:1405/08', 'family': 'margin_swing', 'family_fa': 'نوسان حاشیه', 'direction': 'improving', 'score': 72, 'ym': '1405/08',
     'title_fa': 'حاشیه نورد سرد بهترین ۲ سال اخیر',
     'summary_fa': 'حاشیه ورق سرد از ورق گرم ۱۰٫۶٪ شد؛ ۲ سال پیش منفی ۶٫۴٪ بود.',
     'why_fa': 'ورق سرد در آبان کمتر از ورق گرم ارزان شد (۵٫۶٪ در برابر ۸٫۸٪)، پس اختلاف قیمت نورد سرد بیشتر شد. چهار ماه پشت سر هم این حاشیه بالا رفته و الان ۲٫۳ انحراف معیار بالای میانگین ۲ سال است.',
     'subject': {'type': 'link', 'code': 'hrc_to_crc', 'name_fa': 'نورد سرد'},
     'metrics': [metric('margin_pct', 'حاشیه سود', 10.55, 'pct'), metric('change', 'تغییر نسبت به مهر', 3.06, 'pct'),
                 metric('z', 'فاصله از میانگین', 2.3, 'z')],
     'spark': margin_series('hrc_to_crc'),
     'provenance': [P['crc_margin']]},
    {'id': 'cheap_vs_chain:billet:1405/08', 'family': 'cheap_vs_chain', 'family_fa': 'ارزان نسبت به زنجیره', 'direction': 'cheap', 'score': 69, 'ym': '1405/08',
     'title_fa': 'شمش بورس نسبت به آهن اسفنجی در ارزان‌ترین نقطه',
     'summary_fa': 'هر تن شمش ۱٫۶۳ برابر آهن اسفنجی معامله شد؛ میانگین ۲ سال ۱٫۸۴ و کمترین مقدار پنج سال.',
     'why_fa': 'این همان تنگ شدن حاشیه فولادسازی از سمت قیمت است: شمش افت کرد و آهن اسفنجی نه. اگر قیمت آهن اسفنجی دنبال شمش پایین بیاید، نسبت برمی‌گردد؛ اگر نه، فشار روی فولادسازها می‌ماند.',
     'subject': {'type': 'product', 'code': 'billet', 'name_fa': 'شمش (بیلت/بلوم)'},
     'metrics': [metric('ratio', 'نسبت به آهن اسفنجی', 1.634, 'ratio'), metric('percentile', 'صدک تاریخی', 0, 'percentile'),
                 metric('change', 'تغییر ماهانه قیمت', -7.6, 'pct')],
     'spark': ratio_series('billet', 'dri'),
     'provenance': [P['billet_dri'], P['billet_price']]},
    {'id': 'cheap_vs_chain:scrap:1405/08', 'family': 'cheap_vs_chain', 'family_fa': 'ارزان نسبت به زنجیره', 'direction': 'expensive', 'score': 64, 'ym': '1405/08',
     'title_fa': 'قراضه نسبت به آهن اسفنجی گران است',
     'summary_fa': 'نسبت قراضه به آهن اسفنجی ۸۷٫۹٪؛ صدک ۸۹ تاریخ و بالای میانگین ۲ سال (۸۵٪).',
     'why_fa': 'قراضه در آبان ۳٫۷٪ گران شد در حالی که آهن اسفنجی ثابت ماند. برای فولادسازی که می‌تواند سهم آهن اسفنجی را بالا ببرد، الان قراضه انتخاب گران‌تری است.',
     'subject': {'type': 'product', 'code': 'scrap', 'name_fa': 'قراضه'},
     'metrics': [metric('ratio', 'نسبت به آهن اسفنجی', 0.879, 'ratio'), metric('percentile', 'صدک تاریخی', 89, 'percentile'),
                 metric('change', 'تغییر ماهانه قیمت', 3.7, 'pct')],
     'spark': ratio_series('scrap', 'dri'),
     'provenance': [P['scrap_dri']]},
    {'id': 'company:فخوز:growth:1405/08', 'family': 'company', 'family_fa': 'شرکت‌های بورسی', 'direction': 'growth', 'score': 55, 'ym': '1405/08',
     'title_fa': 'فروش داخلی شمش فخوز ۸٪ بیشتر شد',
     'summary_fa': '۱۲۶ هزار تن در آبان؛ مهر ۱۱۷ هزار تن.',
     'why_fa': 'هم مقدار و هم نرخ فروش داخلی فخوز در آبان بالا رفت؛ صادرات هم ۱۷ هزار تن بود. رشد فروش با نرخ بالاتر از بورس یعنی تقاضای داخلی برای شمش فخوز قوی بوده است.',
     'subject': {'type': 'company', 'code': 'فخوز', 'name_fa': 'فولاد خوزستان'},
     'metrics': [metric('sales_qty', 'فروش داخلی', 126117, 'ton'), metric('change', 'تغییر نسبت به مهر', 8.1, 'pct')],
     'spark': codal_qty,
     'provenance': [P['fakhouz']]},
]
opportunities = {
    'as_of': '1405/09', 'generated_at': '2026-12-06T04:30:00Z', 'items': items,
    'warnings': [
        {'source': 'bazaar', 'message_fa': 'قیمت‌های بازار آزاد از ۲۰ آبان به‌روز نشده؛ فرصت‌های آن کنار گذاشته شد.'},
        {'source': 'global', 'message_fa': 'قیمت‌های جهانی از ۳۰ مهر به‌روز نشده؛ فرصت‌های آن کنار گذاشته شد.'},
    ],
}

# ------------------------------------------------------------------ data quality
def comp(source, key, name, first, last_, expected, present, missing):
    return {'source': source, 'key': key, 'name_fa': name, 'first': first, 'last': last_, 'expected': expected, 'present': present,
            'pct': round(present / expected * 100, 1), 'missing': missing}


quality = {
    'generated_at': '2026-12-06T04:30:00Z', 'overall': 'warn',
    'sources': [
        {'source': 'ime', 'name_fa': 'بورس کالا', 'status': 'ok', 'last_date': '1405/09/14',
         'last_run': {'at': '2026-12-06T03:30:00Z', 'status': 'ok', 'rows': 120},
         'summary_fa': 'معاملات تا ۱۴ آذر خوانده شده؛ ۴۰ بازه دوباره خوانده شد و اختلافی نبود.',
         'issues': [{'level': 'info', 'code': 'thin', 'message_fa': 'لوله و پروفیل در ۲۴ ماه اخیر معامله شاخص نداشته است.', 'detail': {'product': 'pipe', 'months': 24}}]},
        {'source': 'codal', 'name_fa': 'کدال', 'status': 'warn', 'last_date': '1405/09/04',
         'last_run': {'at': '2026-12-06T02:00:00Z', 'status': 'ok', 'rows': 9},
         'summary_fa': 'گزارش آبان ۸ شرکت خوانده شد؛ نامه فخوز اصلاحیه دارد و یک نامه ذوب به تعویق افتاد.',
         'issues': [{'level': 'warn', 'code': 'rate_mismatch', 'message_fa': 'نرخ فروش شمش فخوز در اصلاحیه ۰٫۴٪ با نامه اول فرق دارد.', 'detail': {'ticker': 'فخوز', 'tracing_no': 1643680}},
                    {'level': 'info', 'code': 'format', 'message_fa': 'نامه ۱۴۰۵/۰۸ ذوب قالب قدیمی دارد و دستی بررسی می‌شود.', 'detail': {'ticker': 'ذوب'}}]},
        {'source': 'fx', 'name_fa': 'دلار', 'status': 'ok', 'last_date': '1405/09/15',
         'last_run': {'at': '2026-12-06T04:00:00Z', 'status': 'ok', 'rows': 1},
         'summary_fa': 'نرخ آزاد و نیما تا امروز ثبت شده است.', 'issues': []},
        {'source': 'bazaar', 'name_fa': 'بازار آزاد', 'status': 'warn', 'last_date': '1405/08/20',
         'last_run': None, 'summary_fa': 'قیمت‌های بازار آزاد دستی وارد می‌شوند و ۲۵ روز است ثبت نشده‌اند.',
         'issues': [{'level': 'warn', 'code': 'stale', 'message_fa': 'آخرین قیمت بازار آزاد ۲۰ آبان است.', 'detail': {'days': 25}}]},
        {'source': 'global', 'name_fa': 'جهانی', 'status': 'warn', 'last_date': '1405/07/30',
         'last_run': None, 'summary_fa': 'قیمت‌های جهانی دستی وارد می‌شوند و از مهر ثبت نشده‌اند.',
         'issues': [{'level': 'warn', 'code': 'stale', 'message_fa': 'آخرین قیمت جهانی ۳۰ مهر است.', 'detail': {'days': 45}}]},
        {'source': 'national', 'name_fa': 'آمار ملی', 'status': 'empty', 'last_date': None, 'last_run': None,
         'summary_fa': 'هنوز آمار ملی تأییدشده‌ای ثبت نشده است.', 'issues': []},
    ],
    'completeness': [
        comp('ime', 'billet', 'شمش', '1400/09', '1405/09', 61, 61, []),
        comp('ime', 'rebar', 'میلگرد', '1400/09', '1405/09', 61, 61, []),
        comp('ime', 'wire_rod', 'کلاف (مفتول)', '1400/09', '1405/09', 61, 56, ['1405/01', '1404/05', '1403/12', '1403/03', '1402/09']),
        comp('ime', 'concentrate', 'کنسانتره', '1400/09', '1405/09', 61, 60, ['1402/04']),
        comp('ime', 'pipe', 'لوله و پروفیل', '1400/09', '1405/09', 61, 12, ['1405/09', '1405/08', '1405/07', '1405/06', '1405/05', '1405/04', '1405/03', '1405/02', '1405/01', '1404/12', '1404/11', '1404/10']),
        comp('codal', 'فخوز', 'فولاد خوزستان', '1397/03', '1405/08', 102, 98, ['1399/01', '1398/12', '1398/06', '1397/09']),
        comp('fx', 'free', 'دلار آزاد', '1400/09', '1405/09', 61, 61, []),
        comp('bazaar', 'rebar', 'میلگرد (بازار آزاد)', '1403/01', '1405/08', 32, 25, ['1405/09', '1404/11', '1404/06', '1404/02', '1403/09', '1403/05', '1403/02']),
    ],
    'codal_backfill': [
        {'ticker': 'فخوز', 'name_fa': 'فولاد خوزستان', 'first': '1397/03', 'expected': 102, 'resolved': 98, 'queued': 4, 'failed': 0, 'needs_review': 1, 'identity': 'confirmed', 'codal_name': 'فولاد خوزستان'},
        {'ticker': 'فولاد', 'name_fa': 'فولاد مبارکه اصفهان', 'first': '1397/01', 'expected': 104, 'resolved': 80, 'queued': 24, 'failed': 0, 'needs_review': 0, 'identity': 'confirmed', 'codal_name': 'فولاد مبارکه اصفهان'},
        {'ticker': 'ذوب', 'name_fa': 'ذوب آهن اصفهان', 'first': '1397/01', 'expected': 104, 'resolved': 61, 'queued': 38, 'failed': 3, 'needs_review': 2, 'identity': 'confirmed', 'codal_name': 'ذوب آهن اصفهان'},
        {'ticker': 'کگل', 'name_fa': 'معدنی و صنعتی گل‌گهر', 'first': '1398/01', 'expected': 92, 'resolved': 40, 'queued': 52, 'failed': 0, 'needs_review': 0, 'identity': 'confirmed', 'codal_name': 'معدنی و صنعتی گل گهر'},
        {'ticker': 'کنور', 'name_fa': 'کنور (نمونه)', 'first': '1400/01', 'expected': 68, 'resolved': 0, 'queued': 68, 'failed': 0, 'needs_review': 0, 'identity': 'unknown', 'codal_name': None},
        {'ticker': 'فخاس', 'name_fa': 'فولاد خراسان', 'first': '1399/01', 'expected': 80, 'resolved': 22, 'queued': 50, 'failed': 8, 'needs_review': 0, 'identity': 'mismatch', 'codal_name': 'فولاد خراسان (سهامی عام)'},
    ],
    'audit': {'run_at': '2026-12-05T19:30:00Z', 'refetch': 5, 'checks': [
        {'source': 'ime', 'check': 'reparse', 'status': 'ok', 'message_fa': '۴۰ بازه دوباره خوانده شد؛ اختلافی نبود.', 'counts': {'windows': 40, 'diff_rows': 0}, 'samples': []},
        {'source': 'ime', 'check': 'refetch', 'status': 'ok', 'message_fa': '۵ بازه دوباره دریافت شد؛ با داده ذخیره‌شده یکی بود.', 'counts': {'windows': 5, 'diff_rows': 0}, 'samples': []},
        {'source': 'ime', 'check': 'outliers', 'status': 'warn', 'message_fa': '۲ معامله با قیمت دور از میانه روز علامت خورد.', 'counts': {'flagged': 2},
         'samples': [{'date': '1405/09/01', 'symbol': 'شمش-ب۵', 'price': 786034882, 'median': 771000000}]},
        {'source': 'codal', 'check': 'rate', 'status': 'warn', 'message_fa': 'نرخ اصلاحیه فخوز با نامه اول ۰٫۴٪ فرق دارد.', 'counts': {'letters': 1, 'mismatches': 1}, 'samples': []},
        {'source': 'codal', 'check': 'identity', 'status': 'warn', 'message_fa': 'نام فخاس در کدال با نام ثبت‌شده یکی نیست.', 'counts': {'companies': 9, 'mismatches': 1}, 'samples': []},
        {'source': 'codal', 'check': 'amendments', 'status': 'ok', 'message_fa': 'یک اصلاحیه جایگزین نامه اول شد.', 'counts': {'amendments': 1}, 'samples': []},
        {'source': 'fx', 'check': 'fx_gap', 'status': 'ok', 'message_fa': 'روز کاری خالی در نرخ دلار نیست.', 'counts': {'days': 0}, 'samples': []},
        {'source': 'bazaar', 'check': 'refetch', 'status': 'skipped', 'message_fa': 'بازار آزاد منبع آنلاین ندارد.', 'counts': {}, 'samples': []},
    ]},
}

# ------------------------------------------------------------------ provenance samples
def trades(product, ym, n=8, total=None):
    rows = []
    base = M[product][mx.index(ym)]
    syms = {'rebar': ['میلگرد-ذوب-A3', 'میلگرد-کاوه-A3', 'میلگرد-فخاس-A2', 'میلگرد-ظفر-A3'],
            'billet': ['شمش-فخوز-۵SP', 'شمش-هرمز-۵SP', 'شمش-کاوه-۳SP', 'بلوم-ذوب']}[product]
    producers = {'rebar': ['ذوب آهن اصفهان', 'فولاد کاوه جنوب کیش', 'فولاد خراسان', 'فولاد ظفر بناب'],
                 'billet': ['فولاد خوزستان', 'فولاد هرمزگان جنوب', 'فولاد کاوه جنوب کیش', 'ذوب آهن اصفهان']}[product]
    for k in range(n):
        qty = [12000, 9500, 8000, 6600, 5400, 4000, 3300, 2000][k]
        price = round(base * (1 + [0.012, -0.008, 0.004, -0.015, 0.021, 0.0, -0.006, 0.009][k]), -5)
        rows.append({'date': ym + '/%02d' % [3, 10, 17, 24, 6, 13, 20, 27][k], 'symbol': syms[k % 4], 'goods_name': d['meta']['products'][[p['code'] for p in d['meta']['products']].index(product)]['name_fa'],
                     'producer': producers[k % 4], 'contract_type': 'نقدی' if k % 3 else 'سلف', 'qty': qty, 'price': price, 'value_rial': qty * price})
    return rows


prov = {}
rebar_trades = trades('rebar', '1405/08')
prov[qs(P['rebar_price'])] = {
    'kind': 'price', 'title_fa': 'قیمت میلگرد، بورس کالا، آبان ۱۴۰۵', 'value': M['rebar'][I8], 'unit': 'rial_per_ton',
    'method_fa': 'میانگین وزنی معاملات شاخص میلگرد در ماه (ارزش ÷ تناژ)',
    'source': {'code': 'ime', 'name_fa': 'بورس کالا', 'url': 'https://www.ime.co.ir/'},
    'period': {'ym': '1405/08', 'from': '1405/08/01', 'to': '1405/08/30', 'day': None}, 'updated_at': '2026-12-06T03:30:00Z',
    'evidence': {'type': 'ime_trades', 'count': 47, 'shown': len(rebar_trades), 'qty_total': 219500, 'rows': rebar_trades},
    'components': [], 'links': [{'label_fa': 'گزارش معاملات بورس کالا', 'url': 'https://www.ime.co.ir/'}]}
billet_trades = trades('billet', '1405/08')
prov[qs(P['billet_price'])] = {
    'kind': 'price', 'title_fa': 'قیمت شمش، بورس کالا، آبان ۱۴۰۵', 'value': M['billet'][I8], 'unit': 'rial_per_ton',
    'method_fa': 'میانگین وزنی معاملات شاخص شمش در ماه (ارزش ÷ تناژ)',
    'source': {'code': 'ime', 'name_fa': 'بورس کالا', 'url': 'https://www.ime.co.ir/'},
    'period': {'ym': '1405/08', 'from': '1405/08/01', 'to': '1405/08/30', 'day': None}, 'updated_at': '2026-12-06T03:30:00Z',
    'evidence': {'type': 'ime_trades', 'count': 112, 'shown': len(billet_trades), 'qty_total': 1114900, 'rows': billet_trades},
    'components': [], 'links': [{'label_fa': 'گزارش معاملات بورس کالا', 'url': 'https://www.ime.co.ir/'}]}
prov[qs(P['billet_day'])] = {
    'kind': 'price', 'title_fa': 'قیمت شمش، بورس کالا، ۱۵ آذر ۱۴۰۵', 'value': billet_today, 'unit': 'rial_per_ton',
    'method_fa': 'میانگین وزنی معاملات شاخص شمش در همین روز',
    'source': {'code': 'ime', 'name_fa': 'بورس کالا', 'url': 'https://www.ime.co.ir/'},
    'period': {'ym': '1405/09', 'from': DAY, 'to': DAY, 'day': DAY}, 'updated_at': '2026-12-06T03:30:00Z',
    'evidence': {'type': 'ime_trades', 'count': 4, 'shown': 4, 'qty_total': 42300, 'rows': [
        {'date': DAY, 'symbol': 'شمش-فخوز-۵SP', 'goods_name': 'شمش (بیلت/بلوم)', 'producer': 'فولاد خوزستان', 'contract_type': 'نقدی', 'qty': 20000, 'price': 783100000, 'value_rial': 20000 * 783100000},
        {'date': DAY, 'symbol': 'شمش-هرمز-۵SP', 'goods_name': 'شمش (بیلت/بلوم)', 'producer': 'فولاد هرمزگان جنوب', 'contract_type': 'نقدی', 'qty': 12000, 'price': 779500000, 'value_rial': 12000 * 779500000},
        {'date': DAY, 'symbol': 'شمش-کاوه-۳SP', 'goods_name': 'شمش (بیلت/بلوم)', 'producer': 'فولاد کاوه جنوب کیش', 'contract_type': 'سلف', 'qty': 6300, 'price': 778900000, 'value_rial': 6300 * 778900000},
        {'date': DAY, 'symbol': 'بلوم-ذوب', 'goods_name': 'شمش (بیلت/بلوم)', 'producer': 'ذوب آهن اصفهان', 'contract_type': 'نقدی', 'qty': 4000, 'price': 780200000, 'value_rial': 4000 * 780200000}]},
    'components': [], 'links': [{'label_fa': 'گزارش معاملات بورس کالا', 'url': 'https://www.ime.co.ir/'}]}
fx_days = [{'date': x, 'value': v} for x, v in zip(fx_dx[-1:], FXD['free'][-1:])]
prov[qs(P['fx_day'])] = {
    'kind': 'fx', 'title_fa': 'دلار آزاد، ۱۵ آذر ۱۴۰۵', 'value': usd_today, 'unit': 'rial',
    'method_fa': 'نرخ پایانی روز در TGJU (فروش دلار آزاد تهران)',
    'source': {'code': 'fx', 'name_fa': 'TGJU', 'url': 'https://www.tgju.org/profile/price_dollar_rl'},
    'period': {'ym': '1405/09', 'from': DAY, 'to': DAY, 'day': DAY}, 'updated_at': '2026-12-06T04:00:00Z',
    'evidence': {'type': 'fx_days', 'count': 1, 'shown': 1, 'rows': fx_days},
    'components': [], 'links': [{'label_fa': 'صفحه دلار در TGJU', 'url': 'https://www.tgju.org/profile/price_dollar_rl'}]}
row8 = codal_rows['1405/08']
prov[qs(P['fakhouz'])] = {
    'kind': 'codal', 'title_fa': 'نرخ فروش شمش فولاد خوزستان، آبان ۱۴۰۵', 'value': row8['domestic_rate'], 'unit': 'rial_per_ton',
    'method_fa': 'مبلغ فروش داخلی ÷ مقدار فروش داخلی در گزارش فعالیت ماهانه (اصلاحیه جایگزین نامه اول شده است)',
    'source': {'code': 'codal', 'name_fa': 'کدال', 'url': row8['url']},
    'period': {'ym': '1405/08', 'from': '1405/08/01', 'to': '1405/08/30', 'day': None}, 'updated_at': '2026-12-06T02:00:00Z',
    'evidence': {'type': 'codal_letter', 'tracing_no': row8['tracing_no'], 'title': 'گزارش فعالیت ماهانه دوره ۱ ماهه منتهی به 1405/08/30 (اصلاحیه)',
                 'publish_dt': '1405/09/04 13:38:49', 'url': row8['url'], 'is_amendment': True, 'rows': [
        {'raw_name': 'بلوم، بیلت', 'product': 'billet', 'market': 'domestic', 'sales_qty': row8['domestic_qty'],
         'amount': round(row8['domestic_qty'] * row8['domestic_rate'] / 1e6), 'rate': row8['domestic_rate'], 'check_note': 'مبلغ ÷ مقدار با نرخ نامه یکی است'},
        {'raw_name': 'بلوم، بیلت', 'product': 'billet', 'market': 'export', 'sales_qty': row8['export_qty'],
         'amount': round(row8['export_qty'] * row8['export_rate'] / 1e6), 'rate': row8['export_rate'], 'check_note': None},
        {'raw_name': 'اسلب', 'product': 'slab', 'market': 'domestic', 'sales_qty': 52385, 'amount': 49352000, 'rate': 942100000, 'check_note': None}]},
    'components': [], 'links': [{'label_fa': 'نامه در کدال', 'url': row8['url']}]}
prov[qs(P['rebar_ratio'])] = {
    'kind': 'ratio', 'title_fa': 'نسبت میلگرد به شمش فخوز، آبان ۱۴۰۵', 'value': 0.946, 'unit': 'ratio',
    'method_fa': 'قیمت میلگرد در بورس کالا ÷ نرخ فروش داخلی شمش فولاد خوزستان در کدال، هر دو برای آبان',
    'source': {'code': 'ime', 'name_fa': 'بورس کالا', 'url': None},
    'period': {'ym': '1405/08', 'from': None, 'to': None, 'day': None}, 'updated_at': '2026-12-06T03:30:00Z',
    'evidence': {'type': 'computed', 'rows': []},
    'components': [
        {'label_fa': 'قیمت میلگرد', 'value': M['rebar'][I8], 'unit': 'rial_per_ton', 'ref': P['rebar_price']},
        {'label_fa': 'نرخ شمش فخوز (داخلی)', 'value': row8['domestic_rate'], 'unit': 'rial_per_ton', 'ref': P['fakhouz']}],
    'links': []}
link = MG['dri_to_billet']
j8 = mg['x'].index('1405/08')
prov[qs(P['dri_billet_margin'])] = {
    'kind': 'margin', 'title_fa': 'حاشیه فولادسازی (شمش)، آبان ۱۴۰۵', 'value': link['margin'][j8], 'unit': 'rial_per_ton',
    'method_fa': 'اختلاف قیمت = شمش − (۰٫۹ × آهن اسفنجی + ۰٫۲۵ × قراضه)؛ انرژی = ۳۰ مترمکعب گاز × تعرفه + ۶۵۰ کیلووات‌ساعت برق × تعرفه؛ حاشیه = اختلاف − انرژی',
    'source': {'code': 'ime', 'name_fa': 'بورس کالا', 'url': None},
    'period': {'ym': '1405/08', 'from': None, 'to': None, 'day': None}, 'updated_at': '2026-12-06T03:30:00Z',
    'evidence': {'type': 'computed', 'rows': []},
    'components': [
        {'label_fa': 'قیمت شمش', 'value': M['billet'][I8], 'unit': 'rial_per_ton', 'ref': P['billet_price']},
        {'label_fa': 'قیمت آهن اسفنجی × ۰٫۹', 'value': round(M['dri'][I8] * 0.9), 'unit': 'rial_per_ton', 'ref': {'kind': 'price', 'product': 'dri', 'source': 'ime', 'ym': '1405/08'}},
        {'label_fa': 'قیمت قراضه × ۰٫۲۵', 'value': round(M['scrap'][I8] * 0.25), 'unit': 'rial_per_ton', 'ref': {'kind': 'price', 'product': 'scrap', 'source': 'ime', 'ym': '1405/08'}},
        {'label_fa': 'هزینه انرژی', 'value': link['energy'][j8], 'unit': 'rial_per_ton', 'ref': None},
        {'label_fa': 'حاشیه سود (٪)', 'value': link['margin_pct'][j8], 'unit': 'pct', 'ref': None}],
    'links': []}
prov[qs(P['bazaar_rebar'])] = {
    'kind': 'price', 'title_fa': 'قیمت میلگرد، بازار آزاد، آبان ۱۴۰۵', 'value': 950000000, 'unit': 'rial_per_ton',
    'method_fa': 'میانگین قیمت‌های دستی ثبت‌شده در ماه، بدون ارزش افزوده',
    'source': {'code': 'bazaar', 'name_fa': 'بازار آزاد', 'url': None},
    'period': {'ym': '1405/08', 'from': '1405/08/01', 'to': '1405/08/30', 'day': None}, 'updated_at': '2026-11-11T09:00:00Z',
    'evidence': {'type': 'manual', 'count': 2, 'shown': 2, 'rows': [
        {'date': '1405/08/12', 'value': 1034000000, 'currency': 'IRR', 'basis': 'inc_vat', 'location': 'تهران', 'note': 'سایز ۱۴ تا ۲۲'},
        {'date': '1405/08/20', 'value': 1056000000, 'currency': 'IRR', 'basis': 'inc_vat', 'location': 'اصفهان', 'note': None}]},
    'components': [], 'links': []}

game = {
    '_about': 'Demo game for the iPhone app (DEMO DATA, not real prices). Regenerate with ios/tools/make-game-demo.py; '
              'may be replaced by responses captured from the real backend in the same format.',
    '/game/today': today,
    '/game/profile': profile_resp,
    '/game/leaderboard?period=week': {'period': 'week', 'week': WEEK, 'rows': week_rows},
    '/game/leaderboard?period=all': {'period': 'all', 'week': WEEK, 'rows': all_rows},
    '/opportunities': opportunities,
    '/quality': quality,
    '_answers': answers,
    '_provenance': prov,
    '_placement': {'round': 'placement', 'questions': placement, 'answered': {}},
}
with open(OUT, 'w', encoding='utf-8') as f:
    json.dump(game, f, ensure_ascii=False, separators=(',', ':'))
print('wrote', OUT, os.path.getsize(OUT), 'bytes')

# ------------------------------------------------------------------ fixtures (hand-made to the contract)
def fix(name, obj):
    with open(os.path.join(FIX, name + '.json'), 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


fix('game_today', today)
# Placement day, with values the app does not know yet (must not break decoding).
t2 = copy.deepcopy(today)
t2['profile'].update(placement_done=False, level=1, xp=0, level_floor_xp=0, next_level_xp=100, streak=0, played_today=False)
t2['quiz'] = {'round': 'placement', 'questions': placement, 'answered': {'p-1': {'correct': True, 'choice': 'b', 'correct_choice': 'b'}}}
t2['boss'] = None
t2['brief']['cards'][1]['kind'] = 'heatmap'
t2['brief']['cards'][1]['tone'] = 'sparkle'
t2['brief']['cards'].append({'id': 77, 'kind': 'poll', 'title_fa': 'نظرسنجی', 'line_fa': None, 'value': None, 'unit': 'lots',
                             'change_pct': None, 'tone': 'neutral', 'spark': None, 'extra': {'new_field': [1, 2]}, 'provenance': None,
                             'opportunity_id': None, 'future_field': True})
t2['predictions']['targets'][0]['horizon'] = 'month'
t2['notifications'].append({'id': 9, 'kind': 'streak_reminder', 'title_fa': 'یادآوری', 'body_fa': None, 'at': None})
t2['league'] = {'period': 'week', 'rank': None, 'of': 1, 'points': 0, 'top': []}
t2['extra_section'] = {'anything': 1}
fix('game_today_placement', t2)

prof_after = copy.deepcopy(profile)
prof_after.update(xp=268, played_today=True, streak=7, best_streak=9, freezes=2)
miss_after = copy.deepcopy(missions)
miss_after[0].update(progress=1, done=True)
fix('game_brief', {'xp': 20, 'profile': prof_after, 'missions': miss_after, 'level_up': None,
                   'badges': [dict(badges[6], earned_at='2026-12-06T05:01:10Z')]})
prof_after2 = copy.deepcopy(prof_after)
prof_after2.update(xp=303, level=3, level_title_fa='معامله‌گر', level_floor_xp=300, next_level_xp=600)
miss_after2 = copy.deepcopy(miss_after)
miss_after2[1].update(progress=3, done=True)
fix('game_answer', {'question_id': 'd-1405/09/15-3', 'correct': True, 'correct_choice': 'c',
                    'explanation_fa': answers['d-1405/09/15-3']['explanation_fa'], 'chart': answers['d-1405/09/15-3']['chart'],
                    'provenance': answers['d-1405/09/15-3']['provenance'], 'xp': 35, 'speed_bonus': 5,
                    'skill': {'area': 'margins', 'rating_before': 968, 'rating_after': 988},
                    'profile': prof_after2, 'missions': miss_after2, 'level_up': {'level': 3, 'title_fa': 'معامله‌گر'}, 'badges': []})
fix('game_answer_wrong', {'question_id': 'd-1405/09/15-1', 'correct': False, 'correct_choice': 'b',
                          'explanation_fa': answers['d-1405/09/15-1']['explanation_fa'], 'chart': None, 'provenance': [],
                          'xp': 0, 'speed_bonus': 0, 'skill': {'area': 'prices', 'rating_before': 1064, 'rating_after': 1053},
                          'profile': prof_after, 'missions': miss_after, 'level_up': None, 'badges': []})
new_pred = pred('pred-45', 'billet_ime', 'شمش (بورس کالا)', 'week', NEXT_WEEK, WEEK, 'up', 2, billet_base, 'open', made='2026-12-06T05:04:00Z')
fix('game_predict', {'prediction': new_pred, 'chips_left': 2, 'profile': prof_after2, 'missions': miss_after2})
fix('game_profile', profile_resp)
fix('game_leaderboard', {'period': 'week', 'week': WEEK, 'rows': week_rows})
fix('game_leaderboard_all', {'period': 'all', 'week': None, 'rows': all_rows})
fix('opportunities', opportunities)
fix('quality', quality)
q_null = copy.deepcopy(quality)
q_null['audit'] = None
q_null['overall'] = 'degraded'
q_null['sources'][0]['issues'].append({'level': 'critical', 'code': 'new_code', 'message_fa': 'کد تازه', 'detail': None})
fix('quality_no_audit', q_null)
fix('provenance_price', prov[qs(P['rebar_price'])])
fix('provenance_codal', prov[qs(P['fakhouz'])])
fix('provenance_fx', prov[qs(P['fx_day'])])
fix('provenance_manual', prov[qs(P['bazaar_rebar'])])
fix('provenance_ratio', prov[qs(P['rebar_ratio'])])
fix('provenance_margin', prov[qs(P['dri_billet_margin'])])
fix('error_404_provenance', {'detail': 'برای این عدد مقداری ثبت نشده است.'})
fix('error_409', {'detail': 'به این سؤال قبلاً پاسخ داده‌ای.'})
fix('error_422_validation', {'detail': [{'type': 'missing', 'loc': ['body', 'choice'], 'msg': 'Field required', 'input': {}}]})
print('fixtures written to', FIX)
