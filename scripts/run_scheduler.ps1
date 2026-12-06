<#
.SYNOPSIS
  Start the collection scheduler (long-running; one instance at a time, guarded by
  data\scheduler.lock). Log: data\logs\scheduler.log. Schedule: ORECHAIN_SCHED_* in .env.

.PARAMETER Once
  Run every enabled job once and exit (for Windows Task Scheduler instead of the loop).
.PARAMETER Job
  Run a single job once and exit: fx, ime, codal or map.
.PARAMETER Status
  Print last run and next slot for each job; runs nothing.

.EXAMPLE
  .\scripts\run_scheduler.ps1
  .\scripts\run_scheduler.ps1 -Job fx
  .\scripts\run_scheduler.ps1 -Status
#>
param(
    [switch]$Once,
    [ValidateSet('', 'fx', 'ime', 'codal', 'map')]
    [string]$Job = "",
    [switch]$Status
)
$ErrorActionPreference = 'Stop'

$Root = Split-Path -Parent $PSScriptRoot
$Backend = Join-Path $Root 'backend'
$Py = Join-Path $Backend '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $Py)) { throw "Python venv not found at $Py - run scripts\setup.ps1 first." }

$cmd = @('-m', 'orechain', 'scheduler')
if ($Once) { $cmd += '--once' }
if ($Job) { $cmd += @('--job', $Job) }
if ($Status) { $cmd += '--status' }

Push-Location -LiteralPath $Backend
try {
    & $Py @cmd
    $rc = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $rc
