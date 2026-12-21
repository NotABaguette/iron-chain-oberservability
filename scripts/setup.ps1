<#
.SYNOPSIS
  First-time setup: Python venv, dependencies, .env, database migrations and seed data.

.DESCRIPTION
  - Creates backend\.venv with Python 3.12 if it is missing.
  - Installs backend\requirements.lock.txt from the offline wheels\ folder when it holds
    wheels (no internet needed), otherwise from PyPI. -Online forces PyPI.
  - Copies .env.example to .env if there is no .env yet.
  - Runs "db init" (migrations) and "db seed" (inserts missing reference rows only), then
    "orechain.mapping.sync --source ime": the IME mapping rules, product spec labels and
    headline settlement groups follow the seeds (stale seed rules removed, rules added in
    the app kept), and trades are mapped again; then "orechain.collectors.ime_settlement"
    fills the IME settlement of stored trades from the raw store (no network).
    Changes nothing on a fresh install or when nothing changed.
  Safe to run again.

.PARAMETER Python
  Python 3.12 executable to create the venv with (default: "py -3.12", else "python").
#>
param(
    [switch]$Online,
    [string]$Python = ""
)
$ErrorActionPreference = 'Stop'

$Root = Split-Path -Parent $PSScriptRoot
$Backend = Join-Path $Root 'backend'
$Venv = Join-Path $Backend '.venv'
$Py = Join-Path $Venv 'Scripts\python.exe'
$Wheels = Join-Path $Root 'wheels'
$LockFile = Join-Path $Backend 'requirements.lock.txt'
if (-not (Test-Path -LiteralPath $LockFile)) { $LockFile = Join-Path $Backend 'requirements.txt' }

function Invoke-Checked {
    param([string]$Exe, [string[]]$Arguments, [string]$What)
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$What failed (exit $LASTEXITCODE)" }
}

# 1. venv
if (-not (Test-Path -LiteralPath $Py)) {
    Write-Host "creating virtual environment in $Venv"
    if ($Python) {
        Invoke-Checked $Python @('-m', 'venv', $Venv) 'venv creation'
    } elseif (Get-Command py -ErrorAction SilentlyContinue) {
        Invoke-Checked 'py' @('-3.12', '-m', 'venv', $Venv) 'venv creation (py -3.12)'
    } elseif (Get-Command python -ErrorAction SilentlyContinue) {
        Invoke-Checked 'python' @('-m', 'venv', $Venv) 'venv creation (python)'
    } else {
        throw "Python 3.12 not found. Install it (python.org, 'Add to PATH') or pass -Python <path>."
    }
} else {
    Write-Host "virtual environment exists: $Venv"
}
$ver = & $Py -c "import sys; print('%d.%d' % sys.version_info[:2])"
if ($ver -ne '3.12') { Write-Warning "venv Python is $ver; the wheels\ folder is built for 3.12." }

# 2. dependencies
$haveWheels = (Test-Path -LiteralPath $Wheels) -and @(Get-ChildItem -LiteralPath $Wheels -Filter '*.whl').Count -gt 0
if ($haveWheels -and -not $Online) {
    Write-Host "installing offline from $Wheels"
    Invoke-Checked $Py @('-m', 'pip', 'install', '--no-index', '--find-links', $Wheels, '-r', $LockFile) 'offline install'
} else {
    Write-Host "installing from PyPI ($LockFile)"
    Invoke-Checked $Py @('-m', 'pip', 'install', '-r', $LockFile) 'online install'
}

# 3. .env
$envFile = Join-Path $Root '.env'
if (-not (Test-Path -LiteralPath $envFile)) {
    Copy-Item -LiteralPath (Join-Path $Root '.env.example') -Destination $envFile
    Write-Host "created .env from .env.example - review it"
}

# 4. database
Push-Location -LiteralPath $Backend
try {
    Invoke-Checked $Py @('-m', 'orechain', 'db', 'init') 'db init'
    Invoke-Checked $Py @('-m', 'orechain', 'db', 'seed') 'db seed'
    Invoke-Checked $Py @('-m', 'orechain.mapping.sync', '--source', 'ime') 'mapping sync'
    Invoke-Checked $Py @('-m', 'orechain.collectors.ime_settlement') 'IME settlement backfill'
} finally {
    Pop-Location
}

Write-Host ""
Write-Host "Setup done. Next steps:"
Write-Host "  1. Create a user:   cd `"$Backend`" ; .\.venv\Scripts\python -m orechain user add <name> --role editor"
Write-Host "  2. Frontend:        frontend\dist must exist (copied, or scripts\build_frontend.ps1)"
Write-Host "  3. Web server:      scripts\run_web.ps1"
Write-Host "  4. Scheduler:       scripts\run_scheduler.ps1"
Write-Host "  5. First backfill:  see README.md"
exit 0
