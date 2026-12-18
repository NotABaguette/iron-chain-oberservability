# API contract

Shared between the backend API and the frontend. Change it here first, then in code.

## Conventions

- All routes are under `/api`. JSON in, JSON out. Errors: `{"detail": "..."}` with a 4xx/5xx status.
- Session cookie login. Every route except `POST /api/login` returns 401 when not logged in. Routes under `/api/admin` need role `editor` (403 otherwise).
- Months are Jalali strings `"1405/08"` (`ym`). Days are Jalali strings `"1405/08/30"`. Series are aligned arrays: `x[i]` goes with `data[i]`. Missing values are `null`.
- Prices are per ton. `unit=rial` returns rial/ton; `unit=usd` returns USD/ton using the monthly (or daily) free-market rate.
- Product codes: `ore`, `concentrate`, `pellet`, `dri`, `hbi`, `scrap`, `billet`, `slab`, `rebar`, `beam`, `sections`, `wire_rod`, `hrc`, `crc`, `galvanized`, `pipe` (the list comes from `/api/meta`; never hard-code it in the frontend).
- Sources: `ime`, `codal`, `bazaar`, `global`.
- Reference billet (`ref`): `codal_domestic` (default), `codal_export`, `codal_blend`, `ime_billet`.
- Energy method (`method`): `norm` (default), `actual`.
- Every field ending in `_pct` is a percentage (3.1 means 3.1%). This includes `change_pct`, `margin_pct`, `gap_pct`, `share_pct`, `min_pct`, `max_pct`. Ratio values (`ratio_to_ref`, ratio series, the matrix) are plain fractions (0.22 = 22%).
- Every series endpoint accepts optional `from` and `to` (Jalali months). An empty or missing `products` parameter means all products.
- Units: prices and rates are rial per ton (or USD per ton). Codal `amount` fields are million rial. Codal energy: electricity quantity in MWh and rate in rial per MWh, gas and water quantity in m³ and rate in rial per m³. Tonnages (production, sales, balance figures, volumes) are tons.
- **Fallback prices for chain links.** Spreads and margins (`/api/overview` `links`, `/api/margins`) take every input and output price from the chosen `source`. A product that has **no price at all in that source in the 12 months ending at the month being computed** is priced, for that month, from the first other source that has a price for that month, in the order `ime`, `codal`, `bazaar`, `global`. A product the chosen source does cover keeps its gaps (a month without trades is not patched from another source). A link is computed for a month only when at least one of its prices (an input or the output) comes from the chosen source; a link that would be priced entirely from other sources has no spread for that month. Every use of a fallback is reported in a `fallback` array (see below); the node prices, price series and ratios are never substituted.
- `parse_status` values: `pending`, `parsed`, `needs_review`, `failed`, `deferred`.
- Admin list endpoints return arrays of rows that always carry an integer `id` (links are keyed by `code`).
- Outside this contract: `POST /mcp` is the read-only MCP server for Claude (bearer API token, not the session cookie). Its tools call the same metrics with the same parameters as the endpoints below, so a change here reaches them too; see `backend/orechain/mcp/tools.py` and README «Analysis with Claude (MCP)».

## Session

- `POST /api/login` `{username, password}` → `{username, role}`
- `POST /api/logout` → `{ok: true}`
- `GET /api/me` → `{username, role}`

## Meta

`GET /api/meta` →
```json
{
  "products": [{"code": "billet", "name_fa": "شمش (بیلت/بلوم)", "stage": "semi", "sort_order": 70}],
  "links": [{"code": "pellet_to_dri", "name_fa": "احیا مستقیم", "output": "dri",
             "inputs": [{"product": "pellet", "tons_per_ton": 1.45}], "gas_m3": 300, "elec_kwh": 110}],
  "companies": [{"ticker": "فخوز", "name_fa": "فولاد خوزستان", "profile": "integrated"}],
  "sources": [{"code": "ime", "name_fa": "بورس کالا"}],
  "freshness": [{"source": "ime", "name_fa": "بورس کالا", "last_date": "1405/09/14", "status": "ok"}],
  "months": {"min": "1396/01", "max": "1405/09"}
}
```
`freshness.status` is `ok`, `stale` or `empty`. Sources in freshness: `ime`, `codal`, `fx`, `bazaar`, `global`, `national`.

## Overview

