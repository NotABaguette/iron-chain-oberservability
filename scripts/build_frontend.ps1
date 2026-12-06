<#
.SYNOPSIS
  Build the frontend into frontend\dist (npm ci + npm run build). Needs Node.js and
  access to the npm registry (or a populated npm cache). Not needed on a server that
  receives a copy with frontend\dist already built.

.PARAMETER DryRun
  Print the resolved folder and commands without running them.
#>
param([switch]$DryRun)
$ErrorActionPreference = 'Stop'

$Root = Split-Path -Parent $PSScriptRoot
$Frontend = Join-Path $Root 'frontend'
if (-not (Test-Path -LiteralPath (Join-Path $Frontend 'package-lock.json'))) {
    throw "package-lock.json not found in $Frontend"
}
if ($DryRun) {
    Write-Host "frontend folder: $Frontend"
    Write-Host "would run: npm ci ; npm run build   (output: $(Join-Path $Frontend 'dist'))"
    exit 0
}
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { throw "npm not found - install Node.js LTS." }

Push-Location -LiteralPath $Frontend
try {
    & npm ci
    if ($LASTEXITCODE -ne 0) { throw "npm ci failed ($LASTEXITCODE)" }
    & npm run build
    if ($LASTEXITCODE -ne 0) { throw "npm run build failed ($LASTEXITCODE)" }
} finally {
    Pop-Location
}
Write-Host "built: $(Join-Path $Frontend 'dist')"
exit 0
