# Iron Ore Chain Monitor (پایش زنجیره سنگ آهن تا فولاد)

## Context

You want one place to watch Iran's whole chain — iron ore → concentrate → pellet → sponge iron/scrap → billet/bloom & slab → rebar, beam, HRC, CRC, coated sheet, pipe — together: production vs consumption by year, prices, the free-market dollar, margins (raw spread, and spread minus energy), Khuzestan Steel's monthly Codal billet rate, each product's ratio to that rate, and every product's ratio to every other.

Decisions you made: a web app for the team, built and run on this PC first and movable to a server later; Persian right-to-left with the Jalali calendar; prices from IME, Codal, the open market and global benchmarks; production/consumption collected from public sources; energy cost shown two ways (actual from Codal, and norms × tariffs); history as deep as each source allows.

The project folder is empty, so this is a new build.

## What research established

Checked from this PC with plain requests, no key or proxy:

| Need | Source | Status |
|---|---|---|
| Codal billet rate, company sale rates, production/sales, raw-material purchase rates, energy use and cost | `search.codal.ir/api/search/v2/q` (monthly reports, letter code ن-۳۰) → `codal.ir/Reports/MonthlyActivity.aspx` (embedded `var datasource` JSON; tables `ProductionAndSales`, `BuyRawMaterial`, `Energy`, `SourceUsesCurrency`) | Works. Khuzestan Steel Aban 1405 parsed: domestic billet 821,402,507 rial/t, domestic slab 937,054,173 rial/t |
| IME trade prices and volumes | `POST ime.co.ir/.../imedata.asmx/GetAmareMoamelatList` (dates must be Jalali; `fari:false`; price is rial/kg), with category IDs for billet, slab, HRC, CRC, galvanized, rebar, beams, scrap, concentrate, pellet, lump/graded ore, DRI, HBI | Works. All chain products present |
| Free-market USD, NIMA | `api.tgju.org/v1/market/indicator/summary-table-data/price_dollar_rl` (daily since 2011) and `…/nima_sell_usd` (1,903 days) | Works. Unofficial; GitHub archive `SamadiPour/rial-exchange-rates-archive` as fallback |
| National production, import, export, apparent consumption | Steel Producers Association (`steeliran.org/statistics-and-information`), cumulative monthly reports 1391–1404 | Reachable, but PDF and image only — no machine-readable feed |
| Official pricing ratios (e.g. concentrate 17% of IME billet; rebar 111–120% of bloom) | Published notices; change every few months | Entered as dated settings |
| Gas/electricity tariffs, per-ton energy norms | Notices and news; norms are general industry figures | Entered as dated, editable settings |
| Open-market (bazaar) prices | `ahanonline.com` reachable; no API, no history | Collected from start date; older history by file import |
| Global benchmarks (62% Fe ore, export billet FOB) | No free reliable feed found (Yahoo refused the request) | File import / manual entry first |

Three consequences:

- **National production vs consumption cannot be fully automatic.** Listed companies' Codal figures are summed automatically (a partial view); national totals come from an entry/upload page filled from the association's monthly report, with a draft → approved step.
- **Bazaar and global prices start thin.** They build up from the day collection starts unless you have history to import.
- **Energy norms and conversion coefficients are starting defaults, not facts.** They are editable and should be reviewed by someone who knows the plants.

## Approach

### Stack

- **Backend:** Python 3.12, FastAPI, SQLAlchemy + Alembic, SQLite (WAL mode; schema kept PostgreSQL-compatible), `httpx`, `persiantools` for Jalali, pandas for metric calculation.
- **Scheduler:** a separate process (`python -m orechain scheduler`), not inside the web server, so restarts and reloads never double-run or drop collection.
- **Frontend:** React + TypeScript + Vite + ECharts with React Router and TanStack Query only. Right-to-left layout and text, time axes left-to-right. Vazirmatn font bundled — no CDNs, so it works on an Iranian network. Built to static files served by FastAPI.
- **Access:** per-user login (hashed passwords, session cookie), roles viewer and editor, added before the app is opened to the network.
- **Packaging (no Docker — not installed here):** locked dependencies, an offline `wheels/` folder, the built frontend committed, `.env` config, `run_web.ps1`, `run_scheduler.ps1`, `backup.ps1`. Moving to a server = copying the folder and `data/`.