`GET /api/overview?source=ime&ref=codal_domestic&method=norm&unit=rial` →
```json
{
  "ym": "1405/08", "unit": "rial",
  "ref": {"code": "codal_domestic", "name_fa": "نرخ شمش فولاد خوزستان (کدال، داخلی)", "value": 821402507, "ym": "1405/08"},
  "fx": {"free": 2940000, "nima": 1971463, "date": "1405/09/14"},
  "nodes": [{"product": "pellet", "name_fa": "گندله", "stage": "pellet",
             "price": 190000000, "price_ym": "1405/08", "change_pct": 3.1,
             "ratio_to_ref": 0.231, "official": {"min_pct": null, "max_pct": 23.5, "ref_product": "billet"},
             "last_week_price": 192000000, "last_week_date": "1405/09/12", "volume": 1250000}],
  "links": [{"code": "pellet_to_dri", "name_fa": "احیا مستقیم", "output": "dri",
             "inputs": [{"product": "pellet", "tons_per_ton": 1.45}],
             "spread": 150000000, "energy_cost": 45000000, "margin": 105000000, "margin_pct": 24.0,
             "ym": "1405/08", "fallback": [{"product": "scrap", "source": "bazaar"}],
             "missing": []}]
}
```
`links[].fallback` lists the products of that link priced from another source in month `ym` (empty array when none). `links[].missing` lists the product codes (inputs or output) that have no usable price in the latest complete month when the link has no spread at all (`ym` null) — all of the link's products when none of them is priced by the chosen source; empty otherwise.

`price` is the latest complete month's value for the chosen source; `change_pct` is versus the previous month; `official` is `null` when no official ratio applies.

## Series

- `GET /api/series/prices?products=billet,rebar&source=ime&unit=rial&grain=month&from=1400/01&to=1405/09` →
  `{"x": ["1400/01", ...], "unit": "rial", "grain": "month", "series": [{"key": "billet", "name_fa": "...", "data": [...], "volume": [...]}]}`
  `grain=day` gives Jalali day strings in `x` (IME trade days / bazaar days).
- `GET /api/fx?grain=month&from=&to=` →
  `{"x": [...], "series": [{"key": "free", "name_fa": "دلار آزاد", "data": [...]}, {"key": "nima", ...}, {"key": "gap_pct", "name_fa": "فاصله آزاد و نیما (٪)", "data": [...]}]}`

## Ratios

- `GET /api/ratios/ref?source=ime&ref=codal_domestic&products=&from=&to=` →
  `{"x": [...], "ref": {"code": "...", "name_fa": "..."}, "series": [{"key": "pellet", "name_fa": "...", "data": [0.22, ...]}], "bands": [{"product": "pellet", "ref_product": "billet", "min_pct": null, "max_pct": 23.5, "from": "1405/04", "to": null, "note": "..."}]}`
  Ratios are fractions (0.22 = 22%); band values are percentages.
- `GET /api/ratios/matrix?ym=1405/08&source=ime` →
  `{"ym": "1405/08", "products": [{"code": "...", "name_fa": "..."}], "matrix": [[1, 0.5, ...], ...]}` — `matrix[i][j]` = price of product i ÷ price of product j, `null` where a price is missing.
- `GET /api/ratios/pair?a=rebar&b=billet&source_a=ime&source_b=ime&from=&to=` → `{"x": [...], "series": [{"key": "ratio", "name_fa": "...", "data": [...]}]}`

## Margins

`GET /api/margins?method=norm&unit=rial&source=ime&from=&to=` →
```json
{
  "x": ["1404/01", "..."], "unit": "rial", "method": "norm",
  "links": [{"code": "pellet_to_dri", "name_fa": "احیا مستقیم", "output": "dri",
             "spread": [], "energy": [], "margin": [], "margin_pct": [],
             "fallback": [{"product": "scrap", "source": "bazaar", "months": 14}]}],
  "calibration": [{"ticker": "فخوز", "name_fa": "فولاد خوزستان", "ym": "1405/08", "k": 1.12, "flag": false}],
  "caveats": ["..."]
}
```
`links[].fallback` lists, per product priced from another source, how many months of the returned range used it (empty array when none).

`calibration` is filled for `method=actual` (actual energy cost ÷ norm-implied cost for integrated companies; `flag` true outside 0.7–1.4).

## Production vs consumption

