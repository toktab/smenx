# Starts the backend (http://127.0.0.1:8000) and frontend (http://localhost:5173) in two windows,
# then opens the app in your browser. Close the two windows to stop it.
# -Phone: the frontend runs on https and is open to your Wi-Fi, so a phone can open the Test call page
# (phone browsers allow the microphone only over https). The frontend window shows the address for the phone.
param([switch]$Phone)
$root = $PSScriptRoot
$backend = Join-Path $root "backend"
$frontend = Join-Path $root "frontend"

# "alembic upgrade head" adds new database tables after an update (does nothing if they are there).
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$backend'; `$host.UI.RawUI.WindowTitle='SmenX - backend'; .\venv\Scripts\alembic.exe upgrade head; .\venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000 --reload"
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$frontend'; `$host.UI.RawUI.WindowTitle='SmenX - frontend'; npm run $(if ($Phone) { 'phone' } else { 'dev' })"

Start-Sleep -Seconds 4
if ($Phone) {
    $ip = (Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" -and $_.PrefixOrigin -ne "WellKnown" } | Select-Object -First 1).IPAddress
    Write-Host ""
    Write-Host "On your phone (same Wi-Fi) open:  https://$($ip):5173/test" -ForegroundColor Green
    Write-Host "(if that does not open, use a 'Network' address shown in the SmenX - frontend window, with /test)"
    Write-Host "The phone warns that the certificate is not trusted: choose Advanced, then Continue / Proceed."
    Write-Host "If Windows asks whether Node.js may use the network, allow it on private networks."
    Write-Host "Keep phone_agent\start-agent.bat running so the agent picks up."
    Start-Process "https://localhost:5173"
} else {
    Start-Process "http://localhost:5173"
}
