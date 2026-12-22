param([switch]$Full)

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
    if ($Full) {
        & npm.cmd --prefix apps/web run format:check
        if ($LASTEXITCODE -ne 0) { throw "Console formatting check failed." }
        & npm.cmd --prefix apps/web run build
        if ($LASTEXITCODE -ne 0) { throw "Console build failed." }
        Invoke-BackendPython -B -X utf8 scripts/verify_postgres.py
        Invoke-BackendPython -B -X utf8 scripts/verify_startup.py
        Invoke-BackendPython -B -X utf8 scripts/verify_web.py
    }
    Write-Host "Local checks passed" -ForegroundColor Green
} finally {
    Pop-Location
}