### Folder layout

```
backend/orechain/
  core/          config, db, jalali.py, textnorm.py   # Persian digits, ي/ی ك/ک, half-space
  models/
  collectors/    fx_tgju.py  ime.py  codal_search.py  codal_report.py  bazaar.py
  parsers/codal/ detect.py  monthly_v1.py …           # one parser per report format
  mapping/       metrics/ (prices, ratios, margins, balance)
  api/   cli.py   alembic/   tests/fixtures/           # saved Codal pages, IME responses
frontend/src/    pages/  charts/  api/  fa.ts  assets/fonts/
seeds/           products, chain_links, companies, mapping_rules, official_ratios, tariffs (.yaml)
data/            app.db   raw/                         # raw responses, gzip, indexed in the DB
scripts/         run_web.ps1  run_scheduler.ps1  backup.ps1
```

### Data model

- **Reference:** `product` (code, Persian name, stage, benchmark spec); `company` (ticker, fiscal year end, single-step or integrated); `mapping_rule` (source, pattern/category → product, priority); `chain_link` (output product, route, gas m³/t, electricity kWh/t, valid-from) with `chain_link_input` (several inputs per link, e.g. sponge iron + scrap → billet; tons per ton); `energy_tariff` and `official_ratio` with effective dates.
- **Ingest:** `raw_document` (source, key, hash, file path), `collector_run` (window, status, rows, error).
- **Facts, at native grain:** `ime_trade` (one row per trade, unique on IME's report key, price converted to rial/ton); `codal_letter` (tracing no, period, amendment flag, superseded-by, format signature, parse status); `codal_fact` (everything parsed, long format); `company_month`, `company_energy_month`, `company_input_month` (resolved monthly rows); `price_obs` (bazaar/global, with a **basis** field: with/without VAT, delivery point); `fx_rate`; `national_stat` (cumulative value, draft/approved, source upload).
- **Other:** `user`, `audit_log`.
- Metrics are computed per request and cached — no stored metric tables. Monthly views aggregate from native grain, so the overview can also show the latest week.

### Collectors

Four re-runnable stages, each a CLI command: **fetch** (save raw) → **parse** → **map** (unmatched names go to a review queue) → **resolve** (canonical monthly rows).

- **IME:** by category ID, not name; one benchmark spec per product (e.g. bloom 150×150 5SP, rebar 14–20 A3); weekly windows for backfill, daily after. Zero rows on a trading day is recorded as a failure.
- **Codal:** per tracked ticker, page the search until empty; single-threaded with a delay and backoff.
  - A report is identified by company + period end; every version is kept and the latest published one is canonical (amendments supersede).
  - Columns are found by header text («دوره یک ماهه», «از ابتدای سال مالی», «اصلاحات»), never by position.
  - Each parser accepts known format signatures only; unknown formats go to "needs review" instead of being guessed.
  - Monthly value = one-month column, cross-checked against year-to-date differences (flag if >0.5% apart); rate recomputed as amount ÷ quantity and compared with the reported rate.
  - Reports older than the embedded-JSON format are deferred; for those, only the billet rate is backfilled by hand.
- **FX:** TGJU free and NIMA; full history once, then daily.
- **Bazaar:** daily price tables from ahanonline, only if the site's terms permit it (checked at build time); otherwise file import.
- **Tracked tickers (confirmed against Codal during the build):** فخوز, فولاد, ذوب, هرمز, کاوه, فخاس, کگل, کچاد, کنور, plus DRI, rolling and pipe makers added from the admin page.

### Metrics (rial and free-market USD)

- **Monthly price:** volume-weighted for IME; Codal domestic rate; monthly mean for bazaar/global, normalised to the same basis (ex-VAT) before any cross-source ratio.
- **Codal billet rate:** Khuzestan Steel «بلوم، بیلت» one-month amount ÷ quantity — domestic by default, switchable to export or the blend.
- **Ratio vs Codal billet:** product price ÷ Codal billet rate, with the official ratio band in force overlaid. Same view against the IME average billet.
- **Cross ratios:** matrix of every product ÷ every other for a chosen month; time series for any pair.
- **Margin 1 (spread):** output price − Σ(input tons per output ton × input price), in rial, USD and % of output price. Links: concentrate→pellet, pellet→DRI, DRI+scrap→billet/slab, billet→rebar/beam, slab→HRC, HRC→CRC/coated/pipe.
- **Margin 2 (spread − energy):**
  - *Norms:* gas norm × gas tariff + electricity norm × electricity tariff for that month.
  - *Actual:* for single-step producers (pelletisers, DRI makers, rollers), Codal energy cost ÷ production. For integrated producers the energy table is not split by product, so it is not allocated: their actual unit rates (rial/m³, rial/kWh) are applied to the norms, a calibration factor (actual cost ÷ norm-implied cost) is shown and flagged outside 0.7–1.4, and a whole-company margin per ton of crude steel is given.
  - Labelled caveat: Codal shows purchased energy only; self-generated power is not visible.
- **Production vs consumption:** national production, import, export and apparent consumption (production + import − export), monthly from cumulative differences, this year against prior years on the same period; beside it the Codal sum of listed producers and its share of the national total.

### Pages (Persian)

Every page carries a data-freshness strip (last date per source).

1. **نمای زنجیره** — the chain drawn as a flow; each product shows latest price (rial, USD), ratio to Codal billet, change; each link shows both margins.
2. **قیمت‌ها** — time series per product, source selector, rial/USD switch.
3. **دلار** — free vs NIMA and the gap.
4. **نسبت‌ها** — ratios vs Codal billet with official bands; cross-ratio matrix; any-pair chart.
5. **حاشیه سود** — margins per link, energy-method switch, calibration factors.
6. **تولید و مصرف** — per product, year over year.
7. **کدال** — Khuzestan billet rate table and chart; other companies' rates, volumes, energy; report browser.
8. **مدیریت داده** — mapping review queue, national statistics entry/upload and approval, tariffs, norms, coefficients, official ratios, collector status, users.

### Build order

1. **Skeleton:** config, database migrations, Jalali and text utilities, raw store, seed files, CLI.
2. **First useful overview:** FX + IME (last 24 months) + mapping for ~15 benchmark products + seeded links and norms → chain overview and prices pages with IME prices, ratios to IME billet, spreads and norm-energy margins.
3. **Codal:** Khuzestan Steel current-format reports → Codal billet rate, ratio pages with official bands, Codal page, dollar page. Login added here.
4. **Depth:** cross-ratio matrix, settings admin, remaining Codal tickers, actual-energy method.
5. **Production vs consumption:** entry/upload with approval, Codal aggregate.
6. **The rest:** bazaar and global prices, full history backfill, scheduler scripts, offline packaging, backup script, README.

## Verification

- **Parser tests** on saved fixtures: Khuzestan Steel Aban 1405 gives domestic billet 821,402,507 and slab 937,054,173 rial/t; an amended report supersedes its original; a month with no export sales parses cleanly; an unknown format is routed to review.
- **IME check:** for sampled trades `Quantity × Price = TotalPrice`; the monthly weighted slab price is within a few percent of Codal's slab rate.
- **Sanity bands:** concentrate/billet near 16–17%, pellet near 22–24%, DRI near 53–55%; outliers are flagged, not hidden.
- **Backfill:** run one recent month per source, then full history; report row counts, unmapped names and unparsed Codal reports.
- **In the browser:** start with `scripts/run_web.ps1`, open each page, confirm right-to-left layout, Jalali axes, the rial/USD and energy-method switches; compare three figures per page against the source sites by hand.

## Risks

| Risk | Handling |
|---|---|
| Unofficial endpoints change or block | Raw store, fixture tests, zero-row alarms, FX fallback archive |
| Wrong product mapping (grades, sizes) | One benchmark spec per product, rule priorities, review queue |
| Mixed price bases (VAT, delivery point) | Basis field and normalisation |
| Codal format drift | Signature-gated parsers, year-to-date reconciliation |
| National statistics only as PDF/image | Manual entry with approval; no OCR at first |
| Server cannot reach package sites | Offline wheels, committed frontend build, bundled fonts |

## For you after the first version

- Review default conversion coefficients and energy norms.
- Provide any bazaar or global-benchmark history you hold, if those series should go back further.
- Choose the server when ready to move it.
