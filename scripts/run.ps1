param([ValidateRange(1, 65535)][int]$Port = 4173)
& (Join-Path $PSScriptRoot 'local.ps1') -Action run -Port $Port
exit $LASTEXITCODE
