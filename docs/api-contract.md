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

### IME settlement split: cash-paid and credit-allowed lots are never averaged together

Owner decision, 2026-12-21: "cash payment and credit payment, separate everything". The IME field «نوع تسویه» (`Tasvieh`) says how a lot may be paid; credit-allowed lots price higher (since 1400, monthly median: billet +2.7 %, rebar +2.0 %, galvanized +4.8 %).

- **Two groups**, for every IME product:
  - `cash` «پرداخت نقدی»: `Tasvieh` = «نقدی».
  - `credit` «با امکان پرداخت اعتباری»: `Tasvieh` = «نقدی / اعتباری» or «اعتباری». The report does not say how each buyer paid, so the label says "allowed", not "paid".
  - `unknown` «نامشخص»: the field is empty (old trades). Shown as its own group, never merged into a labelled one within a month.
- This is separate from the contract type (نقدی / سلف / نسیه), which the benchmark specs already fix.
- **One headline group per product**, fixed in the seeds and never switched by the data: `cash` when cash-paid benchmark lots traded in at least 95 % of the product's benchmark months since 1400, else the group that covers more months. Every single-number use (overview, ratios, margins, opportunities, game targets, MCP) takes the headline group. A month without headline lots is empty; it is not filled from the other group.
- **Unlabelled history:** a month in which none of the product's benchmark lots has a label uses the unlabelled lots as its headline, and the series marks the break.
- `GET /api/series/prices` with `source=ime` takes `settlement=headline|cash|credit|split` (default `headline`; other sources ignore it).
  - Every ime series entry gains `settlement` (`cash|credit|unknown`), `settlement_fa` and `headline: bool`; `breaks: [{"x": "1398/05", "reason_fa": "…"}]` marks where unlabelled history ends.
  - `split` returns up to three entries per product with keys `billet:cash`, `billet:credit`, `billet:unknown`.
