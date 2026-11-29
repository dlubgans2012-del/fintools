param(
    [Parameter(Mandatory = $true)][ValidateSet('install', 'run', 'test')][string]$Action,
    [switch]$WithTests,
    [ValidateRange(1, 65535)][int]$Port = 4173
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root '.venv\Scripts\python.exe'
$VersionCheck = 'import sys; sys.exit(int(sys.version_info < (3, 12)))'

if ($Action -eq 'install') {
    if (-not (Get-Command node -CommandType Application -ErrorAction SilentlyContinue) -or
        -not (Get-Command npm.cmd -CommandType Application -ErrorAction SilentlyContinue)) {
        throw 'Node.js 24 LTS and npm.cmd are required in PATH.'
    }

    if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
        $Launcher = Get-Command py -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        $Bootstrap = $null
        $BootstrapArgs = @()
        if ($Launcher) {
            & $Launcher.Source -3.12 -c $VersionCheck
            if ($LASTEXITCODE -eq 0) {
                $Bootstrap = $Launcher.Source
                $BootstrapArgs = @('-3.12')
            }
        }
        if (-not $Bootstrap) {
            $DirectPython = Get-Command python -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($DirectPython) {
                & $DirectPython.Source -c $VersionCheck
                if ($LASTEXITCODE -eq 0) { $Bootstrap = $DirectPython.Source }
            }
        }
        if (-not $Bootstrap) { throw 'Python 3.12 or newer is required in PATH.' }

        & $Bootstrap @BootstrapArgs -m venv (Join-Path $Root '.venv')
        if ($LASTEXITCODE -ne 0) { throw "Could not create .venv (exit $LASTEXITCODE)." }
    }
}

if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    throw 'Run scripts/install.ps1 first.'
}

& $Python -c $VersionCheck
if ($LASTEXITCODE -ne 0) {
    throw 'The .venv interpreter is unavailable or too old. Move this .venv aside and run scripts/install.ps1 again.'
}

$AtlasArgs = @($Action)
if ($Action -eq 'install' -and $WithTests) { $AtlasArgs += '--with-tests' }
if ($Action -eq 'run') { $AtlasArgs += @('--port', "$Port") }

& $Python (Join-Path $PSScriptRoot 'local.py') @AtlasArgs
exit $LASTEXITCODE
