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

# Optional: secrets such as LLM_API_KEY in a git-ignored .env file (KEY=value per line)
$dotenv = Join-Path $root ".env"
if (Test-Path $dotenv) {
  Get-Content $dotenv | Where-Object { $_ -match '^\s*[A-Za-z_][A-Za-z0-9_]*\s*=' } | ForEach-Object {
    $k, $v = $_ -split '=', 2
    $v = ($v -replace '\s+#.*$', '').Trim().Trim('"')   # "480   # a note" -> 480
    Set-Item -Path "env:$($k.Trim())" -Value $v
  }
  Write-Host "Loaded settings from .env"
}
if ($env:LLM_API_KEY) { Write-Host "LLM arbitration: ON ($(if ($env:LLM_MODEL) { $env:LLM_MODEL } else { 'qwen/qwen3.8-27b' }))" -ForegroundColor Cyan }
else { Write-Host "LLM arbitration: off (no LLM_API_KEY) - disagreements keep the Stage-A pick" -ForegroundColor Yellow }

$nw = Join-Path $root "core\weights\vit_bilstm.pt"
if ($env:NEURAL_VOTER -in @("1", "on", "true") -and (Test-Path $nw)) { Write-Host "Neural voter (ViT+BiLSTM): ON - adds ~15-30 s per analysis" -ForegroundColor Cyan }
else { Write-Host "Neural voter (ViT+BiLSTM): off (set NEURAL_VOTER=on in .env to enable)" }

$env:DEMO_ACCESS_CODE = $Code
Write-Host ""
Write-Host "CineScout: http://127.0.0.1:$Port   access code: $Code   (Ctrl+C to stop)" -ForegroundColor Green
& $py -m uvicorn cinescout_api.app:app --app-dir api --host 127.0.0.1 --port $Port --workers 1