- `GET /api/meta` products gain `ime_settlement` (`cash|credit`).
- `GET /api/provenance?kind=price&source=ime` takes the same `settlement` (default headline). Its rows gain `settlement` (IME's own text), the method line names the group and the contract types really used, and `other_group: {settlement, settlement_fa, price, qty_total, count}` gives the other group for the same period, or null.
- As built (backend):
  - The response of `GET /api/series/prices` (ime) carries `breaks` at the top level (every shown product's break points, one entry per point, inside the range; empty for `cash` / `credit`); each ime entry also carries its own `breaks`. Other sources have no `breaks`.
  - `GET /api/provenance` `settlement` is `headline|cash|credit|unknown`; `other_group` is a top-level field of the document (null when the shown group is `unknown` or the other group did not trade); `evidence` gains `settlement` / `settlement_fa` of the shown group.
  - Stored as `ime_trade.settlement` (IME's text, NULL when empty) and `product.ime_settlement`. A re-fetch that only adds a missing settlement is counted as `settlement_filled`, not as an update. `python -m orechain.collectors.ime_settlement` fills stored rows from the raw store (API answers and own-file imports, no network; run by the setup scripts after the mapping sync) and is idempotent.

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
- `POST /api/admin/mapping/rules` `{source, category, pattern, company, product, market, is_benchmark, priority, note}` → applies the rule and returns `{id, mapped_rows: n}`. `pattern` is a regular expression matched, case-insensitively, against the normalised name (Persian digits → Latin, ي/ك unified, half-spaces removed); `category` is exact or a prefix ending in `*`. For IME rules the pattern may be followed by field conditions, each a regular expression on the normalised trade field: `;producer=…`, `;contract=…` (contract type, e.g. `^نقدی( \(مچینگ\))?$`), `;talar=…` (hall); every condition given must match, and a trade without that field does not match (e.g. `^ورق گرم$;contract=^(نقدی|سلف)`). The name part may be empty (`;contract=^نقدی`). An invalid condition is a 422.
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
session cookie, any logged-in user (viewers included), Persian text in `*_fa` fields, Jalali dates, Latin digits in JSON. Clients format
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
| `global` | `series`, optional `instrument`, `day` (see "Global market series") |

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
- `global_series`: a global price taken from a chain series: `{"series", "instrument", "symbol", "provider", "bate", "unit", "attribution", "derived": true, "count", "rows": [{"date", "value", "currency", "fx_rate", "fx_basis": "day|month", "rial", "used", "corrected", "file_name", "import_id", "row_ref"}]}`.
- `import_file`: one published global value (`kind=global`), see "Global market series".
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

### Game (content only; the player's progress stays on the phone)

Decided 2026-12-18 by the owner: everything a player does — answers, XP, streak, calls, badges,
records, and their own trade/deal journal — is stored **in the app on the phone, not on the
server**. The server keeps no per-user game or journal data and has no endpoint that records a play.
It only generates each day's material from the data; the app grades answers, resolves calls and keeps
score itself, by the rules at the end of this section. Requests carry nothing about the player (no
level, no answers, no deals), so nothing about them reaches the server's logs either.

Objects:

```text
Card = {"id", "kind", "title_fa", "line_fa", "value" (number|null), "unit" (|null), "change_pct" (|null),
        "tone": "up"|"down"|"neutral"|"warn", "spark": {"x", "data", "unit"}|null,
        "extra": {} (kind-specific, e.g. mood: {"up": 9, "down": 4, "flat": 2}),
        "provenance": ProvRef|null, "opportunity_id": string|null}
Question = {"id", "skill", "difficulty": 1|2|3, "template", "concept", "prompt_fa",
            "options": [{"key": "a", "label_fa"}], "time_limit_s",
            "chart": {"x", "series": [{"key", "name_fa", "data"}], "unit"}|null,
            "answer": {"choice": "b", "explanation_fa", "chart": {...}|null, "provenance": [ProvRef]}}
Target = {"target", "name_fa", "horizon": "week"|"day", "unit", "unlock_level", "flat_band_pct",
          "period", "base_period", "closes_at", "base_value"|null, "spark": {"x", "data", "unit"}}
```

- Card `kind`: `mood`, `mover`, `opportunity`, `fx`, `fact`, `warning`, `recap`.
- Skill (`skill`): `prices`, `ratios`, `margins`, `companies`, `fx`.
- `concept` names what the question tests, independent of the day (e.g. `ratios.vs_mean.rebar`), so the app can bring a missed concept back on a later day with new data. `id` is unique and stable for the day.
- `answer` is in the payload so the app can grade offline. **The app must not show it, or anything derived from it, before the player has answered.** The question's own `chart` never gives the answer away.
- Target: `period` is the period being predicted (a week = its Saturday, or a day); `base_period` the one it is compared with (this week / today); `closes_at` (ISO, UTC) the end of `base_period`, Tehran time, after which a call on it can no longer be made or changed; `base_value` the base period's value so far (provisional while the period runs). `billet_ime`, `rebar_ime`: horizon `week`, the average price of IME benchmark trades, flat band ±1%; `usd_free`: horizon `day`, the TGJU close, flat band ±0.3%; `hrc_ime`, `concentrate_ime`: horizon `week`, `unlock_level` 3. A week target is in `targets` only while its weekly series is dense: IME benchmark trades in at least 6 of the 8 complete weeks before the current one (a thin series, such as HRC from Mobarakeh alone, is left out instead of voiding most calls); `/api/game/outcomes` still lists every target, so calls made earlier can be resolved.

`GET /api/game/content?day=1405/09/27` (`day` optional: default today, Tehran; up to 30 days back for a missed day; a future day → 422) →
```json
{
  "day": "1405/09/27", "week": "1405/09/21", "weekday": 6, "generated_at": "2026-12-18T19:00:00Z",
  "data_as_of": {"ime": "1405/09/26", "fx": "1405/09/27", "codal": "1405/08"},
  "brief": {"cards": [Card]},
  "pool": [Question],
  "placement": [Question],
  "boss": [Question],
  "targets": [Target],
  "notifications": [{"id": "opp-cheap_vs_chain:rebar:1405/08", "kind": "top_opportunity", "title_fa": "...",
                     "body_fa": "...", "at": "2026-12-18T15:30:00Z", "opportunity_id": "cheap_vs_chain:rebar:1405/08", "source": null}],
  "stale_sources": ["codal"]
}
```
- `weekday`: 0 = Saturday … 6 = Friday.
- `brief.cards`: 5–7 cards (a `warning` card when a source is stale).
- `pool`: the day's questions, up to 3 per skill area and difficulty that today's data supports (thin data → fewer). The app picks its daily 3 from it.
- `placement`: 5 questions, one per skill area, difficulty 1–2 (the same every day of a week).
- `boss`: 5 difficulty-3 questions for the whole week (generated from the week's Saturday; empty when the data cannot support them).
- `notifications`: data-driven only — `top_opportunity` (an opportunity with score ≥ 80 that appeared in the last 3 days) and `data_warning` (a source turned stale). `?since=<ISO>` returns only newer ones. Everything about the player (a call resolved, a level reached, a badge) is decided and notified by the app.
- The same `day` gives the same content until the data changes (a new collection can add or change questions); the app keeps the first content it fetched for a day, so ids stay stable for that day's play.

`GET /api/game/outcomes?from=1405/07/01` (`from` optional: default 12 weeks back, at most 1 year) →
```json
{"targets": [{"target": "billet_ime", "horizon": "week", "unit": "rial_per_ton",
              "values": [{"period": "1405/09/14", "value": 640000000, "n": 23, "final": true},
                         {"period": "1405/09/21", "value": 652000000, "n": 11, "final": false}]}]}
```
`n` is the number of trades (week) or 1 (day); `final` is true once the period has ended (Tehran time). A period without data is absent.

Server details (additions to the shapes above; clients may ignore them):

- Additive fields: `Question.opportunity_id` (string|null: the opportunity item the question is about); outcomes `from` (the first day covered).
- Question ids: `q…` pool (unique for the day), `p…` placement and `b…` boss (unique for the week). `concept` is `skill.template.subject` (e.g. `ratios.ratio_vs_mean.rebar`, `companies.sold_vs_ime.فخوز:billet`), or `skill.template` when the subject is the answer ("which product rose most?").
- `pool`: up to 3 per skill and difficulty, spread over that difficulty's templates, each about a different subject. `placement`: difficulty 1, 2, 1, 2, 1 for prices, ratios, margins, companies, fx (the other difficulty where the first has no data), from the data as of the week's Saturday. `boss`: one difficulty-3 question per skill that has one, then more from the others, up to 5 (fewer when the data supports fewer); its `chart` is null.
- The brief never has a `recap` card (the app makes its own from the player's results).
- Notifications: `top_opportunity` id `opp-<opportunity id>`, `at` = the Tehran start of the day the item first reached 80, or the last collector run that finished that day if later. `data_warning` id `warn-<source>-<last date>` (`warn-<source>-none` when there is no data), `source` = `ime`, `fx` or `codal`, `at` = the start of the first day the source counted as stale (IME 7 days, dollar 4, Codal 70 days after its last month); `body_fa` says what is affected.
- `base_value` is null until the base period has data: for a week target until the week's first benchmark trade (IME holds a product's main session on one or two days a week, so early in the week it is often null), for `usd_free` when there is no close within 4 days. A week target's `spark` (12 weeks) ends with the base week: its last point is that same value (null alike) and the point before it is last week's average, which the app can show meanwhile; `usd_free`'s `spark` (30 closes) ends with the latest close.
- Outcomes: a week's `value` is the volume-weighted average of the product's IME benchmark trades from Saturday to Friday; a day's is the TGJU close. `final` once the period's last Tehran day is over (a week from the Saturday 00:00 Tehran after it). `from` in the future or more than a year back → 422.
- Content is built on request and cached until a collector run starts or finishes, or an admin write; `generated_at` is when it was built.

Rules the app applies (all on the phone):

- **Daily loop** (Tehran day): the brief (20 XP), 3 questions, the call. Missions `brief`, `quiz3` (3 questions answered), `call` (at least one call made); all three: 30 XP bonus.
- **Questions:** 10 × difficulty XP for a correct answer + a speed bonus of up to 5 (`ceil(5 × time left ÷ time_limit_s)`); 0 XP when wrong or after the time limit. Difficulty unlocks with level: levels 1–2 → 1; 3–4 → up to 2; 5+ → up to 3. The weakest skill comes up more often; a missed `concept` returns 2–3 days later. Placement (5 questions) until done, before the first daily round. Boss: from Saturday, once a week, 5 questions, 2× XP, `hp` = boss questions not yet answered correctly.
- **Skill rating** per area, Elo-style, starts at 1000 (question rating 900 / 1100 / 1300 for difficulty 1 / 2 / 3; K = 32, 64 in placement).
- **Levels:** 1 شاگرد بازار (0 XP), 2 کارآموز (100), 3 معامله‌گر (300), 4 تحلیل‌گر (600), 5 کارشناس زنجیره (1000), 6 استاد بازار (1500), then a level per 600 XP with the title of level 6. XP never decreases.
- **Streak:** a day counts when the brief is finished or at least one question is answered. Every 7th streak day earns a freeze (at most 2); one missed day uses a freeze instead of ending the streak.
- **Calls:** up / flat / down with a stake of 1–3 chips from 6 per week (across all targets); editable until `closes_at`; 5 XP for making a call. Resolved from `/api/game/outcomes` once both `period` and `base_period` are final: `change_pct` = value(period) ÷ value(base_period) − 1; the actual direction is flat within ±`flat_band_pct`; a won call scores 10 × stake XP and points, a lost one −5 × stake points (XP never goes down); a period without data → `void`, stake returned.
- **Forecast skill:** hit rate of resolved calls vs the naive "always flat" baseline on the same calls ("did you beat doing nothing?").
- **Badges** (codes): `streak_7`, `streak_30`, `streak_100`, `perfect_round` (3/3), `calls_5_in_row`, `all_skills` (every skill area answered), `boss_slayer`, `deal_hunter` (5 opportunity details opened), `first_call`.
- **Trade journal** (the owner's own deals): kept only on the phone. To compare a deal with the market, the app uses the price series it downloads anyway (`/api/series/prices`, whole ranges); it never sends a deal's details to the server.

## Global market series (Platts, Fastmarkets/MB, Metal Expert, free official sources)

Added 2026-12-18 (licence enforcement removed the same day: there is no licence record, no
per-user or per-use filtering, every series is readable by any logged-in user, usable in
ratios and margins, and visible to the MCP tools and the MCP SQL tool). Global benchmark prices
come in as **files** (an export the subscriber downloads from their own account: Excel add-in or
dashboard XLSX/CSV), as **manual entries with evidence**, or from **free official files**
downloaded by the server (World Bank Pink Sheet, FRED, ECB). Nothing is scraped from any website.
Every stored number traces back to one stored file and row.

**Fixed catalog.** `seeds/global_series.yaml` defines each series once: a stable `code`, Persian and
English names, the chain `product` it informs (or none), and its **instruments**: one per provider
assessment (`provider`, `symbol` as the provider publishes it, `bate`, `calc_type`, `currency`, `uom`,
`basis`, `frequency`, `publish_weekday`, optional plain `attribution` text), each with **spec
versions** (`effective_from`, grade/spec text, Fe %, moisture %, notice URL). A spec change (e.g.
IODEX 62% → 61% Fe on 2026-01-02) is a new spec version and shows as a break in charts; values
across a break are never spliced. Each series names one `primary` instrument; one series per
product may be its `chain` series, whose primary (USD or IRR) feeds the chain's `global` price
source. `db seed` inserts missing rows and never changes existing ones (`--force` overwrites).
`attribution` is shown with the values and in provenance (e.g. "Source: World Bank Commodity Price
Data (The Pink Sheet), CC BY 4.0"); it is never enforced.

- `provider`: `platts`, `fastmarkets`, `metal_expert`, `argus`, `mysteel`, `kallanish`, `bigmint`, `steelorbis`, `world_bank`, `imf`, `fred`, `ecb`, `exchange`, `manual`.
- `bate`: `c` (close), `h`, `l`, `mid`, `low`, `high`, `settle`, `value`. Display value: `c` for Platts, `mid` for Fastmarkets, `value` otherwise. Bates are separate instruments; providers are never averaged together.
- `calc_type`: `assessment`, `weekly_avg`, `monthly_avg` (a provider's own average is stored as published, not recomputed).
- `uom`: `t`, `dmt`, `wmt`, `dmtu`, `mt`; `currency`: `USD`, `EUR`, `CNY`, `TRY`, `AED`, `SAR`, `INR`, `IRR`, or `rate` for FX series.
- `frequency`: `daily`, `twice_weekly`, `weekly`, `fortnightly`, `dekad`, `monthly`, `quarterly` (or unknown). Missing values are never forward-filled. Monthly and quarterly values (and `monthly_avg`) are stored on the first day of their month.

**Observations are never overwritten.** Natural key: (instrument, `assess_date`, `revision`). An import
of the same value is `unchanged` (also when it equals a pending or rejected revision); a different
value for a stored date becomes a **pending revision** that an editor accepts or rejects (accepting
supersedes the old row, which is kept); a provider-marked correction (Fastmarkets `Correction`,
Platts `isCorrected`) is still pending but flagged `corrected`. An exact re-upload of a file (same
SHA-256) is refused as a duplicate (409, also on a dry run). Rows are `rejected` (and reported in
`problems`) for a bad or future date, a non-numeric or non-positive value (premiums may be
negative), a currency or unit that contradicts the catalog, or two different values for one date
in one file (with a `revision` column the highest revision wins).

### Read endpoints (any logged-in user)

- `GET /api/global/series` → `[{"code", "name_fa", "name_en", "product", "unit_display", "primary": Instrument, "instruments": [Instrument], "latest": {"date", "value", "unit", "instrument"}|null, "stale": bool}]`
  with `Instrument = {"id", "provider", "symbol", "bate", "calc_type", "currency", "uom", "basis", "frequency", "attribution", "spec": {"effective_from", "text", "fe_pct", "moisture_pct"}}`.
  `latest` is the primary's latest current value (or, while the primary has none, the newest of the other instruments); `stale` when it is older than its frequency allows (daily 7 days, twice weekly 10, weekly 14, fortnightly 21, dekad 20, monthly 62, quarterly 120). Additive: series `chain`, `rank`, `p1`, `note`; instrument `provider_fa`, `unit`, `publish_weekday`, `description`, `status`, `primary`, `replaces`, `code_public`, `verify`, `verify_note`, `last_date`, `count`, `pending`; `latest.gdate`, `latest.corrected`.
- `GET /api/global/series/{code}?instrument=&from=&to=` → `{"code", "instrument": Instrument, "x": ["1405/09/12", ...], "values": [...], "gdates": ["2026-12-03", ...], "breaks": [{"date", "from_spec", "to_spec", "notice_url"}], "corrected": ["1405/09/10"], "attribution"}` (`from`/`to` Jalali days; current values only). Additive: `name_fa`, `name_en`, `unit`, `preliminary` and `pending` (Jalali days), `breaks[].gdate`.
- Provenance: `kind=global` with `series`, optional `instrument`, and `day` → `evidence.type = "import_file"`: `{"file_name", "sha256", "preset", "imported_by", "imported_at", "row_ref", "revisions": [{"value", "recorded_at", "status", "import_id"}], "evidence_file": {"name", "sha256"}|null}`; the document's top-level `attribution` carries the instrument's attribution. A daily instrument needs a value on that day; for others the latest value within the staleness window before it is shown.
- The chain's `global` price source (prices, ratios, margins, overview) uses each product's primary instrument, monthly mean of its values for a month, converted with the free dollar of the same day (daily) or month (monthly); the conversion is reported in `fallback`/`method_fa` as derived. A Jalali month that contains a spec break uses only the values from the break on. Price provenance for such a product has `evidence.type = "global_series"` (each value with its file, row and the rate used) and `components` that refer to `kind=global`. Manual `price_obs` rows with `source=global` remain valid and are used where no series covers the product.

### Admin endpoints (role `editor`)

- `POST /api/admin/global/import` multipart: `file` (`.xlsx`/`.csv`; `.xls` is refused with a request to save as `.xlsx`; at most 20 MB), `preset` (`platts_excel`, `fastmarkets_excel`, `generic`, `world_bank_pink_sheet`, `fred_csv`, `ecb_csv`), `dry_run` (default `true`), optional `date_order` (`dmy`/`mdy`, only for slash dates whose order the file does not show) and `note` → `{"import_id"|null, "dry_run", "preset", "sha256", "rows": n, "inserted": n, "unchanged": n, "revised": n, "rejected": n, "unknown_symbols": [...], "problems": [{"row_ref", "message_fa"}], "preview": [{"row_ref", "series", "symbol", "bate", "date", "value", "status": "new|unchanged|revised|rejected"}]}` (preview: first 50 rows; additive `skipped` count and preview `instrument_id`, `gdate`, `old_value`, `corrected`, `message_fa`). Presets auto-detect columns (symbol/assessment code, description, date, bate or low/high/mid/close, currency, unit); an unknown layout is a 422 that lists the columns found. A symbol that is not in the catalog is reported, never stored. An apply with no usable row is a 422 and stores nothing.
- `POST /api/admin/global/manual` multipart: `instrument_id`, `date` (Jalali), `value`, `note`, `evidence` (a PDF/PNG/JPG/XLSX of the source, required), optional `dry_run` (default `false`) → the same shape as an import of one row (preset `manual`).
- `GET /api/admin/global/template` → an `.xlsx` template for the `generic` preset (columns `provider, symbol, bate, assess_date, value, currency, uom, basis, calc_type, note` + a Persian guide sheet listing the catalog).
- `GET /api/admin/global/imports` → `[{"id", "file_name", "sha256", "preset", "provider", "imported_by", "imported_at", "inserted", "unchanged", "revised", "rejected"}]` (additive `kind`, `rows`, `skipped`, `status`, `source_url`, `evidence_file`).
- `GET /api/admin/global/revisions?status=pending` (`pending`, `accepted` or `rejected`) → `[{"id", "series", "instrument", "date", "old_value", "new_value", "change_pct", "corrected", "import_id", "recorded_at"}]` (`instrument` = `{"id", "provider", "symbol", "bate", "calc_type"}`; additive `gdate`, `status`, `revision`, `decided_by`); `POST /api/admin/global/revisions/{id}/accept` and `/reject` → the revision (404 unknown id, 409 when already decided).

## Data admin: sources, backup + reset, re-collect, own files; password

The owner can see what each source holds, wipe it (always after a backup), fetch it again from the source, or fill it only from their own files. Role `editor` for everything under `/api/admin/data`. All texts the user sees are Persian.

Sources: `ime` (ime_trade, its raw documents), `codal` (codal_letter, codal_fact, company_month, company_energy_month, company_input_month, codal state, raw documents), `fx` (fx_rate, raw), `global` (mkt_obs, mkt_import, raw `global`/`global_evidence`; the catalog mkt_series/instrument/spec_version is kept), `manual` (price_obs rows entered or uploaded by people, national_stat). Never touched by a reset: users, api_token, audit_log, product, company, mapping_rule, chain_link(+inputs), energy_tariff, official_ratio, the global catalog, settings.

### Password
- `POST /api/me/password` `{current, new}` → `{ok: true}`; 422 if `new` is shorter than 8 characters (`MIN_PASSWORD`), 403 if `current` is wrong. Writes an audit-log entry; other sessions of that user stay valid.
- CLI on the server: `python -m orechain user passwd <name>` (asks twice; same rules; audit entry). Use it when nobody can log in.

### `GET /api/admin/data/sources`
→ `[{"source": "ime", "name_fa": "بورس کالا", "rows": 101846, "first": "1387/01/05", "last": "1405/09/18", "raw_files": 4120, "raw_bytes": 812345678, "last_run": {"collector": "ime", "status": "ok", "finished_at": "2026-12-18T15:31:02Z", "message": null}, "auto": true, "job": null}]`
- `first`/`last` are Jalali dates of the data itself (trade date, letter period end, fx day, assessment date, observation date); null when empty.
- `auto`: whether the scheduler collects this source automatically (`manual` is always `false`, and cannot be switched on).
- `job`: the source's queued or running re-collect job (same object as in `/jobs`), or null.
- Added fields: `tables` (row count per table of the source), `imports` (own files imported; for `global` the non-collector imports), `raw_sources` (raw-store source names counted in `raw_files`/`raw_bytes`, e.g. `["ime", "import_ime"]`); `last_run` also has `window` and `started_at`.

### `PUT /api/admin/data/sources/{source}` `{auto: bool}` → the source row
Turns automatic collection on or off. The scheduler reads the switch before each run and skips a source that is off (logged as `skipped: off`). Stored in `<data>/settings.json` (no migration). `ORECHAIN_SCHED_JOBS` still decides which jobs exist at all.
- 404 for an unknown source, 422 for `manual` with `auto: true`. Audit entry `data.auto`.
- `audit` keeps running with a source off, but does not re-fetch from a source that is off. `scheduler --job <name>` still runs a job by name (with a warning); `scheduler --once` skips it.

### `POST /api/admin/data/reset` `{source, confirm}` → `{ok: true, backup: "backups/20261221-103000-reset-ime", deleted: {"ime_trade": 101846, "raw_document": 4120}}`
- `source` is one of the sources or `all`; `confirm` must equal `source` (the user types it), otherwise 422.
- First makes a full backup (SQLite online backup of app.db plus the codal state file) into `<root>/backups/<stamp>-reset-<source>/`; if the backup fails nothing is deleted and the answer is 500 with the reason.
  - As built: the backups folder is `ORECHAIN_BACKUP_DIR` when set (default `<root>/backups`, the folder `scripts/linux/backup.sh` uses; its retention only prunes its own `yyyymmdd-HHMMSS` folders, so reset backups stay until deleted by hand). `backup` is relative to the project root when the folder is inside it, otherwise absolute. The folder holds `app.db` (checked with `integrity_check`), `manifest.json` (row counts) and copies of `codal_state.json`, `scheduler_state.json`, `settings.json` and `ime_symbol_category.yaml` when present; a failed backup folder is renamed `…-FAILED`.
- Then deletes that source's rows (listed above) and moves its raw files into the same backup folder (`raw/<source>/...`), so the wipe can be undone by restoring the backup.
- Refused with 409 while a re-collect job for that source is queued or running (also while one of its collectors has been `running` for less than 2 hours, e.g. the scheduler is mid-run).
- Writes an audit-log entry with the counts. Metrics caches are invalidated.
- As built: also deletes the source's `data_import` rows (own files) and its `raw_document` rows (`deleted` lists both). `ime` first writes the symbol-code lookup to `<data>/ime_symbol_category.yaml` (see Own files) so own-file imports keep working after the wipe; `codal` keeps the 24-hour cool-down in `codal_state.json` and forgets only which companies were fully listed. Added response fields: `raw_files_moved`, `at`.
- CLI: `python -m orechain data reset --source ime|codal|fx|global|manual|all [--yes]` (asks for the typed source name without `--yes`).

### Re-collect
- `POST /api/admin/data/recollect` `{source, from?}` → the job. `source` is `ime`, `codal`, `fx` or `global`; `from` is a Jalali month (`1400/01`, default: the source's usual backfill start). 409 if a job for that source is already queued or running.
- `GET /api/admin/data/jobs` → `[{"id": "ime-20261221-103500", "source": "ime", "from": "1400/01", "status": "queued|running|done|stopped|failed", "progress": {"done": 120, "total": 410, "unit": "window"}, "rows": 31234, "started_at": "...", "finished_at": null, "message": "…", "next_try_at": null}]` (newest first, last 20).
- `POST /api/admin/data/jobs/{id}/cancel` → the job with status `stopped` (finishes the current request first).
- A job only queues a request file in `<data>/jobs/`. The scheduler process runs it with the existing collectors and their rules: User-Agent `orechain-monitor/0.1`, at least 1 s between requests, no retry around a refusal. A 401/403/429/451 or a non-data answer stops the job with status `stopped` and the reason in `message`.
- Codal keeps its 24-hour cool-down: a Codal job waits between rounds, `next_try_at` says when it continues, and `message` explains that a full Codal history takes days.
- CLI: `python -m orechain data recollect --source ime|codal|fx|global [--from 1400/01]` (queues the same request) and `python -m orechain data jobs`.
- As built:
  - `from` defaults: `ime` 1387/01; `codal`, `fx` and `global` their full history. A month after today is a 422. Added job fields: `requested_by`, `requested_at`; `ime` also `to` (the day the window list ends).
  - The scheduler works one slice of the oldest due job after each tick (`ORECHAIN_JOBS_SLICE_SECONDS`, default 300), so its own jobs keep their slots; the job file is saved after every window, so a restart continues where it stopped. `ime`: Jalali-month windows newest first for groups 1-1, 1-49, 1-97 (`progress.unit` `window`, re-fetching windows already `ok`). `fx`: both TGJU series in full (`series`), rows before `from` dropped. `global`: the three free sources in full (`source`). `codal`: first lists the tracked companies' letters since `from`, then fetches report pages in rounds of at most `ORECHAIN_CODAL_MAX_REPORTS_PER_RUN`, parsing after each round, with `ORECHAIN_JOBS_CODAL_ROUND_HOURS` (default 12) between rounds (`progress.unit` `letter`); during a cool-down it waits with `next_try_at` = its end.
  - Cancel writes `<data>/jobs/<id>.cancel`; `/jobs` shows the job `stopped` at once, the scheduler finishes the request in flight and records it. 404 for an unknown id; cancelling a finished job returns it unchanged. Audit entries `data.recollect` and `data.recollect.cancel`.
  - CLI extras: `data jobs --run` works due jobs now in the foreground (it takes the scheduler lock, so it refuses while the scheduler runs) and `data cancel <id>`.

### Own files
- `GET /api/admin/data/template?source=fx|codal` → `.xlsx` template (data sheet + Persian guide sheet), like the other templates. (`source=ime` is a 422 that says to export the report from ime.co.ir.)
- `POST /api/admin/data/import?source=ime|fx|codal&dry_run=true` multipart `file` (`.xlsx` or `.csv`, at most 20 MB) → `{dry_run: true, file: {name, sha256, rows}, inserted, updated, unchanged, skipped, errors: [{row: 12, message_fa: "…"}], preview: [first 20 parsed rows], detected: {layout: "ime_trade_report", columns: {...}}}`. Default `dry_run=true`; apply with `dry_run=false`.
  - Every file is kept in the raw store with its SHA-256; the same file again is a 409. Rows keep a reference to their file and row.
  - `ime`: **changed** — the trade report exported from ime.co.ir as it comes (`tableExport.csv`: UTF-8 with BOM, comma-separated, one row per trade of one or more days, every hall; or the same table saved as `.xlsx`; told apart by content). Headers (whitespace, BOM, ی/ک and digits normalised) → IME API fields: نام کالا GoodsName, نماد Symbol, تالار Talar, تولید کننده ProducerName, نوع قرارداد ContractType, قیمت پایانی میانگین موزون Price, ارزش معامله (هزارریال) TotalPrice, قیمت پایانی Price1, پایین ترین MinPrice, بالاترین MaxPrice, قیمت پایه عرضه ArzeBasePrice, حجم عرضه arze, تقاضا taghaza, حجم قرارداد Quantity, واحد Unit, تاریخ معامله date, تاریخ تحویل DeliveryDate, مکان تحویل Warehouse, عرضه کننده ArzehKonandeh, تاریخ قیمت تسویه SettlementDate, کارگزار cBrokerSpcName, نحوه عرضه ModeDescription, روش خرید MethodDescription, نوع بسته بندی PacketName, نوع تسویه Tasvieh, نوع ارز Currency, کد عرضه arzehPk. Required: نام کالا, نماد, نوع قرارداد, قیمت پایانی میانگین موزون, حجم قرارداد, واحد, تاریخ معامله; an unknown layout is a 422 that lists the columns found.
    - Numbers may carry thousands separators and Persian digits; units are the API's (rial per kg, thousand rial, tons). Each row becomes the dict the IME API returns (`xTalarReportPK` 0, `Tasvieh` passed through and not stored) and goes through the collector's own path: `convert_row`, its synthetic report keys, the mapping rules and benchmark specs, `upsert_trades`. Unsold rows (tons 0) are kept with empty prices, as collected.
    - The file has no category: it comes from the symbol's commodity code (the second dash part, `KSC-BSG194X-00` → `BSG194X`) via `seeds/ime_symbol_category.yaml` (code → trades per category, generated from the collected history; a code in several categories takes the most common one), overridden per code by `<data>/ime_symbol_category.yaml` (written by an `ime` reset) and summed with the live `ime_trade` history. Rows whose code is unknown are not in the chain (aluminium, copper, cement, tissue paper, …): skipped and listed in `outside_chain: [{goods_name, rows, reason: "خارج از زنجیره"}]`. `python -m orechain data ime-categories` refreshes the seed file from `ime_trade`.
    - Per day and category group (1-1 steel, 1-49 iron ore, 1-97 sponge iron): when nothing is stored for it, the rows are inserted. When the IME API already answered for it (stored API rows, or an `ok` collector window that ran after that day and after the last `ime` reset) or an earlier file did, nothing is inserted or replaced: the file is compared with the stored rows on (symbol, contract type, tons, price, offered) and `compare: [{date, group, origin: "api"|"file", file_rows, db_rows, equal, different: [{file, db, fields}], only_in_file: [...], only_in_db: [...]}]` lists every difference; on apply the comparison is written to the audit log (`ime.file_check`). To load a different file for such a day, reset `ime` first (the per-day `days: [{date, group, action: "insert"|"compare", rows, origin?, message_fa?}]` says so).
    - When the collector later fetches a day and group that holds file rows, the API rows replace them (audit `ime.replace_file_rows` "replaced N file rows for <group> on <days>"). A row is from a file when `ime_trade.import_id` is set.
    - Added fields: `chain_rows`, `products` (per product code: `rows`, `benchmark_trades`, `benchmark_tons`), `outside_chain`, `days`, `compare`; `preview` rows carry `product`, `is_benchmark`, `category` and `status` (`new`, `equal`, `different`, `only_in_file`).
  - `fx`: columns date (Jalali), free, nima (rial per USD). As built: Persian headers تاریخ / آزاد / نیما also work; at least one of free/nima per row; the value becomes that day's close (`updated` when it changes a stored rate; `preview` shows `old_value`).
  - `codal`: columns company (ticker), month (Jalali `yyyy/mm`), product, market (`domestic`/`export`), tonnage, amount_rial, note. Stored as entered by the user (shown in provenance as manual with who and when).
    - As built: optional `prod_tonnage` (production, tons); at least one of tonnage, amount_rial, prod_tonnage. `product` is a product code, its Persian name, or the row name as in the Codal report (mapped by the `codal` rules). Stored in `company_month` (amount in million rial, rate = amount_rial ÷ tonnage, `check_note` «ورود از فایل: …», no letter). An imported row replaces the collected rows of the same company, product, market and month (`replaced_codal_rows`, warned in the dry run); a later Codal parse and `map` keep imported rows.
  - Added response fields: `source`, `import_id` (on apply), `errors_total` (`errors` shows at most 200), `warnings: [message_fa]`, `detected.format` (`csv`/`xlsx`), `detected.sheet`, `detected.header_row`. A 409 for the same file also on a dry run. An apply with no usable row (fx, codal; for ime: no chain row) is a 422 and stores nothing; an ime apply whose days are all compare-only stores the file and the comparison. Audit entry `data.import.<source>`.
  - `GET /api/admin/data/imports?source=` → `[{"id", "source", "file_name", "sha256", "layout", "imported_by", "imported_at", "rows", "inserted", "updated", "unchanged", "skipped"}]` (newest first, 50).
  - CLI: `python -m orechain data import --source ime|fx|codal FILE [--apply]` (dry run by default; prints the same JSON) and `python -m orechain data sources`.
  - `manual` and `global` keep their existing uploads (`/api/admin/prices/upload`, `/api/admin/global/import`).
- Provenance (`/api/provenance`) shows imported rows with evidence type `import_file` (file name, sha256, row, who, when).
  - As built: for `price` (ime), `fx` and `codal`, every evidence row from a file carries `import_id`, `file_name` and `row_ref` (the file row, e.g. `"49"`, or `"<sheet>!12"` for xlsx), and the evidence has `files: [{import_id, file_name, sha256, imported_by, imported_at}]`. When every row behind the value is from files, `evidence.type` is `import_file`, `source_type` is the usual type (`ime_trades`, `fx_days`, `codal_letter`) with its fields and rows kept, plus the main file's `import_id`, `file_name`, `sha256`, `imported_by`, `imported_at`.
