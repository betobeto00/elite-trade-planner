# Arranca el MVP local (backend sirve API + frontend ya compilado) en 127.0.0.1:8787.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    throw "No existe .venv. Crea el entorno: py -3.13 -m venv .venv ; .\.venv\Scripts\pip install -e .\backend[dev]"
}
if (-not (Test-Path (Join-Path $root "frontend\dist\index.html"))) {
    Write-Host "Aviso: frontend/dist no existe. Ejecuta 'npm run build' en frontend/." -ForegroundColor Yellow
}
Set-Location (Join-Path $root "backend")
& $python -m uvicorn app.main:app --host 127.0.0.1 --port 8787
