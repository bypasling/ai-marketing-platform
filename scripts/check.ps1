$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    python -B -m compileall backend/src
    python -B -m unittest discover -s backend/tests -p "test_*.py"
    Write-Host "Local checks passed" -ForegroundColor Green
} finally {
    Pop-Location
}
