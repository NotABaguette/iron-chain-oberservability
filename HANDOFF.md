# Handoff — Iron Ore Chain Monitor

Written 2026-12-06 for the next Claude Code session taking over this codebase.

## What this is

A team web app that monitors Iran's iron-ore-to-steel chain in one place: prices (IME, Codal, bazaar, global), free-market dollar, ratios against Khuzestan Steel's monthly Codal billet rate, cross-ratios, margins (spread, and spread minus energy), and production vs consumption. Persian, right-to-left, Jalali calendar. It runs on the owner's Windows PC now and moves to a company server later.

Read these first:

- `docs/plan.md` — the approved plan (sources, data model, metrics, pages, build order, risks).
- `docs/api-contract.md` — the contract between backend and frontend. Change it there first, then in code.
- `README.md` — setup and operation (being written by a worker at the time of this push; may be missing or partial in the first commit).

## How the owner wants work done

- **Coding is done by Opus subagents; the main session manages** — briefs, disjoint file ownership, review, verification. The owner said this explicitly after approving the plan.
- Network collection uses plain, honest requests (User-Agent `orechain-monitor/0.1`). **Never imitate a browser or work around a block, rate limit or captcha.** If a source refuses, stop and tell the owner.
- No commits or pushes unless the owner asks.

## State at the time of this push

| Part | State |
|---|---|
| Backend foundation (`backend/orechain/core`, `models`, Alembic, `seeds/`) | Done, tested |
| Dollar collector (TGJU free + NIMA) | Done; full history loaded (free from 1390/09, NIMA from 1397/08) |
| IME collector + mapping | Done; 101,846 trades loaded (steel from 1387, iron ore from 1390, sponge iron from 1396), 101,246 mapped |
| Codal collector + parser (formats V1–V4) | Done; **backfill incomplete** — see below |
| Metrics + API + login (`backend/orechain/metrics`, `api`) | Done; every contract endpoint answers against the live database |
| Frontend (`frontend/`, React + TS + Vite + ECharts) | All pages built and verified on **mock** data; being connected to the real API by a worker at push time |
| Scheduler, `scripts/`, offline `wheels/`, README | Being finished by a worker at push time |

Test suite at last full run: 136 passed (run from `backend/`: `.venv/Scripts/python -m pytest tests -q`).

**Two workers were stopped mid-work at push time** to save the owner's usage: (1) connecting the frontend to the real API and testing it in the browser, (2) scheduler, scripts, offline packaging and README. Neither delivered a report. Treat `frontend/` (may be half-migrated from mock to the revised contract — `frontend/dist` may be stale), `backend/orechain/scheduler.py`, `backend/orechain/cli.py`, `scripts/`, `wheels/` and `README.md` as **unverified**: run the test suite and `npm run build` first, then finish both jobs. Their briefs, in short:

- *Frontend on real API:* apply the revised contract (`*_pct` are percentages incl. `margin_pct`; `from`/`to` on ratio endpoints; `export_rate_usd`/`blend_rate_usd`; mapping-rule list/delete; national-stats unapprove/delete; price delete; `IRR`/`USD`), make the real API the default (`VITE_USE_MOCK` false), show every data gap as an explained empty state, mark ratios outside the official band, test every page and admin write path in the browser (writes against a temp copy of the database), rebuild `dist`, confirm the backend serves it with deep links.
- *Operations:* `python -m orechain scheduler` as a separate process (dollar a few times a day, IME evenings with a 7-day trailing window, Codal once or twice a day, re-map after collection; catch-up after downtime; lock file; `--once`, `--job`), `--force` on `collect ime`, fix `test_rules.py` / `test_seeding.py` if still failing, PowerShell scripts, offline wheels check, README, and a report on what the bazaar site's robots.txt and terms allow.

## Codal backfill — the main open item

