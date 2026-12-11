# Handoff — Iron Ore Chain Monitor

First written 2026-12-06 on the owner's PC; updated 2026-12-11 by the cloud session that took over. That session's work is on branch `claude/compassionate-keller-v8uy3z` (on top of `main`, not merged, no pull request opened).

## What this is

A team web app that monitors Iran's iron-ore-to-steel chain in one place: prices (IME, Codal, bazaar, global), free-market dollar, ratios against Khuzestan Steel's monthly Codal billet rate, cross-ratios, margins (spread, and spread minus energy), and production vs consumption. Persian, right-to-left, Jalali calendar. It runs on the owner's Windows PC now and is to move to a server inside Iran.

Read these first:

- `docs/plan.md` — the approved plan (sources, data model, metrics, pages, build order, risks).
- `docs/api-contract.md` — the contract between backend and frontend. Change it there first, then in code.
- `README.md` — setup and operation, Windows and Linux.
- `docs/runbook-fa.md` — day-to-day operation on the server, in Persian.

## How the owner wants work done

- **Coding is done by Opus subagents; the main session manages** — briefs, disjoint file ownership, review, verification. The owner said this explicitly after approving the plan.
- Network collection uses plain, honest requests (User-Agent `orechain-monitor/0.1`). **Never imitate a browser or work around a block, rate limit or captcha.** If a source refuses, stop and tell the owner.
- No commits or pushes unless the owner asks. (A cloud session commits and pushes to its own assigned branch only, because its machine is temporary.)
- **`data/app.db` and `data/raw` are tracked in git** (the snapshot for the handoff), and the owner's PC has its live database at the same path. Never run tests, the app or scripts against the tracked `data/` in a checkout you commit from, and never commit a changed `data/`: set `ORECHAIN_DATA_DIR` to a copy.
- The repository uses SHA-256 object ids. `git clone` handles that by itself; anything that runs `git init` and then fetches must pass `--object-format=sha256`. `actions/checkout` cannot fetch it, so the workflows check out by hand.
- Line endings are mixed: many files were written on Windows with CRLF. Keep each file's existing endings (a tool that rewrites a whole file turns a small change into a full-file diff). `.gitattributes` forces LF only for shell scripts and systemd units.

Owner's decisions of 2026-12-09: host on a server inside Iran; show national statistics and the Codal sum of listed producers side by side; prices from IME, open market and global benchmarks, open market by form or Excel first; the Codal billet rate as the company prints it; energy margin from gas and electricity; Persian, right-to-left, Jalali.

## State on 2026-12-11

| Part | State |
|---|---|
| Backend foundation, collectors (TGJU, IME, Codal), parsers, mapping | Done, tested; unchanged by the cloud session |
| Data in the snapshot | Dollar: free from 1390/09, NIMA from 1397/08. IME: 101,846 trades (steel from 1387, iron ore from 1390, sponge iron from 1396), 101,246 mapped. Codal: Khuzestan Steel only, **backfill incomplete** — see below |
| Metrics + API + login | Done; every contract endpoint answers against the snapshot |
| Frontend | On the real API. Every page, every admin write action, viewer restrictions and deep links were exercised in a browser against a copy of the snapshot: no console errors, no failed requests, no request to any other host |
| Scheduler | Reviewed for Linux and fixed (clean stop on SIGTERM, stale lock with a reused PID, Tehran time on servers with an old time-zone database) |
| Windows scripts, `wheels/` | As pushed on 2026-12-06; not re-tested (the cloud session runs Linux) |
| Linux server kit (`scripts/linux`, `deploy/`, CI) | New; see `README.md`. Offline install from the bundle tried in a clean folder with the network cut off |
| Server | Running since 2026-12-11 on the owner's VPS at https://price.steelnetwork.website: the `py314` bundle in `/opt/orechain`, behind Caddy (which also serves another app on that machine; the site block follows `deploy/Caddyfile.orechain`, DNS only at Cloudflare). Its database started empty; the owner was given the backfill steps (stop the scheduler, `collect fx --full`, `collect ime` per category from its first year, one `collect codal`, `parse codal`, `map`, start the scheduler). Whether that ran is not confirmed here |
| MCP server for Claude (`POST /mcp`, `python -m orechain mcp`) | New, read-only; see README «Analysis with Claude (MCP)». Tried with the official MCP client (HTTP and stdio) and with `claude mcp list` (Connected) against a copy of the snapshot; not yet on the server |

