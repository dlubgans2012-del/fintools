param(
    [Parameter(Mandatory = $true)][ValidateSet('install', 'run', 'test')][string]$Action,
    [switch]$WithTests,
    [ValidateRange(1, 65535)][int]$Port = 4173
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root '.venv\Scripts\python.exe'

if ($Action -eq 'install' -and -not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        & py -3.12 -m venv (Join-Path $Root '.venv')
    } else {
        & python -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else "Python 3.12 or newer is required.")'
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        & python -m venv (Join-Path $Root '.venv')
    }
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    throw 'Run scripts/install.ps1 first.'
}

$AtlasArgs = @($Action)
if ($Action -eq 'install' -and $WithTests) { $AtlasArgs += '--with-tests' }
if ($Action -eq 'run') { $AtlasArgs += @('--port', "$Port") }

& $Python (Join-Path $PSScriptRoot 'local.py') @AtlasArgs
exit $LASTEXITCODE
