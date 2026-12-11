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
| `scripts/` | PowerShell scripts for setup, web server, scheduler, frontend build, backup; `scripts/linux/` has the Linux counterparts plus wheel and bundle builders |
| `deploy/` | Linux server files: systemd units, `install-systemd.sh`, sample nginx reverse proxy |
| `wheels/` | Offline Python package cache for installing without internet (Windows x64 only; Linux wheels are built into the bundle, see "Linux server") |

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

This section is for a Windows server. For Linux see [Linux server](#linux-server) below.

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
   app to `127.0.0.1` so only the proxy reaches it. Set `ORECHAIN_COOKIE_SECURE=1` in `.env` when the site is
   served only over HTTPS, so the session cookie is never sent over plain HTTP.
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

### What is in git: `wheels\`, `frontend\dist\` and the `data\` snapshot

`.gitignore` excludes `.env` (may hold the session secret or a database password),
`backups\`, `data\secret.key`, `data\logs\`, lock/PID files and SQLite side files
(`*.db-wal`, `*.db-shm`), plus `wheels-linux\` and `bundle\` (Linux build output). It does
**not** exclude `data\` as a whole: the snapshot `data\app.db`, `data\raw\` and the state files
are tracked so the handoff carries the collected history. That is a one-off. A running
server's live `data\` must not be committed (back it up with `backup.ps1`/`backup.sh`
instead), and nobody should commit from a working copy whose `data\` is in use. `wheels\`
(~32 MB) and `frontend\dist\` are deliberately kept, because the target server may have no
access to PyPI or npm; the folder must carry its own packages. Regenerate the Windows wheels after
changing dependencies (from `backend\`):

```powershell
.\.venv\Scripts\python -m pip freeze --exclude pip > requirements.lock.txt
.\.venv\Scripts\python -m pip download -r requirements.lock.txt -d ..\wheels --only-binary=:all: --platform win_amd64 --python-version 3.12 --implementation cp
```

## Linux server

The production server (inside Iran) is expected to be Linux, possibly without reliable access
to PyPI, npm or Docker Hub. The Linux path therefore ships everything in one tarball built on a
machine that does have internet; the server only needs Python 3.12, 3.13 or 3.14 (whichever its
Linux ships). The Windows path above is unchanged.

### Prerequisites on the server

- Linux x86_64 with **glibc 2.28 or newer** and **CPython 3.12, 3.13 or 3.14** with the `venv`
  module. Each bundle is built for one of these (`py312`, `py313`, `py314` in its file name):
  take the one matching `python3 --version` on the server. The wheels need glibc ≥ 2.27
  (numpy, pandas). For example:
  - Ubuntu 24.04 (3.12), Debian 13 (3.13), Ubuntu 25.10/26.04 (3.14):
    `sudo apt install python3 python3-venv`.
  - RHEL / Rocky / AlmaLinux 8.10+ or 9.4+: `sudo dnf install python3.12`.
  - Debian 12 and Ubuntu 22.04 ship an older Python; bring a 3.12–3.14 build and pass
    `--python /path/to/python3.X` to `setup.sh`.
- systemd (for the services), nginx (for HTTPS), GNU tar; `rsync` is optional (backups then
  hard-link unchanged raw files instead of copying them).
- Outbound HTTPS from the server to `api.tgju.org`, `www.ime.co.ir`, `search.codal.ir`,
  `www.codal.ir` for collection. Nothing else is downloaded at install or run time.

### Building the bundle (on a machine with internet)

Linux or WSL with bash, GNU tar, Python ≥ 3.9 with pip (any version works for downloading) and,
if the frontend changed, Node.js. From the project root:

```bash
(cd frontend && npm ci && npm run build)   # only if frontend/dist is out of date
scripts/linux/build_wheels.sh --python-version 3.14   # -> wheels-linux/ (≈39 MB, manylinux, cp314)
scripts/linux/make_bundle.sh               # -> bundle/orechain-<version>-py314-linux-x86_64.tar.gz + .sha256
```

The tarball (≈39 MB) holds the backend, `seeds/`, `frontend/dist`, `scripts/`, `deploy/`,
`docs/`, `.env.example` and `wheels-linux/`; never `.git`, `.env`, `data/`, virtualenvs,
`node_modules` or the Windows `wheels/`. `make_bundle.sh --with-data --data-dir <folder>` also
packs `app.db`, `raw/` and the state files as `data/` — point it at a backup folder
(`backups/<stamp>`, made by `backup.sh` or `backup.ps1`), which is always consistent; it refuses
a live database whose `app.db-wal` is not empty. The GitHub workflow "Release bundle" builds the
same tarball for Python 3.12, 3.13 and 3.14 on a tag `v*`, by hand, and whenever something it
packs changes (`backend/`, `seeds/`, `frontend/dist/`, `scripts/linux/`, `deploy/`, the workflow). Each is
installed offline on its Python, started, and the test suite runs inside it; the bundles are kept
as artifacts `orechain-linux-x86_64-py312` / `-py313` / `-py314` for 30 days.

`wheels-linux/` and `bundle/` are not committed. After changing `backend/requirements.txt`,
regenerate the Linux lock in a clean Python 3.12 venv (the oldest supported version; CI then
checks the same pins on 3.13 and 3.14):
`pip install -r backend/requirements.txt && pip freeze --exclude pip` into
`backend/requirements.lock.linux.txt` (keep its header), then rebuild the wheels.

### Installing

Copy the tarball and its `.sha256` to the server (scp, USB), then:

```bash
sha256sum -c orechain-<version>-py314-linux-x86_64.tar.gz.sha256
sudo useradd --system --user-group --home-dir /opt/orechain --shell /usr/sbin/nologin orechain
sudo mkdir -p /opt/orechain
sudo tar -xzf orechain-<version>-py314-linux-x86_64.tar.gz -C /opt/orechain --strip-components=1
sudo chown -R orechain:orechain /opt/orechain
cd /opt/orechain
sudo -u orechain scripts/linux/setup.sh          # offline: pip --no-index from wheels-linux/
```

`setup.sh` creates `backend/.venv` with the Python the bundle was built for (`python3.X`, or
`python3` if that is the same version; it stops with a clear message if the server has another
version), installs `requirements.lock.linux.txt`
from `wheels-linux/` (or from PyPI if that folder is missing; `--online` forces PyPI), copies
`.env.example` to `.env` (mode 600) if missing, and runs `db init` and `db seed`. It is safe to
run again. Then review `/opt/orechain/.env`: keep `ORECHAIN_HOST=127.0.0.1` and
`ORECHAIN_PORT=8000` behind the reverse proxy, `ORECHAIN_DEV_NO_AUTH=0`, and set
`ORECHAIN_COOKIE_SECURE=1` once the site is reached only over HTTPS.

Create the first user (the password is asked twice):

```bash
cd /opt/orechain/backend
sudo -u orechain .venv/bin/python -m orechain user add ali --role editor
```

For a quick manual test without services: `scripts/linux/run_web.sh` (options `--host`,
`--port`, `--dev`, `--log-to-file`) and `scripts/linux/run_scheduler.sh` (`--status`,
`--job fx|ime|codal|map`, `--once`) mirror the PowerShell scripts.

### systemd services

```bash
sudo /opt/orechain/deploy/install-systemd.sh     # --dry-run prints the units; --help for options
```

It installs `orechain-web.service`, `orechain-scheduler.service`, `orechain-backup.service` and
`orechain-backup.timer` (daily at 02:30, keeps 14 backups in `/opt/orechain/backups`) into
`/etc/systemd/system`, with the real install path, user and data folder substituted
(`--prefix`, `--user`, `--data-dir`, `--backup-dir`), and enables and starts them
(`--no-enable` to only install). The services run as `orechain`, read `.env` as
`EnvironmentFile`, restart on failure, and can write only the data and backup folders
(`ProtectSystem=strict`, `NoNewPrivileges`, `PrivateTmp`, …).

```bash
systemctl status orechain-web orechain-scheduler orechain-backup.timer
journalctl -u orechain-web -f                 # web log; scheduler: data/logs/scheduler.log
sudo systemctl restart orechain-web           # after editing .env
sudo -u orechain /opt/orechain/scripts/linux/run_scheduler.sh --status
```

To run a collector job by hand, stop the scheduler first (`sudo systemctl stop
orechain-scheduler`), run `sudo -u orechain scripts/linux/run_scheduler.sh --job fx`, then
start it again — both take the same lock.

### Reverse proxy and HTTPS

If the server already runs **Caddy** on ports 80/443 (as with other apps), use
`deploy/Caddyfile.orechain` instead of nginx: one site block, and Caddy gets the certificate
itself once the DNS name points at the server.

The app speaks plain HTTP on 127.0.0.1:8000. `deploy/nginx-orechain.conf` is a sample nginx site
that redirects port 80 to 443, terminates TLS (company or self-signed certificate; the file
shows the `openssl` command) and proxies to the app with `X-Forwarded-*` headers. Install it,
set `server_name` and the certificate paths, `sudo nginx -t && sudo systemctl reload nginx`,
then set `ORECHAIN_COOKIE_SECURE=1` in `.env` and restart `orechain-web`. Open only 443 (and 80
for the redirect) in the firewall, for the office network.

### Backup and restore on Linux

```bash
sudo systemctl start orechain-backup.service                       # on demand (the timer runs it daily)
sudo -u orechain scripts/linux/backup.sh --keep 30 --destination /srv/orechain-backups --no-raw
```

`backup.sh` behaves like `backup.ps1`: SQLite online backup (safe while both services run),
`PRAGMA integrity_check`, `manifest.json`, the raw store (unless `--no-raw`) and the state
files, into `<destination>/<yyyymmdd-HHMMSS>/`, keeping the newest `--keep` (default 14). A
failed run is left as `<stamp>-FAILED`. Copy the backup folder off the server regularly. If
you use another destination with the systemd timer, add it with
`install-systemd.sh --backup-dir`.

Restore:

```bash
sudo systemctl stop orechain-web orechain-scheduler
cd /opt/orechain
sudo -u orechain cp backups/<stamp>/app.db data/app.db
sudo rm -f data/app.db-wal data/app.db-shm
sudo -u orechain cp -a backups/<stamp>/raw/. data/raw/          # content-addressed: merging is fine
sudo -u orechain sh -c 'cp backups/<stamp>/*_state.json data/' || true   # state files, if the backup has them
sudo -u orechain backend/.venv/bin/python scripts/sqlite_backup.py --check data/app.db
(cd backend && sudo -u orechain .venv/bin/python -m orechain db init)   # older backup -> current schema
sudo systemctl start orechain-web orechain-scheduler
```

### Moving the existing data from the Windows PC

The SQLite file and the raw store are portable between Windows and Linux.

1. On the PC, either stop the web server and the scheduler, or (better) leave them running
   and make a backup: `.\scripts\backup.ps1` → `backups\<stamp>\` (consistent `app.db`, `raw\`,
   state files).
2. Copy that folder to the server, e.g. to `/tmp/orechain-import/`.
3. On the server, with both services stopped, put it in place and fix ownership:

   ```bash
   sudo systemctl stop orechain-web orechain-scheduler
   sudo cp /tmp/orechain-import/app.db /opt/orechain/data/app.db
   sudo rm -f /opt/orechain/data/app.db-wal /opt/orechain/data/app.db-shm
   sudo cp -a /tmp/orechain-import/raw/. /opt/orechain/data/raw/
   sudo cp /tmp/orechain-import/*_state.json /opt/orechain/data/
   sudo chown -R orechain:orechain /opt/orechain/data
   cd /opt/orechain/backend && sudo -u orechain .venv/bin/python -m orechain db init
   sudo systemctl start orechain-web orechain-scheduler
   ```

   `codal_state.json` carries the Codal cool-down, so keep it. `secret.key` is not copied:
   users log in again. Users and all manual entries are in `app.db`. Do not run the scheduler
   on the PC and the server at the same time.

Alternatively build the bundle with `--with-data --data-dir backups\<stamp>` (from WSL or
Linux) so the data arrives inside the tarball.

### Updating to a new bundle

`data/`, `.env` and `backups/` are never in a bundle, so extracting a new one over the
installation keeps them:

```bash
sudo systemctl stop orechain-web orechain-scheduler
sudo systemctl start orechain-backup.service                 # backup first
sudo tar -xzf orechain-<new>-linux-x86_64.tar.gz -C /opt/orechain --strip-components=1
sudo chown -R orechain:orechain /opt/orechain
cd /opt/orechain && sudo -u orechain scripts/linux/setup.sh  # new packages, migrations, new seed rows
sudo deploy/install-systemd.sh                               # only if deploy/systemd changed; also starts the services
sudo systemctl start orechain-web orechain-scheduler
```

Files removed from the code between versions stay behind when extracting over the old tree;
that is harmless. For a clean tree, extract into a new folder, move `data/`, `.env` and
`backups/` across, and switch.

## Analysis with Claude (MCP)

The web server also answers `POST /mcp`. This is a read-only [MCP](https://modelcontextprotocol.io)
server, so Claude Code or Claude Desktop can query the platform's data and analyse it. Claude
gets 14 tools:

- **Dashboard tools:** `get_catalog`, `get_overview`, `get_price_series`, `get_fx`,
  `get_margins`, `get_ratios_to_billet`, `get_ratio_matrix`, `get_ratio_pair`, `get_balance`,
  `get_codal_billet`, `get_codal_company` and `list_codal_letters`. They return the same
  numbers as the pages and take the same options.
- **`describe_database` and `query_database`:** one read-only SQLite `SELECT` per call. It can
  read only the app's data tables, never `users`, `audit_log` or `api_token`. Each query stops
  after 15 seconds and returns at most 2000 rows.

Nothing can be changed through it. What Claude reads goes into the conversation, and so to
Anthropic. Caddy and nginx pass `/mcp` through like any other path, so neither needs a change.

**1. Make a token** on the server, for an existing active user. It is printed once; treat it
like a password:

```bash
cd /opt/orechain/backend && sudo -u orechain .venv/bin/python -m orechain token add kiarash --name claude-mac
```

`token list` shows each token's user, creation date, last use and revoked status (never the
token itself). `token revoke <id>` ends a token at once. A token stops working when its user is
deactivated.

**2a. Claude Code** (on the Mac; `--scope user` makes it available in every folder):

```bash
claude mcp add --scope user --transport http orechain https://price.steelnetwork.website/mcp --header "Authorization: Bearer orc_..."
```

`claude mcp list` should then show `orechain: … ✓ Connected`. A wrong or revoked token shows
`HTTP 401`.

**2b. Claude Desktop.** Do not use Settings → Connectors → "Add custom connector": that path
connects from Anthropic's servers rather than from your computer, and this server has no
OAuth login for it. Instead add a local entry to `claude_desktop_config.json` (Settings →
Developer → Edit Config) and restart Claude Desktop. Choose one of these:

- **Through the `mcp-remote` bridge.** Needs Node.js on the Mac:

  ```json
  {"mcpServers": {"orechain": {
    "command": "npx",
    "args": ["-y", "mcp-remote", "https://price.steelnetwork.website/mcp",
             "--header", "Authorization:${AUTH_HEADER}"],
    "env": {"AUTH_HEADER": "Bearer orc_..."}}}}
  ```

- **Over SSH**, with no token. The server runs `python -m orechain mcp`, which speaks MCP on
  stdin/stdout as the first active editor (`--user NAME` to choose). Needs SSH login by key,
  without a password prompt:

  ```json
  {"mcpServers": {"orechain": {
    "command": "ssh",
    "args": ["-p", "<ssh port>", "root@<server>", "sudo", "-u", "orechain",
             "/opt/orechain/backend/.venv/bin/python", "-m", "orechain", "mcp"]}}}
  ```

Then ask Claude questions. For example: "Compare the IME rebar/billet ratio with the Codal
billet rate over the last 24 months", or "Which months had a negative pellet margin, and why?"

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
