param([switch]$WithTests)
& (Join-Path $PSScriptRoot 'local.ps1') -Action install -WithTests:$WithTests
exit $LASTEXITCODE
