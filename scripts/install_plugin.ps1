# Instala o actualiza el plugin EliteTradeBridge en EDMC.
# Copia solo load.py y bridge.py; no modifica config.toml de EDMC.
param(
    [string]$SourceDir = (Join-Path (Split-Path -Parent $PSScriptRoot) "edmc_plugin\EliteTradeBridge"),
    [string]$PluginsDir = (Join-Path $env:LOCALAPPDATA "EDMarketConnector\plugins"),
    [string]$DataDir = $(if ($env:ETP_DATA_DIR) { $env:ETP_DATA_DIR } else { Join-Path $env:LOCALAPPDATA "EliteTradePlanner" }),
    [switch]$SkipBridgeCheck
)
$ErrorActionPreference = "Stop"

$loadPy = Join-Path $SourceDir "load.py"
$bridgePy = Join-Path $SourceDir "bridge.py"
if (-not (Test-Path $loadPy)) { throw "No se encontró load.py en $SourceDir" }
if (-not (Test-Path $bridgePy)) { throw "No se encontró bridge.py en $SourceDir" }

$bridgeJson = Join-Path $DataDir "bridge.json"
if (-not $SkipBridgeCheck -and -not (Test-Path $bridgeJson)) {
    throw "No existe bridge.json en $DataDir. Arranca el backend una vez (scripts\run.ps1) y vuelve a ejecutar este script."
}

$target = Join-Path $PluginsDir "EliteTradeBridge"
New-Item -ItemType Directory -Force -Path $target | Out-Null
Copy-Item -Force $loadPy (Join-Path $target "load.py")
Copy-Item -Force $bridgePy (Join-Path $target "bridge.py")

Write-Host "Plugin EliteTradeBridge instalado en: $target"
Write-Host "Reinicia EDMC para cargarlo. El log del plugin está en: $(Join-Path $DataDir 'logs\plugin.log')"
