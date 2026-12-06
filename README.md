# Iron Ore Chain Monitor (پایش زنجیره سنگ آهن تا فولاد)

A team dashboard for Iran's iron-ore-to-steel chain (ore → concentrate → pellet → DRI/scrap →
billet/slab → rebar, beams, HRC, CRC, coated sheet, pipe). It collects IME trades, Codal
monthly reports, the free-market and NIMA dollar, and shows prices, ratios to the Codal billet
rate, margins (spread, and spread minus energy), and national production vs consumption.
Persian right-to-left UI, Jalali dates.

Parts:

| Part | What it is |
|---|---|
| `backend/` | Python 3.12: FastAPI web server + API, collectors, parsers, CLI (`python -m orechain …`) |
| `frontend/` | React app; the built files in `frontend/dist` are served by the backend |
| `seeds/` | Reference data loaded by `db seed`: products, chain links, energy norms, tariffs, official ratios, companies, mapping rules |
| `data/` | Everything the system writes: `app.db` (SQLite), `raw/` (every downloaded response, gzip), `secret.key`, `logs/`, scheduler state |
| `scripts/` | PowerShell scripts for setup, web server, scheduler, frontend build, backup |
| `wheels/` | Offline Python package cache for installing without internet |

Two processes run side by side: the **web server** and the **scheduler** (collection). Neither
starts the other.

## Prerequisites

- Windows 10/11 or Windows Server, PowerShell 5.1 (built in).
- Python **3.12** x64 (python.org installer). The `wheels/` folder is built for Windows x64 /
  Python 3.12 only.
- Node.js LTS only if you rebuild the frontend. Not needed when `frontend/dist` is present.
- Outbound HTTPS to `api.tgju.org`, `www.ime.co.ir`, `search.codal.ir`, `codal.ir` for
  collection. The web UI itself needs no internet (fonts are bundled).

If PowerShell refuses to run scripts, run them as
`powershell -ExecutionPolicy Bypass -File scripts\<name>.ps1`.

## First-time setup

```powershell
cd "C:\path\to\iron ore chain"
.\scripts\setup.ps1
```