- Codal showed a captcha after about 115 report pages fetched at 1.5 s spacing. The collector stopped itself. It now runs at 12 s spacing (`ORECHAIN_CODAL_MIN_INTERVAL`), 30 reports per run (`ORECHAIN_CODAL_MAX_REPORTS_PER_RUN`), and a 24-hour cool-down after any captcha (`ORECHAIN_CODAL_COOLDOWN_HOURS`) with no override. State is in `data/codal_state.json`.
- **Cool-down ends 2026-12-07 17:26 UTC.** A run before then exits without sending a request.
- Khuzestan Steel (فخوز): 80 months resolved, 1397/03–1405/08. Missing: 1400/08–11, 1401/09–1402/01, 1402/03, 1403/06–1404/05 (32 letters queued; Codal returned error pages for them).
- The other eight tracked companies (فولاد, ذوب, هرمز, کاوه, فخاس, کگل, کچاد, کنور) have **not been fetched**; their names and profiles in `seeds/companies.yaml` are unconfirmed.
- Reports before 1397/03 have no embedded data and are marked `deferred`.
- At 30 reports a day: Khuzestan's gap closes in 1–2 days; full history for the other eight is roughly 43 more days (newest first, so the last 12 months of all eight take about 4 days). Whether to raise the cap is the owner's decision.

Continue from `backend/` once the cool-down has ended:

```
.venv/Scripts/python -X utf8 -m orechain collect codal --ticker فخوز
.venv/Scripts/python -X utf8 -m orechain parse codal --ticker فخوز
.venv/Scripts/python -X utf8 -m orechain collect codal
.venv/Scripts/python -X utf8 -m orechain parse codal
```

## What is in this repository

- All code, seeds, docs, scripts, the built frontend (`frontend/dist`) and the offline wheel cache (`wheels/`).
- **Data:** `data/app.db` (SQLite snapshot, checkpointed before commit), `data/raw/` (gzip raw responses indexed by `raw_document`), `data/codal_state.json`.
- **Not included:** `data/secret.key` (session secret — regenerated on first run), `.env` (copy `.env.example`), logs, `backups/`, `backend/.venv`, `frontend/node_modules`.
- The database has **no user accounts**. Create one: `python -m orechain user add <name> --role editor`.

## Run it

From `backend/` (Windows, Python 3.12; recreate the venv with `scripts/setup.ps1` or `python -m venv .venv` + `pip install -r requirements.txt`):

```
.venv/Scripts/python -m orechain db init
.venv/Scripts/python -m orechain db seed
.venv/Scripts/python -m orechain serve --host 127.0.0.1 --port 8000
```

`ORECHAIN_DEV_NO_AUTH=1` skips login and is honoured only on a loopback host. Frontend dev: `npm ci` then `npm run dev` in `frontend/` (proxies `/api` to 127.0.0.1:8000); `npm run build` refreshes `frontend/dist`, which the backend serves.

## Verified numbers (Aban 1405) to check against after any change

- Khuzestan Steel domestic billet: 126,117 t sold at 821,402,507 rial/t; domestic slab 937,054,173; export billet 753,318,460; export slab no sales (NULL rate).
- IME benchmark monthly prices as a share of that billet rate: concentrate 17.4%, pellet 25.7%, sponge iron 67.1%, IME billet 108%, slab 124%, rebar 131%, HRC 156%.

## Known issues and next steps

1. Finish the Codal backfill (above); confirm the eight other companies in `seeds/companies.yaml`; mark single-step producers so the "actual energy" method has real per-step data (none are marked yet).
2. Sponge iron is 62% of IME billet against an official figure near 53% — confirm it is the market, not the mapping.
3. Three chain links have no spread: DRI→billet and DRI→slab (no scrap price after 1393), HRC→pipe (no pipe price). They need manual prices or another source.
4. Norm-method energy is empty before 1405/01 (gas) and 1404/01 (electricity) until tariffs are entered in the admin page. Seeded norms, conversion coefficients, tariffs and official ratios are defaults to be reviewed by the owner; ore→concentrate gives a negative margin with the seeded 1.8 t/t.
5. National production/consumption, bazaar and global prices are empty — entered or uploaded through the admin pages. Whether the bazaar site permits automated collection was being checked (robots.txt and terms) by the packaging worker; no scraper exists.
6. Khuzestan calibration factor (actual ÷ norm energy) is 1.2–1.34 in most months and 2.03 in 1405/03 (flagged).
7. Codal reconciliation notes worth a look: 1404/09 export slab and billet amounts look swapped in the source; 1401/03 billet mismatch without amendments.
8. Model improvements suggested by workers, not made: nullable `ime_trade.report_pk` plus a separate natural key (IME's key is 0 for matching-market fills; a hash key is used for 13,754 rows); unit column on `company_month`; note column on `company_energy_month`; `codal_letter.year_end`.
9. Unmapped IME names: mixed baskets («سبد میلگرد و تیرآهن», «سبد مخلوط») and rails.
10. End-to-end browser check on real data by the main session has not been done yet.
