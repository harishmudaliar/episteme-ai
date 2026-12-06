param(
    [string]$EnvFile = '',
    [int]$ApiPort = 8001,
    [int]$WebPort = 5173,
    [int]$DbPort = 55432,
    [switch]$ExternalDb,
    [switch]$Demo,
    [switch]$DemoDb
)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$launcherArguments = @((Join-Path $projectRoot 'backend/dev.py'), '--api-port', $ApiPort, '--web-port', $WebPort, '--db-port', $DbPort)
if ($EnvFile) { $launcherArguments += @('--env-file', (Resolve-Path -LiteralPath $EnvFile).Path) }
if ($ExternalDb) { $launcherArguments += '--external-db' }
if ($Demo) { $launcherArguments += '--demo' }
if ($DemoDb) { $launcherArguments += '--demo-db' }
Push-Location -LiteralPath $projectRoot
try { & python @launcherArguments; if ($LASTEXITCODE -ne 0) { throw 'EPISTEME startup failed; see the diagnostic above.' } }
finally { Pop-Location }