`setup.ps1` creates `backend\.venv`, installs packages from `wheels\` without internet (or from
PyPI if `wheels\` is empty; `-Online` forces PyPI), copies `.env.example` to `.env` if missing,
runs `db init` (migrations) and `db seed` (inserts missing reference rows; never overwrites
edits — `db seed --force` does). It is safe to run again.

Review `.env`: bind address and port, optional data folder, schedule times. All keys are
documented in `.env.example`.

### Create the first user

Passwords are asked interactively and stored hashed. Roles: `viewer` (read only) and
`editor` (can use the «مدیریت داده» pages).

```powershell
cd backend
.\.venv\Scripts\python -m orechain user add ali --role editor
.\.venv\Scripts\python -m orechain user list
```

Further users can be added by an editor on «مدیریت داده» → «کاربران».

## Starting

```powershell
.\scripts\run_web.ps1                 # http://127.0.0.1:8000 (ORECHAIN_HOST / ORECHAIN_PORT in .env)
.\scripts\run_scheduler.ps1           # collection loop; log in data\logs\scheduler.log
```

Options: `run_web.ps1 -BindHost 0.0.0.0 -Port 8080`, `-LogToFile` (writes
`data\logs\web.log` / `web.err.log`, for running without a console), `-Dev` (no login, see
below). `run_scheduler.ps1 -Status` shows last run and next slot of each job; `-Job fx` runs
one job now and exits; `-Once` runs every job once and exits.

`-Dev` sets `ORECHAIN_DEV_NO_AUTH=1`: every request acts as an editor called `dev` without
logging in. It is for development on this PC only; the script forces 127.0.0.1 and the server
refuses to start with this flag on any other address, because anyone who can reach the port
would be an editor.

## First full backfill

Run from `backend\` with `.\.venv\Scripts\python -m orechain …`. All commands can be
interrupted and re-run; finished work is kept. Durations measured on this PC, Dec 2026.

| Source | Command | Rough duration |
|---|---|---|
| Dollar (TGJU free + NIMA), full history | `collect fx --full` | under 1 minute |
| IME trades, full history (from 1387) for steel, iron ore, sponge iron | `collect ime --from 1387/01/01 --to 1405/09/15` | ~15–20 minutes (~100k trades) |
| Codal: search + report pages for tracked tickers | `collect codal` (repeat) | search a few minutes; report pages are limited to 30 per run, ≥12 s apart (~7 min per run). Repeat until it prints `fetched 0 report pages` — the full history takes many runs (hours in total) |
| Codal: parse, resolve monthly rows | `parse codal` | minutes |
| Re-apply mapping rules | `map` | seconds |

Codal politeness is built in: if Codal refuses the client (captcha, rate limit), the run stops
and every later run waits out a 24-hour cool-down (`data\codal_state.json`). There is no
override, by design. The scheduler's Codal job also works through the backlog (30 reports per
run), so the history fills in on its own over a few weeks if you do not repeat it by hand.

`collect ime --force` re-fetches windows already collected (normally they are skipped).

## Daily operation

The scheduler runs these jobs (Tehran time; change in `.env`):

| Job | Default | What it does |
|---|---|---|
| `fx` | 09:30, 13:30, 17:30 daily | latest ~60 days of free-market USD and NIMA |
| `ime` | 19:00, Sat–Wed | last 7 days (re-fetched, so late corrections are picked up) for steel `1-1`, iron ore `1-49`, sponge iron `1-97` |
| `codal` | 08:30, 20:30 daily | new letters for tracked tickers (incl. amendments), fetch report pages, parse, resolve |
| `map` | 22:00 daily, and after every successful `ime`/`codal` | re-apply mapping rules |

Keys: `ORECHAIN_SCHED_FX_TIMES`, `ORECHAIN_SCHED_IME_TIMES`, `ORECHAIN_SCHED_IME_DAYS`,
`ORECHAIN_SCHED_IME_LOOKBACK_DAYS`, `ORECHAIN_SCHED_IME_CATS`, `ORECHAIN_SCHED_CODAL_TIMES`,
`ORECHAIN_SCHED_MAP_TIMES`, `ORECHAIN_SCHED_JOBS` (enabled jobs), `ORECHAIN_SCHED_TICK_SECONDS`.

How it behaves:

- A job runs when its latest slot has passed and it has not run since. After downtime each
  missed job runs **once** (not once per missed slot); a restart does not repeat jobs that
  already ran. State: `data\scheduler_state.json` (on first start it is taken from the
  `collector_run` history).
- A failing job is logged with its error and retried at its next slot; other jobs continue.
- Only one scheduler can run (`data\scheduler.lock` holds the PID; a lock left by a crashed
  process is detected and replaced). `-Job`/`-Once` take the same lock, so stop the loop
  before running a job by hand.
- Log: `data\logs\scheduler.log` (UTF-8, rotated at 5 MB, 5 files kept), including collector
  output.

What to check: the data-freshness strip on every page; «مدیریت داده» → «اجرای جمع‌آورها»
(every collector run with status, rows and error); «صف نگاشت نام‌ها» for new unmapped names.
A window with ordinary trading days and zero IME rows is recorded as `empty` — on a holiday
that is expected.

## Manual data (editor role, «مدیریت داده»)

| Data | Page | Notes |
|---|---|---|
| National production / import / export / consumption | «آمار ملی» | From the Steel Producers Association's monthly reports (PDF only). Enter **cumulative** values per fiscal year, or upload `.xlsx`/`.csv` (columns `product, year, month, measure, cumulative_value, source_note`). Rows start as draft; only approved rows appear on «تولید و مصرف». |
| Gas and electricity tariffs | «تعرفه انرژی» | Dated: a value applies from its month until the next one. |
| Energy norms and input coefficients per link | «حلقه‌های زنجیره» | Seeded defaults; review them (see limitations). |
| Official pricing ratios | «نسبت‌های رسمی» | Bands (min–max %) with from/to month; shown on «نسبت‌ها». |
| Bazaar and global prices | «قیمت‌های دستی» | Manual entry or file upload; record currency (IRR/USD) and basis (with/without VAT, location). |

## Mapping review

Source names (IME commodity names with their category, Codal product rows) are mapped to the
chain's products by rules: a category (exact, or prefix ending in `*`), a regular-expression
pattern on the normalised name, optionally a company and market, a priority (higher wins) and
a benchmark flag (one benchmark spec per product, e.g. bloom 150×150 5SP).

Names no rule matches go to «صف نگاشت نام‌ها», most frequent first. An editor adds a rule
there; it is applied to existing rows immediately. Deleting a rule re-applies the remaining
ones. Rules in `seeds\mapping_*.yaml` are loaded by `db seed` (new ones only); `map`
re-applies all rules and the scheduler does that nightly. Rules added in the UI live in the
database — copy important ones into the YAML files if you want them in a fresh install.

## Backup and restore

```powershell
.\scripts\backup.ps1                       # -> backups\<yyyyMMdd-HHmmss>\, keeps the newest 14
.\scripts\backup.ps1 -Keep 30 -Destination D:\orechain-backups -NoRaw
```

The database is copied with SQLite's online backup API (safe while the web server and
scheduler are running), checked with `PRAGMA integrity_check`, and described in
`manifest.json` (row counts, migration version). The raw-store index is the `raw_document`
table inside the database; the raw files (`data\raw`) are copied too unless `-NoRaw`. The
scheduler and Codal state files are included. `secret.key` is not: after a restore on a new
machine users simply log in again. Schedule `backup.ps1` daily in Task Scheduler and copy
`backups\` off the machine.

Restore:

1. Stop the web server and the scheduler.
2. Copy `backups\<stamp>\app.db` to `data\app.db`; delete `data\app.db-wal` and
   `data\app.db-shm` if present.
3. Copy `backups\<stamp>\raw\*` into `data\raw\` (files are content-addressed, so merging is fine).
4. Optional check: `.\.venv\Scripts\python ..\scripts\sqlite_backup.py --check ..\data\app.db`
   (from `backend\`), then `python -m orechain db init` (brings an older backup up to the
   current schema).
5. Start both again.

## Moving to a server

1. Stop both processes. Copy the whole folder, including `wheels\`, `frontend\dist\` and
   `data\` (or restore a backup into `data\` on the server). Do not copy `backend\.venv` — it
   is tied to this machine's paths.
2. Install Python 3.12 x64 on the server, then run `.\scripts\setup.ps1`. With `wheels\`
   present it installs without internet access.
3. In `.env` set `ORECHAIN_HOST` to `0.0.0.0` (all interfaces) or the server's LAN address,
   and `ORECHAIN_PORT`. Keep `ORECHAIN_DEV_NO_AUTH=0` — the server refuses to start with it
   on a non-loopback address. Open the port in Windows Firewall for the office network only.
4. HTTPS: the app speaks plain HTTP. For anything beyond a trusted LAN, put it behind a
   reverse proxy (IIS with URL Rewrite/ARR, nginx or Caddy) that terminates TLS, and bind the
   app to `127.0.0.1` so only the proxy reaches it. Note: the session cookie is currently set
   without the `Secure` flag (`https_only=False` in `backend\orechain\api\app.py`); switch it
   on when the site is served only over HTTPS.
5. Run both scripts at startup. With Task Scheduler (elevated PowerShell; adjust the path and
   prefer a dedicated low-privilege account with write access to `data\` over SYSTEM):

   ```powershell
   $root = 'D:\orechain'
   $set = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -StartWhenAvailable `
          -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1)
   $who = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount
   $boot = New-ScheduledTaskTrigger -AtStartup

   $web = New-ScheduledTaskAction -Execute 'powershell.exe' `
          -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$root\scripts\run_web.ps1`" -LogToFile"
   Register-ScheduledTask -TaskName 'orechain-web' -Action $web -Trigger $boot -Settings $set -Principal $who

   $sch = New-ScheduledTaskAction -Execute 'powershell.exe' `
          -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$root\scripts\run_scheduler.ps1`""
   Register-ScheduledTask -TaskName 'orechain-scheduler' -Action $sch -Trigger $boot -Settings $set -Principal $who
   ```

   `ExecutionTimeLimit 0` matters: by default Task Scheduler stops tasks after 3 days.
   Use the long-running scheduler loop as above; `run_scheduler.ps1 -Once` runs **every**
   job each time it is started, so use it in a timed task only if that is what you want.
   A service wrapper such as NSSM also works if your IT allows it.
