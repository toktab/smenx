# One-time setup (safe to run again): Python venv + packages, npm packages, database tables.
# Run from the SmenX folder:  powershell -ExecutionPolicy Bypass -File .\setup.ps1
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot

$py = Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"
if (-not (Test-Path $py)) { $py = (Get-Command python -ErrorAction SilentlyContinue).Source }
if (-not $py) { throw "Python 3.12 not found. Install it: winget install Python.Python.3.12" }

Write-Host "== Backend: virtual environment and packages" -ForegroundColor Cyan
Set-Location (Join-Path $root "backend")
if (-not (Test-Path "venv")) { & $py -m venv venv }
.\venv\Scripts\python.exe -m pip install --quiet --upgrade pip
.\venv\Scripts\python.exe -m pip install --quiet -r requirements.txt
if (-not (Test-Path ".env")) { Copy-Item .env.example .env; Write-Host "Created backend\.env - put your ElevenLabs API key in it." -ForegroundColor Yellow }

Write-Host "== Database: creating tables (alembic upgrade head)" -ForegroundColor Cyan
.\venv\Scripts\alembic.exe upgrade head
if ($LASTEXITCODE -ne 0) {
  Write-Host "Could not reach MySQL. Run db\setup.sql as the MySQL root user first (see README.md), then run this script again." -ForegroundColor Red
  exit 1
}

Write-Host "== Frontend: npm packages" -ForegroundColor Cyan
Set-Location (Join-Path $root "frontend")
npm install --silent

Set-Location $root
Write-Host "Done. Start the app with: .\start.ps1" -ForegroundColor Green