`GET /api/balance?product=billet` →
```json
{
  "product": "billet", "name_fa": "...", "years": [1402, 1403, 1404, 1405],
  "measures": ["production", "import", "export", "consumption"],
  "monthly": {"production": {"1404": [12 numbers or null]}, "import": {}, "export": {}, "consumption": {}},
  "cumulative": {"production": {"1404": [12 numbers or null]}},
  "codal": {"production": {"1404": [12]}, "sales": {"1404": [12]}, "share_pct": {"1404": [12]}, "companies": ["فخوز"]},
  "has_national": true
}
```

## Codal

- `GET /api/codal/billet?from=&to=` →
  `{"x": [...], "rows": [{"ym": "1405/08", "domestic_rate": 821402507, "domestic_qty": 126117, "export_rate": 753318460, "export_qty": 17145, "blend_rate": 813254000, "usd_free": 2900000, "domestic_rate_usd": 283.2, "export_rate_usd": 259.8, "blend_rate_usd": 280.4, "prod_qty": 176818, "tracing_no": 1643680, "url": "https://www.codal.ir/...", "is_amendment": false}]}`
- `GET /api/codal/company?ticker=فخوز` →
  `{"ticker": "...", "name_fa": "...", "x": [...], "products": [{"raw_name": "اسلب", "product": "slab", "market": "domestic", "rate": [...], "sales_qty": [...], "prod_qty": [...], "amount": [...]}], "energy": [{"carrier": "gas", "qty": [...], "rate": [...], "amount": [...]}], "inputs": [{"raw_name": "سنگ آهن", "product": "ore", "qty": [...], "rate": [...], "amount": [...]}]}`
- `GET /api/codal/letters?ticker=&status=` → `[{"tracing_no": 1643680, "ticker": "فخوز", "title": "...", "period_end": "1405/08/30", "publish_dt": "1405/09/04 13:38:49", "is_amendment": false, "parse_status": "parsed", "url": "..."}]`

## Admin (role `editor`)

- `GET /api/admin/links` → `[{"id": 1, "code": "pellet_to_dri", "name_fa": "...", "output": "dri", "inputs": [{"product": "pellet", "tons_per_ton": 1.45}], "gas_m3": 300, "elec_kwh": 110, "note": "..."}]`; `PUT /api/admin/links/{code}` `{inputs: [{product, tons_per_ton}], gas_m3, elec_kwh, note}`
- `GET /api/admin/tariffs` → `[{"id": 1, "carrier": "gas", "ym": "1405/01", "rial_per_unit": 80800, "note": "..."}]` (gas per m³, electricity per kWh; each applies until the next one); `POST /api/admin/tariffs` `{carrier: "gas"|"elec", ym, rial_per_unit, note}` (upsert on carrier + ym); `DELETE /api/admin/tariffs/{id}`
- `GET /api/admin/official-ratios` → `[{"id": 1, "product": "pellet", "ref_product": "billet", "min_pct": null, "max_pct": 23.5, "from": "1405/05", "to": null, "note": "..."}]`; `POST /api/admin/official-ratios` (same fields without `id`); `DELETE /api/admin/official-ratios/{id}`
- `GET /api/admin/mapping/unmapped?source=ime|codal` → `[{"source": "ime", "raw_name": "...", "category": "1-1-6", "company": null, "count": 42, "last_seen": "1405/09/12"}]`
- `GET /api/admin/mapping/rules?source=` → `[{"id": 1, "source": "ime", "category": "1-1-6", "pattern": null, "company": null, "product": "rebar", "market": null, "is_benchmark": true, "priority": 10, "note": "..."}]`
- `POST /api/admin/mapping/rules` `{source, category, pattern, company, product, market, is_benchmark, priority, note}` → applies the rule and returns `{id, mapped_rows: n}`. `pattern` is a regular expression matched, case-insensitively, against the normalised name (Persian digits → Latin, ي/ك unified, half-spaces removed); `category` is exact or a prefix ending in `*`.
- `DELETE /api/admin/mapping/rules/{id}` → re-applies the remaining rules; returns `{mapped_rows: n}`
- `GET /api/admin/national-stats?product=&year=` → `[{"id": 1, "product": "billet", "year": 1404, "month": 8, "measure": "production", "cumulative_value": 12345, "status": "draft", "source_note": "..."}]`
- `POST /api/admin/national-stats` `[{product, year, month, measure, cumulative_value, source_note}]` (upsert as draft)
- `POST /api/admin/national-stats/upload` multipart file (`.xlsx` or `.csv`, columns: product, year, month, measure, cumulative_value, source_note) → `{rows: n, errors: [...]}`
- `GET /api/admin/national-stats/template` → an `.xlsx` file (`Content-Disposition: attachment`) with a data sheet holding the upload columns as its header row and a guide sheet (Persian) listing each column, the accepted product codes with their Persian names and the accepted measures. Uploading the unchanged template gives `{rows: 0, errors: []}`.
- `POST /api/admin/national-stats/approve` `{ids: [...]}`; `POST /api/admin/national-stats/unapprove` `{ids: [...]}` (back to draft); `DELETE /api/admin/national-stats/{id}`. Only approved rows appear in `/api/balance`.
- `GET /api/admin/prices?source=bazaar|global&product=` → `[{"id": 1, "product": "rebar", "source": "bazaar", "date": "1405/09/12", "price": 950000000, "currency": "IRR", "basis": "inc_vat", "location": "اصفهان", "note": null}]` (`currency` is `IRR` or `USD`, `basis` is `ex_vat` or `inc_vat`); `POST /api/admin/prices` (array of the same fields without `id`; upsert on product + source + location + date); `DELETE /api/admin/prices/{id}`; `POST /api/admin/prices/upload` multipart (`.xlsx`/`.csv` with those columns) → `{rows: n, errors: [...]}`; `GET /api/admin/prices/template` → an `.xlsx` template built the same way (data sheet + Persian guide sheet with product codes, `source`, `currency` and `basis` values)
- `GET /api/admin/collector-runs?limit=50` → `[{"collector": "ime", "window": "1405/09/01-1405/09/14", "status": "ok", "rows": 312, "error": null, "started_at": "...", "finished_at": "..."}]`
- `GET /api/admin/users` → `[{"id": 1, "username": "...", "role": "editor", "active": true}]`, `POST /api/admin/users` `{username, password, role}`, `PUT /api/admin/users/{id}` `{role, active, password?}`

