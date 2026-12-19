# Starts the backend (http://127.0.0.1:8000) and frontend (http://localhost:5173) in two windows,
# then opens the app in your browser. Close the two windows to stop it.
$root = $PSScriptRoot
$backend = Join-Path $root "backend"
$frontend = Join-Path $root "frontend"

# "alembic upgrade head" adds new database tables after an update (does nothing if they are there).
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$backend'; `$host.UI.RawUI.WindowTitle='SmenX - backend'; .\venv\Scripts\alembic.exe upgrade head; .\venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000 --reload"
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$frontend'; `$host.UI.RawUI.WindowTitle='SmenX - frontend'; npm run dev"

Start-Sleep -Seconds 4
Start-Process "http://localhost:5173"
