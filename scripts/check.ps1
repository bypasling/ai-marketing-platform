$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root 'backend\.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    throw "Create backend\.venv with Python 3.13 and install backend[dev] first."
}
function Invoke-BackendPython {
    & $python @args
    if ($LASTEXITCODE -ne 0) { throw "Check failed ($LASTEXITCODE): $args" }
}
Push-Location $root
try {
    Invoke-BackendPython -I -B scripts/check_public.py
    Invoke-BackendPython -m pip check
    Invoke-BackendPython -B -m compileall -q backend/src
    Invoke-BackendPython -m ruff check backend/src backend/tests scripts
    Invoke-BackendPython -m mypy backend/src/marketing_platform
    Invoke-BackendPython -B -m unittest discover -v -s backend/tests -p "test_*.py"
    Write-Host "Local checks passed" -ForegroundColor Green
} finally {
    Pop-Location
}