## Mobile: data quality, provenance, opportunities, game

Added 2026-12-18 for the game-first iPhone app (`ios/`). Same conventions as above: under `/api`,
session cookie, any logged-in user (viewers included; the game writes only the caller's own
game rows), Persian text in `*_fa` fields, Jalali dates, Latin digits in JSON. Clients format
numbers themselves from `value` + `unit`. Every enum below is closed: a client may show an
unknown value as plain text but must not crash.

Units (`unit`): `rial_per_ton`, `usd_per_ton`, `rial` (free-market dollar in rial), `ratio`
(fraction, 0.22 = 22%), `pct` (3.1 = 3.1%), `ton`, `million_rial`, `score` (0–100 or −100..100
where stated), `z` (standard deviations), `percentile` (0–100), `count`.

Tehran time (`Asia/Tehran`) decides the game day. A game week runs Saturday–Friday; `week` is the
Jalali date of its Saturday.

### Provenance references

A `ProvRef` points at the evidence behind one number. Its fields are the query parameters of
`/api/provenance`:

```json
{"kind": "price", "product": "rebar", "source": "ime", "ym": "1405/08"}
```

| `kind` | fields |
|---|---|
| `price` | `product`, `source` (`ime`/`codal`/`bazaar`/`global`), `ym` or `day` |
| `fx` | `fx` (`free`/`nima`), `ym` or `day` |
| `codal` | `ticker`, `ym`, optional `product` |
| `ratio` | `product`, `ref` (a reference billet code) or `b` (another product), `source`, `ym` |
| `margin` | `link`, `method` (`norm`/`actual`), `source`, `ym` |

### `GET /api/provenance?kind=…&…`

```json
{
  "kind": "price", "title_fa": "قیمت میلگرد، بورس کالا، آبان ۱۴۰۵",
  "value": 650000000, "unit": "rial_per_ton",
  "method_fa": "میانگین وزنی معاملات شاخص میلگرد در ماه (ارزش ÷ تناژ)",
  "source": {"code": "ime", "name_fa": "بورس کالا", "url": "https://www.ime.co.ir/"},
  "period": {"ym": "1405/08", "from": "1405/08/01", "to": "1405/08/30", "day": null},
  "updated_at": "2026-12-18T19:00:00Z",
  "evidence": {"type": "ime_trades", "count": 312, "shown": 20, "qty_total": 1250000,
               "rows": [{"date": "1405/08/12", "symbol": "...", "goods_name": "...", "producer": "...",
                         "contract_type": "...", "qty": 2000, "price": 640000000, "value_rial": 1280000000000}]},
  "components": [],
  "links": [{"label_fa": "نامه در کدال", "url": "https://www.codal.ir/..."}]
}
```

