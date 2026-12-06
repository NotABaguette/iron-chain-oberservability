<#
.SYNOPSIS
  Back up the database (consistent online copy) and the raw store into backups\<timestamp>\.

.DESCRIPTION
  Uses SQLite's online backup API through scripts\sqlite_backup.py, so it is safe while the
  web server and scheduler are running (WAL mode). The copy is checked with
  PRAGMA integrity_check. The raw-store index (table raw_document) is inside the database;
  the gzip raw files are copied too unless -NoRaw is given. Small state files
  (scheduler_state.json, codal_state.json) are included. Old backups beyond -Keep are removed.

.EXAMPLE
  .\scripts\backup.ps1
  .\scripts\backup.ps1 -Keep 30 -Destination D:\orechain-backups
#>
param(
    [int]$Keep = 14,
    [string]$Destination = "",
    [switch]$NoRaw
)
$ErrorActionPreference = 'Stop'

$Root = Split-Path -Parent $PSScriptRoot
$Backend = Join-Path $Root 'backend'
$Py = Join-Path $Backend '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $Py)) { throw "Python venv not found at $Py - run scripts\setup.ps1 first." }
if (-not $Destination) { $Destination = Join-Path $Root 'backups' }

$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$target = Join-Path $Destination $stamp
New-Item -ItemType Directory -Force -Path $target | Out-Null

$helper = Join-Path $PSScriptRoot 'sqlite_backup.py'
Push-Location -LiteralPath $Backend
try {
    $out = & $Py $helper $target
    $rc = $LASTEXITCODE
} finally {
    Pop-Location
}
$out | ForEach-Object { Write-Host $_ }
if ($rc -ne 0) {
    Write-Error "database backup failed (exit $rc); partial backup left in $target"
    exit $rc
}

# Raw store: content-addressed gzip files, never modified after writing.
$rawLine = $out | Where-Object { $_ -like 'RAW_DIR=*' } | Select-Object -First 1
$rawDir = if ($rawLine) { $rawLine.Substring(8) } else { Join-Path $Root 'data\raw' }
if (-not $NoRaw) {
    if (Test-Path -LiteralPath $rawDir) {
        Copy-Item -LiteralPath $rawDir -Destination (Join-Path $target 'raw') -Recurse -Force
        $n = (Get-ChildItem -LiteralPath (Join-Path $target 'raw') -Recurse -File | Measure-Object).Count
        Write-Host "raw store: $n files copied from $rawDir"
    } else {
        Write-Host "raw store: $rawDir not found, skipped"
    }
}

$dataDir = Split-Path -Parent $rawDir
foreach ($f in @('scheduler_state.json', 'codal_state.json')) {
    $p = Join-Path $dataDir $f
    if (Test-Path -LiteralPath $p) { Copy-Item -LiteralPath $p -Destination $target }
}

# Keep the newest $Keep backups (folders named yyyyMMdd-HHmmss).
if ($Keep -gt 0) {
    $all = @(Get-ChildItem -LiteralPath $Destination -Directory |
        Where-Object { $_.Name -match '^\d{8}-\d{6}$' } | Sort-Object Name -Descending)
    if ($all.Count -gt $Keep) {
        $all[$Keep..($all.Count - 1)] | ForEach-Object {
            Write-Host "removing old backup $($_.Name)"
            Remove-Item -LiteralPath $_.FullName -Recurse -Force
        }
    }
}
Write-Host "backup complete: $target"
exit 0
