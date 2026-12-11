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
