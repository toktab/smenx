# One-time setup for the phone agent (safe to run again).
# Run from this folder:  powershell -ExecutionPolicy Bypass -File .\setup.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$py = Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"
if (-not (Test-Path $py)) { $py = (Get-Command python -ErrorAction SilentlyContinue).Source }
if (-not $py) { throw "Python 3.12 not found. Install it: winget install Python.Python.3.12" }

Write-Host "== Phone agent: virtual environment and packages" -ForegroundColor Cyan
if (-not (Test-Path "venv")) { & $py -m venv venv }
.\venv\Scripts\python.exe -m pip install --quiet --upgrade pip
.\venv\Scripts\python.exe -m pip install --quiet -r requirements.txt

Write-Host "== Downloading the voice activity model" -ForegroundColor Cyan
.\venv\Scripts\python.exe agent.py download-files

if (-not (Test-Path ".env")) { Copy-Item .env.example .env; Write-Host "Created phone_agent\.env - open it and paste your keys." -ForegroundColor Yellow }
Write-Host "Done. Talk to it with: start-console.bat   Take phone calls with: start-agent.bat" -ForegroundColor Green
