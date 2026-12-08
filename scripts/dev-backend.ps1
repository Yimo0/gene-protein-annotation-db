$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '../backend')
try {
    python -m flask --app wsgi run -p 5000 @args
    $result = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $result
