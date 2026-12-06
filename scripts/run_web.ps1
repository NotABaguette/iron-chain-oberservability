<#
.SYNOPSIS
  Start the web server (FastAPI + built frontend). Settings come from <root>\.env.

.PARAMETER BindHost
  Address to listen on (default: ORECHAIN_HOST from .env, else 127.0.0.1).
  Use 0.0.0.0 or the machine's LAN address to open it to the network.
.PARAMETER Port
  Port (default: ORECHAIN_PORT from .env, else 8000).
.PARAMETER Dev
  Development only: no login (ORECHAIN_DEV_NO_AUTH=1). Forces 127.0.0.1; the server
  itself also refuses this flag on any non-loopback address.
.PARAMETER LogToFile
  Write server output to data\logs\web.log and web.err.log (previous run kept as *.1).
  Use this when running as a scheduled task / service without a console.

.EXAMPLE
  .\scripts\run_web.ps1
  .\scripts\run_web.ps1 -BindHost 0.0.0.0 -Port 8080
  .\scripts\run_web.ps1 -Dev
#>
param(
    [string]$BindHost = "",
    [int]$Port = 0,
    [switch]$Dev,
    [switch]$LogToFile
)
$ErrorActionPreference = 'Stop'

$Root = Split-Path -Parent $PSScriptRoot
$Backend = Join-Path $Root 'backend'
$Py = Join-Path $Backend '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $Py)) { throw "Python venv not found at $Py - run scripts\setup.ps1 first." }
if (-not (Test-Path -LiteralPath (Join-Path $Root 'frontend\dist\index.html'))) {
    Write-Warning "frontend\dist\index.html is missing - only the API will be served (run scripts\build_frontend.ps1)."
}

$cmd = @('-m', 'orechain', 'serve')
$oldNoAuth = $env:ORECHAIN_DEV_NO_AUTH
if ($Dev) {
    $loopback = @('', '127.0.0.1', 'localhost', '::1')
    if ($loopback -notcontains $BindHost) {
        throw "-Dev (no login) is only allowed on 127.0.0.1; got -BindHost $BindHost"
    }
    if (-not $BindHost) { $BindHost = '127.0.0.1' }
    $env:ORECHAIN_DEV_NO_AUTH = '1'
}
if ($BindHost) { $cmd += @('--host', $BindHost) }
if ($Port -gt 0) { $cmd += @('--port', "$Port") }

Push-Location -LiteralPath $Backend
try {
    if ($LogToFile) {
        $logDir = Join-Path $Root 'data\logs'
        New-Item -ItemType Directory -Force -Path $logDir | Out-Null
        $out = Join-Path $logDir 'web.log'
        $err = Join-Path $logDir 'web.err.log'
        foreach ($f in @($out, $err)) {
            if (Test-Path -LiteralPath $f) { Move-Item -LiteralPath $f -Destination "$f.1" -Force }
        }
        Write-Host "logging to $out and $err"
        $p = Start-Process -FilePath $Py -ArgumentList $cmd -WorkingDirectory $Backend -NoNewWindow `
            -RedirectStandardOutput $out -RedirectStandardError $err -Wait -PassThru
        $rc = $p.ExitCode
    } else {
        & $Py @cmd
        $rc = $LASTEXITCODE
    }
} finally {
    Pop-Location
    $env:ORECHAIN_DEV_NO_AUTH = $oldNoAuth
}
exit $rc
