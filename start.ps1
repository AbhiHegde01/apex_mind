# Apex Mind: one-command start (Windows PowerShell)
# First time: installs dependencies. Then builds the UI and serves everything at http://localhost:8000
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path

Push-Location "$root\backend"
if (-not (Test-Path ".venv")) {
    python -m venv .venv
    .\.venv\Scripts\pip install -r requirements.txt
    .\.venv\Scripts\python -m playwright install chromium
}
if (-not (Test-Path ".env")) { Copy-Item ".env.example" ".env"; Write-Host "Created backend\.env: add your free API keys there." }
Pop-Location

Push-Location "$root\frontend"
if (-not (Test-Path "node_modules")) { npm install }
npm run build
Pop-Location

Push-Location "$root\backend"
Write-Host "`nApex Mind running at http://localhost:8000`n"
.\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
Pop-Location
