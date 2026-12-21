# Starts the backend (http://127.0.0.1:8000), the frontend (http://localhost:5173) and the phone agent (waiting
# for calls and for the Test page) in their own windows, then opens the app in your browser. Close the windows to stop it.
# -Phone: the frontend runs on https and is open to your Wi-Fi, so a phone can open the Test call page
# (phone browsers allow the microphone only over https). It also makes sure a phone can reach it: missing npm
# packages are installed, the firewall is fixed (phone-network.ps1, asks Windows for permission once), and it
# checks the site is up, then shows the address and a QR code to scan with the phone's camera.
param([switch]$Phone)
$root = $PSScriptRoot
$backend = Join-Path $root "backend"
$frontend = Join-Path $root "frontend"

if ($Phone) {
    # packages added after the first setup (https certificate, QR code)
    $need = @("@vitejs\plugin-basic-ssl", "qrcode-terminal") | Where-Object { -not (Test-Path (Join-Path $frontend "node_modules\$_")) }
    if ($need) {
        Write-Host "Installing website packages (once)..." -ForegroundColor Cyan
        Push-Location $frontend; npm install --silent; Pop-Location
    }
    $ip = & (Join-Path $root "phone-network.ps1") | Select-Object -Last 1
}

# "alembic upgrade head" adds new database tables after an update (does nothing if they are there).
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$backend'; `$host.UI.RawUI.WindowTitle='SmenX - backend'; .\venv\Scripts\alembic.exe upgrade head; .\venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000 --reload"
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$frontend'; `$host.UI.RawUI.WindowTitle='SmenX - frontend'; npm run $(if ($Phone) { 'phone' } else { 'dev' })"

# The phone agent, waiting for calls: the website's Test page needs it (it picks up the test calls).
# Not started twice: if its window is already open, that one is used.
$agentDir = Join-Path $root "phone_agent"
$agentPy = Join-Path $agentDir "venv\Scripts\python.exe"
$agentRunning = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like "*agent.py dev*" }
if ((Test-Path $agentPy) -and (Test-Path (Join-Path $agentDir ".env")) -and -not $agentRunning) {
    Start-Process (Join-Path $agentDir "start-agent.bat") -WorkingDirectory $agentDir
}

Start-Sleep -Seconds 4
if ($Phone) {
    if (-not $ip) {
        $ip = (Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" -and $_.PrefixOrigin -ne "WellKnown" } | Select-Object -First 1).IPAddress
    }
    # wait until the website answers on the Wi-Fi address
    $up = $false
    for ($i = 0; $i -lt 30 -and -not $up; $i++) {
        $c = New-Object System.Net.Sockets.TcpClient
        try { $up = $c.ConnectAsync($ip, 5173).Wait(1000) } catch { $up = $false } finally { $c.Close() }
        if (-not $up) { Start-Sleep -Seconds 1 }
    }
    $url = "https://$($ip):5173/test"
    Write-Host ""
    if ($up) {
        Write-Host "The website is up. On your phone (same Wi-Fi) open:  $url" -ForegroundColor Green
        Write-Host "or scan this with the phone's camera:"
        Push-Location $frontend; node scripts/phone-qr.mjs $url; Pop-Location
    } else {
        Write-Host "The website did not start: look at the 'SmenX - frontend' window for the error." -ForegroundColor Red
        Write-Host "When it runs, on your phone open:  $url"
    }
    Write-Host "The phone warns that the certificate is not trusted: choose Advanced, then Continue / Proceed."
    Write-Host "Still does not open on the phone? Check that the phone is on the same Wi-Fi (not a guest network or"
    Write-Host "mobile data): its IP address must start like the PC's ($ip). Some routers keep Wi-Fi devices apart"
    Write-Host "('AP isolation' / 'client isolation' in the router settings): turn that off."
    Write-Host "Keep the 'SmenX - phone agent' window open: it picks up the test calls."
    Start-Process "https://localhost:5173"
} else {
    Start-Process "http://localhost:5173"
}