`evidence.type` and its `rows`:
- `ime_trades`: as above, the trades behind the value, largest value first, at most 20 (`count` = all).
- `codal_letter`: `{"tracing_no", "title", "publish_dt", "url", "is_amendment", "rows": [{"raw_name", "product", "market", "sales_qty", "amount", "rate", "check_note"}]}` — the letter is also in `links`.
- `fx_days`: `rows: [{"date": "1405/09/12", "value": 1005000}]` (the days behind a monthly mean, or the one day), TGJU page in `links`.
- `manual`: `rows: [{"date", "value", "currency", "basis", "location", "note"}]` (manual bazaar/global prices).
- `computed`: for `ratio` and `margin`; `rows` is empty and `components` holds the parts:
  `[{"label_fa": "قیمت میلگرد", "value": 650000000, "unit": "rial_per_ton", "ref": ProvRef}]`, with
  `method_fa` giving the formula (e.g. spread = output − Σ tons_per_ton × input; energy = gas m³ × tariff + kWh × tariff).

404 with a Persian `detail` when there is no such value.

### `GET /api/quality`

```json
{
  "generated_at": "2026-12-18T19:00:00Z", "overall": "warn",
  "sources": [{"source": "ime", "name_fa": "بورس کالا", "status": "ok", "last_date": "1405/09/26",
               "last_run": {"at": "2026-12-18T15:30:00Z", "status": "ok", "rows": 120},
               "summary_fa": "...",
               "issues": [{"level": "warn", "code": "gap", "message_fa": "...", "detail": {}}]}],
  "completeness": [{"source": "ime", "key": "rebar", "name_fa": "میلگرد", "first": "1387/01", "last": "1405/09",
                    "expected": 225, "present": 220, "pct": 97.8, "missing": ["1399/01"]}],
  "codal_backfill": [{"ticker": "فخوز", "name_fa": "فولاد خوزستان", "first": "1397/03", "expected": 102,
                      "resolved": 80, "queued": 32, "failed": 0, "needs_review": 0,
                      "identity": "confirmed", "codal_name": "فولاد خوزستان"}],
  "audit": {"run_at": "2026-12-18T19:30:00Z", "refetch": 5,
            "checks": [{"source": "ime", "check": "reparse", "status": "ok", "message_fa": "...",
                        "counts": {"windows": 40, "diff_rows": 0}, "samples": []}]}
}
```

- `overall`, `sources[].status`: `ok` / `warn` / `fail` (`empty` for a source with no data).
- `issues[].code`: `stale`, `gap`, `outlier`, `parser_drift`, `refetch_diff`, `rate_mismatch`, `identity`, `unmapped`, `thin`, `cooldown`, `format`, `run_failed`.
- `audit` is the latest `python -m orechain audit` result, or `null` if it never ran. `checks[].check`: `reparse`, `refetch`, `outliers`, `unmapped`, `thin`, `rate`, `identity`, `amendments`, `letters`, `fx_refetch`, `fx_columns`, `fx_gap`; `status` adds `skipped` (e.g. the source cannot be reached). `samples` holds up to 10 example rows (free-form objects).
- `codal_backfill[].identity`: `confirmed`, `mismatch`, `unknown` (no letter fetched yet).
- `missing` lists at most 24 months (most recent first).

### `GET /api/opportunities?family=&limit=20`

```json
{
  "as_of": "1405/09", "generated_at": "2026-12-18T19:00:00Z",
  "items": [{
    "id": "cheap_vs_chain:rebar:1405/08", "family": "cheap_vs_chain", "family_fa": "ارزان نسبت به زنجیره",
    "direction": "cheap", "score": 87, "ym": "1405/08",
    "title_fa": "میلگرد نسبت به شمش در ارزان‌ترین ۱۰٪ تاریخ خود است",
    "summary_fa": "نسبت میلگرد به شمش ۱۰۸٪ است؛ میانگین ۲ سال ۱۲۱٪.",
    "why_fa": "...",
    "subject": {"type": "product", "code": "rebar", "name_fa": "میلگرد"},
    "metrics": [{"key": "ratio", "label_fa": "نسبت به شمش", "value": 1.08, "unit": "ratio"},
                {"key": "percentile", "label_fa": "صدک تاریخی", "value": 8, "unit": "percentile"}],
    "spark": {"x": ["1403/09", "..."], "data": [1.2, "..."], "unit": "ratio"},
    "provenance": [{"kind": "ratio", "product": "rebar", "ref": "codal_domestic", "source": "ime", "ym": "1405/08"}]
  }],
  "warnings": [{"source": "ime", "message_fa": "داده بورس کالا ۵ روز است به‌روز نشده؛ فرصت‌های آن کنار گذاشته شد."}]
}
```

