# Start CineScout locally on Windows:  powershell -ExecutionPolicy Bypass -File scripts\run-local.ps1
# Then open http://127.0.0.1:8000  (access code: demo, or whatever you pass with -Code)
param([string]$Code = "demo", [int]$Port = 8000, [switch]$Rebuild)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$py = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) {
  Write-Host "Creating Python environment (first run, a few minutes)..."
  py -m venv .venv
  & $py -m pip install --upgrade pip
  & $py -m pip install torch --index-url https://download.pytorch.org/whl/cpu
  & $py -m pip install -e core -e api pytest
}

$weights = if ($env:CINESCOUT_WEIGHTS) { $env:CINESCOUT_WEIGHTS } else { Join-Path $root "core\weights\Unet_LVSA_best.pkl" }
if (-not (Test-Path $weights)) {
  Write-Host "U-Net weights not found at $weights" -ForegroundColor Red
  Write-Host "Copy Unet_LVSA_best.pkl there (e.g. from E:\CINE-Test1) or set CINESCOUT_WEIGHTS." -ForegroundColor Red
  exit 1
}

if ($Rebuild -or -not (Test-Path (Join-Path $root "web\dist\index.html"))) {
  Write-Host "Building the web app..."
  Push-Location web
  if (-not (Test-Path node_modules)) { npm install }
  npm run build
  Pop-Location
}

$env:DEMO_ACCESS_CODE = $Code
Write-Host ""
Write-Host "CineScout: http://127.0.0.1:$Port   access code: $Code   (Ctrl+C to stop)" -ForegroundColor Green
& $py -m uvicorn cinescout_api.app:app --app-dir api --host 127.0.0.1 --port $Port --workers 1