Test suite: 321 passed on Linux, on Python 3.12 and 3.14 (from `backend/`: `.venv/bin/python -X utf8 -m pytest tests -q`). Frontend: `npm run typecheck`, `npm run smoke`, `npm run build` clean.

### Added by the cloud session

1. **Fallback prices for chain links.** A product the chosen source has not priced for 12 months (scrap, pipe on IME) is taken, for spreads and margins only, from the next source that has it (`ime`, `codal`, `bazaar`, `global`), and the pages say so. Ordinary gaps are never patched, and a link is never computed entirely from other sources. Entering monthly scrap prices under «قیمت‌های دستی» is what makes the steelmaking margins appear.
2. **Excel templates** for the national-statistics and manual-price uploads (data sheet + Persian guide sheet with the accepted codes).
3. `ORECHAIN_COOKIE_SECURE` for serving over HTTPS behind a reverse proxy.
4. Frontend fixes: action columns stay in view in wide tables, overlapping line-end labels are dropped in favour of the legend, long error texts wrap instead of widening the table.
5. Linux install path that needs no internet on the server (offline bundle, setup/launch/backup scripts, systemd units, nginx and Caddy samples), CI workflows, and the Persian runbook.
6. **MCP server** so Claude Code / Claude Desktop can analyse the data: 14 read-only tools (the dashboard's metrics plus `describe_database` and `query_database`, one read-only SQLite query with an allowlist of the app's data tables; `users`, `audit_log` and `api_token` are refused). Written without the MCP SDK, which would add about 12 packages (some compiled) to the offline bundle. It speaks the `initialize` handshake (protocol versions 2024-11-05 to 2025-11-25); clients that first probe `server/discover` (2026-07-28) get -32601 and fall back. HTTP access is by API token (`token add/list/revoke`, table `api_token`, migration `0002`, only the SHA-256 is stored); `/.well-known/*` answers 404 so a client with a bad token reports a 401 instead of trying an OAuth login. There is no OAuth, so it cannot be added as a claude.ai connector.

### Install package for the server

