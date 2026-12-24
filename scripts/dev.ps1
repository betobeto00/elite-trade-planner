# Desarrollo: backend en 127.0.0.1:8787 y Vite en 127.0.0.1:5173 (proxy /api).
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    throw "No existe .venv. Crea el entorno: py -3.13 -m venv .venv ; .\.venv\Scripts\pip install -e .\backend[dev]"
}
if (-not (Test-Path (Join-Path $root "frontend\node_modules"))) {
    throw "Faltan dependencias frontend. Ejecuta 'npm install' en frontend/."
}
$backend = Start-Process -FilePath $python -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8787", "--reload" -WorkingDirectory (Join-Path $root "backend") -PassThru
Write-Host "Backend PID $($backend.Id) en http://127.0.0.1:8787"
try {
    Set-Location (Join-Path $root "frontend")
    npm run dev
} finally {
    if (-not $backend.HasExited) { Stop-Process -Id $backend.Id -Force }
}