6. Add a daily `backup.ps1` task the same way (trigger `-Daily -At 02:00`, no restart settings).

### Why `wheels\` and `frontend\dist\` are kept, `data\` and `backups\` are ignored

`.gitignore` excludes `data\` (database, raw files, `secret.key`, logs), `backups\` (copies of
`data\`) and `.env` (may hold the session secret or a database password): they are machine
data, not source, and the secret must not end up in a repository. `wheels\` (~32 MB) and
`frontend\dist\` are deliberately **not** ignored, because the target server may have no
access to PyPI or npm; the folder must carry its own packages. Regenerate the wheels after
changing dependencies (from `backend\`):

```powershell
.\.venv\Scripts\python -m pip freeze --exclude pip > requirements.lock.txt
.\.venv\Scripts\python -m pip download -r requirements.lock.txt -d ..\wheels --only-binary=:all: --platform win_amd64 --python-version 3.12 --implementation cp
```

## Switching to PostgreSQL later

The schema is written to be PostgreSQL-compatible and the database is chosen by
`ORECHAIN_DATABASE_URL` (e.g. `postgresql+psycopg://user:pass@host/orechain`). Steps: install
the driver (`pip install "psycopg[binary]"` — **not** in `wheels\`, download it first for an
offline server), create an empty database, set the URL, run `db init` and `db seed`.

Not done or not tested: the application, migrations and test suite have only been run on
SQLite; there is no tool to copy existing data from SQLite to PostgreSQL (re-running the
collectors refills IME/FX/Codal from the source and the raw store, but manual entries —
national statistics, tariffs, ratios, manual prices, mapping rules added in the UI, users —
would need a one-off copy script); `backup.ps1` handles SQLite only (use `pg_dump`).

## Known limitations

- **Unofficial endpoints.** TGJU, the IME data service and Codal's search/report pages are
  not documented APIs; they can change or block clients without notice. Every response is
  kept in `data\raw`, parsers are tested on saved fixtures, empty results are flagged, and
  Codal has a hard cool-down after any refusal. Expect occasional parser updates.
- **National statistics are PDF/image only** (Steel Producers Association); they are entered
  by hand with a draft → approved step. The Codal sum of listed producers is a partial view.
- **Default norms and coefficients** (energy per ton, input tons per ton, official ratio bands)
  are starting values, not facts; someone who knows the plants should review them on
  «حلقه‌های زنجیره» and «نسبت‌های رسمی». Codal energy shows purchased energy only.
- **Bazaar and global prices are manual** (entry or file upload). No automatic bazaar
  collector exists: ahanonline.com's robots.txt allows its category price pages but
  disallows its price-list, chart and query-string URLs, and no terms of use covering reuse
  were found — ask the site before automating anything.
- Codal reports older than the embedded-JSON format are not parsed; reports in unknown
  formats go to "needs review" instead of being guessed.
- IME holidays other than Nowruz are not known to the collector; a holiday shows as `empty`.
- The scheduler's stale-lock check uses the PID only; if Windows reuses that PID for another
  process after a crash, delete `data\scheduler.lock` by hand.

## Tests

```powershell
cd backend
.\.venv\Scripts\python -m pytest -q
```

No test touches the network; collectors are tested on saved responses in `backend\tests\fixtures`.