The "Release bundle" workflow builds `orechain-<version>-py3XX-linux-x86_64.tar.gz` on GitHub for Python 3.12, 3.13 and 3.14 (one bundle per version; the owner's server has Python 3.14, so it needs `py314`). Each is installed offline on its Python, started, its test suite run inside the installed copy, and kept as the artifact `orechain-linux-x86_64-py3XX` for 30 days. The backend test suite also passes on 3.14 here (177 tests, inside an offline-installed `py314` bundle). It runs on a tag `v*`, by hand (once the workflow is on `main`), and on any branch when the packaging files change. First green run: 2026-12-10, commit `f819a8f`, bundle `orechain-0.1.0-gf819a8f-linux-x86_64.tar.gz`. The cloud workspace may not push tags (refused), so no `v0.1.0` tag exists; the owner can create one on GitHub (Releases → Draft a new release). The nginx sample was tried on nginx 1.24 (Ubuntu 24.04) with a self-signed certificate: redirect, HTTP/2, login with a Secure cookie.

The cloud workspace cannot reach ime.co.ir, codal.ir or tgju.org, so no collector was run from it and `data/` is byte-identical to the 2026-12-06 snapshot. The Codal billet rate shown (amount ÷ tonnage) was compared with the rate printed in the report for every month where both were at hand: equal to within one rial.

## Codal backfill — the main open item

- Codal showed a captcha after about 115 report pages fetched at 1.5 s spacing. The collector stopped itself. It now runs at 12 s spacing (`ORECHAIN_CODAL_MIN_INTERVAL`), 30 reports per run (`ORECHAIN_CODAL_MAX_REPORTS_PER_RUN`), and a 24-hour cool-down after any captcha (`ORECHAIN_CODAL_COOLDOWN_HOURS`) with no override. State is in `data/codal_state.json`.
- The cool-down ended 2026-12-07 17:26 UTC (as recorded in the snapshot's `data/codal_state.json`; the PC's own state file is the one that counts).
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

- All code, seeds, docs, scripts (`scripts/*.ps1` for Windows, `scripts/linux/` and `deploy/` for a Linux server), the built frontend (`frontend/dist`) and the offline wheel cache for Windows (`wheels/`). Linux wheels are not committed: `scripts/linux/build_wheels.sh` and `make_bundle.sh`, or the release workflow, produce the offline bundle.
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

On Linux: `scripts/linux/setup.sh`, then `scripts/linux/run_web.sh` and `scripts/linux/run_scheduler.sh` (or the systemd units in `deploy/`); see `README.md`.

`ORECHAIN_DEV_NO_AUTH=1` skips login and is honoured only on a loopback host. Frontend dev: `npm ci` then `npm run dev` in `frontend/` (proxies `/api` to 127.0.0.1:8000); `npm run build` refreshes `frontend/dist`, which the backend serves.

## Verified numbers (Aban 1405) to check against after any change

Re-checked on the snapshot on 2026-12-10 after the changes above.

- Khuzestan Steel domestic billet: 126,117 t sold at 821,402,507 rial/t; domestic slab 937,054,173; export billet 753,318,460; export slab no sales (NULL rate).
- IME benchmark monthly prices as a share of that billet rate: concentrate 17.4%, pellet 25.7%, sponge iron 67.1%, IME billet 108%, slab 124%, rebar 131%, HRC 156%.

## Known issues and next steps

1. Finish the Codal backfill (above) from the PC or the server; confirm the eight other companies in `seeds/companies.yaml`; mark single-step producers so the "actual energy" method has real per-step data (none are marked yet).
2. Sponge iron is 62% of IME billet against an official figure near 53% — confirm it is the market, not the mapping.
3. Three chain links have no spread until prices are entered by hand: DRI→billet and DRI→slab need scrap (no IME price after 1393), HRC→pipe needs pipe. Enter them under «قیمت‌های دستی» (source «بازار آزاد»); the fallback rule then uses them. There is no automatic scrap source.
4. Norm-method energy is empty before 1405/01 (gas) and 1404/01 (electricity) until tariffs are entered in the admin page. Seeded norms, conversion coefficients, tariffs and official ratios are defaults to be reviewed by the owner; ore→concentrate gives a negative margin with the seeded 1.8 t/t.
5. National production/consumption, bazaar and global prices are empty — entered or uploaded through the admin pages (templates available). Whether the bazaar site permits automated collection (robots.txt and terms) was never checked: the worker was stopped, and the cloud workspace cannot reach the site. No scraper exists.
6. Khuzestan calibration factor (actual ÷ norm energy) is 1.2–1.34 in most months and 2.03 in 1405/03 (flagged).
7. Codal reconciliation notes worth a look: 1404/09 export slab and billet amounts look swapped in the source; 1401/03 billet mismatch without amendments. Khuzestan's billet production as parsed is 0 in 1405/01 and 5,825 t in 1405/02, rising to 176,818 t in 1405/08 — check against the reports that this is real.
8. Model improvements suggested by workers, not made: nullable `ime_trade.report_pk` plus a separate natural key (IME's key is 0 for matching-market fills; a hash key is used for 13,754 rows); unit column on `company_month`; note column on `company_energy_month`; `codal_letter.year_end`.
9. Unmapped IME names: mixed baskets («سبد میلگرد و تیرآهن», «سبد مخلوط») and rails.
10. Margins and price tables include the current, unfinished month (a partial month's trades); the overview uses the last complete month.
11. There is no endpoint to delete a user (only deactivate).
12. Not verified yet: the scheduler and backup units on the owner's server (the web unit runs there), the Windows scripts after these changes, PostgreSQL.
13. To put the MCP server on the owner's server: update it to a bundle built from this branch (README «Updating to a new bundle»; `setup.sh` runs migration `0002`), then `token add <user> --name <label>` and `claude mcp add` on the Mac.