- `family`: `cheap_vs_chain`, `margin_swing`, `company` (omit `family` for all; `limit` 1–100, default 20). Items are sorted by `score` (0–100) descending.
- `direction`: `cheap`, `expensive` (vs the chain), `improving`, `worsening` (margins), `discount`, `premium` (a company's sales rate vs the IME price), `growth`, `decline` (a company's volumes).
- `subject.type`: `product`, `link`, `company` (`code` = product code, link code or ticker). Company items' `subject` also has `product` (product code) and `market` (`domestic`/`export`).
- `spark` is the last 24 months of the item's key series (may be `null`).
- Only fresh sources produce items; a stale source produces a `warnings` entry instead.

### Game

Objects used below:

```text
Profile = {"username", "xp", "level", "level_title_fa", "level_floor_xp", "next_level_xp" (null at the top),
           "streak", "best_streak", "freezes", "played_today", "placement_done",
           "skills": [{"area", "name_fa", "rating", "answered", "correct"}], "badges_count",
           "league_points_week"}
Mission = {"id": "brief"|"quiz3"|"call", "title_fa", "progress", "target", "xp", "done"}
Card = {"id", "kind", "title_fa", "line_fa", "value" (number|null), "unit" (|null), "change_pct" (|null),
        "tone": "up"|"down"|"neutral"|"warn", "spark": {"x", "data", "unit"}|null,
        "extra": {} (kind-specific, e.g. mood: {"up": 9, "down": 4, "flat": 2}),
        "provenance": ProvRef|null, "opportunity_id": string|null}
Question = {"id", "round": "placement"|"daily"|"boss", "skill", "difficulty": 1|2|3, "template",
            "prompt_fa", "options": [{"key": "a", "label_fa"}], "time_limit_s",
            "chart": {"x", "series": [{"key", "name_fa", "data"}], "unit"}|null}
Prediction = {"id", "target", "name_fa", "horizon": "day"|"week", "period", "direction": "up"|"flat"|"down",
              "stake": 1|2|3, "base_value"|null, "base_period", "status": "open"|"won"|"lost"|"void",
              "result_value"|null, "change_pct"|null, "actual_direction"|null, "points"|null,
              "made_at", "resolved_at"|null}
Badge = {"code", "name_fa", "desc_fa", "icon" (SF Symbol name), "earned_at"|null}
LevelUp = {"level", "title_fa"}
```

- Skill `area`: `prices`, `ratios`, `margins`, `companies`, `fx`. Ratings start at 1000 (the placement round moves them).
- Card `kind`: `mood`, `mover`, `opportunity`, `fx`, `fact`, `warning`, `recap`.
- Levels: 1 شاگرد بازار (0 XP), 2 کارآموز (100), 3 معامله‌گر (300), 4 تحلیل‌گر (600), 5 کارشناس زنجیره (1000), 6 استاد بازار (1500), then a level per 600 XP with the title of level 6.
- Prediction targets: `billet_ime`, `rebar_ime` (horizon `week`: next week's average vs this week's average of IME benchmark trades; flat = within ±1%), `usd_free` (horizon `day`: the next TGJU close vs today's; flat = within ±0.3%); `hrc_ime` and `concentrate_ime` unlock at level 3. `period` is the target week (its Saturday) or day; `base_period` the week or day it is compared with. A call can be made or changed until `closes_at` (ISO time, UTC): the end of the base week or day, Tehran time. A period without data is `void` (stake returned). Chips: 6 per week across all calls.
- XP: brief 20; correct answer 10 × difficulty + up to 5 speed bonus; making a call 5; a won call 10 × stake; all three missions done: bonus 30. XP never decreases. League points (weekly) = XP earned that week + 10 × stake per won call − 5 × stake per lost call.
- Streak: a day counts when the brief is finished or at least one question is answered. Every 7th streak day earns a freeze (at most 2); one missed day uses a freeze instead of ending the streak.

`GET /api/game/today?since=<ISO time>` →
```json
{
  "day": "1405/09/27", "week": "1405/09/21", "now": "2026-12-18T19:00:00Z",
  "profile": Profile, "missions": [Mission], "missions_bonus": {"xp": 30, "claimed": false},
  "brief": {"done": false, "xp": 20, "cards": [Card]},
  "quiz": {"round": "daily", "questions": [Question], "answered": {"<question id>": {"correct": true, "choice": "a", "correct_choice": "a"}}},
  "boss": {"day": "1405/09/21", "done": false, "hp": 5, "questions": [Question]} or null,
  "predictions": {"chips_left": 4, "chips_total": 6,
                  "targets": [{"target": "billet_ime", "name_fa": "شمش (بورس کالا)", "horizon": "week",
                               "period": "1405/09/28", "closes_at": "2026-12-18T20:29:59Z", "unit": "rial_per_ton",
                               "base_value": 650000000, "base_period": "1405/09/21",
                               "spark": {"x": [], "data": [], "unit": "rial_per_ton"},
                               "mine": Prediction|null, "locked": false, "unlock_level": 1}],
                  "recent": [Prediction]},
  "league": {"period": "week", "rank": 2, "of": 3, "points": 140, "top": [LeaderRow]},
  "notifications": [{"id": "pred-12", "kind": "prediction_resolved", "title_fa": "...", "body_fa": "...", "at": "2026-12-18T05:00:00Z"}],
  "stale_sources": ["codal"]
}
```

- `quiz.round` is `placement` (5 questions, one per skill area) until the placement round is done, then `daily` (3 questions, at the user's level; the weakest skill comes up more often; a missed concept returns 2–3 days later).
- `boss` is set from Saturday on for that week (5 questions of difficulty 3, 2× XP, no `chart`); `hp` = boss questions not yet answered correctly.
- `notifications` are those newer than `since` (all of today's without it). `kind`: `prediction_resolved`, `top_opportunity` (a new item with score ≥ 80), `data_warning`, `level_up`, `badge`. They are for local notifications on the phone (no push yet).
- `questions` never carry the answer. `chart` is shown with the question only when it does not give the answer away.

`POST /api/game/brief` `{"day": "1405/09/27"}` → `{"xp": 20, "profile": Profile, "missions": [Mission], "level_up": LevelUp|null, "badges": [Badge]}`. Repeating it gives `xp: 0`.

`POST /api/game/answer` `{"question_id": "...", "choice": "a", "ms": 5400}` →
```json
{"question_id": "...", "correct": false, "correct_choice": "b", "explanation_fa": "...",
 "chart": {"x": [], "series": [], "unit": "ratio"}, "provenance": [ProvRef],
 "xp": 0, "speed_bonus": 0, "skill": {"area": "ratios", "rating_before": 1000, "rating_after": 988},
 "profile": Profile, "missions": [Mission], "level_up": null, "badges": []}
```
404 for an unknown question or one of another day (expired); 409 when already answered; 422 for a choice not among the options. `ms` is the time from showing the question; answers after `time_limit_s` count but get no speed bonus.

`POST /api/game/predict` `{"target": "billet_ime", "direction": "up", "stake": 2}` → `{"prediction": Prediction, "chips_left": 2, "profile": Profile, "missions": [Mission]}`. 409 after `closes_at`; 422 for a locked target, a bad direction or not enough chips.

`GET /api/game/profile` →
```json
{"profile": Profile, "badges": [Badge],
 "skill_history": [{"day": "1405/09/20", "area": "ratios", "rating": 1012}],
 "forecast": {"made": 12, "won": 7, "lost": 4, "void": 1, "hit_rate": 0.636,
              "baseline_hit_rate": 0.45, "beats_baseline": true, "best_run": 4},
 "records": {"best_streak": 9, "perfect_rounds": 2, "bosses_beaten": 1},
 "history": [{"day": "1405/09/20", "xp": 45}]}
```
`baseline_hit_rate` is how often "flat" would have been right on the same resolved calls.

`GET /api/game/leaderboard?period=week|all` → `{"period": "week", "week": "1405/09/21", "rows": [LeaderRow]}` with `LeaderRow = {"rank", "username", "points", "xp", "level", "streak", "me"}` (`points` = league points for `week`, XP for `all`).
