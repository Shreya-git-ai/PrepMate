$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Test-Path ".\venv\Scripts\python.exe")) {
    py -3.12 -m venv .\venv
    if ($LASTEXITCODE -ne 0) { throw "Could not create the Python 3.12 venv" }
}

& .\venv\Scripts\Activate.ps1
if (-not $env:VIRTUAL_ENV -or [System.IO.Path]::GetFullPath($env:VIRTUAL_ENV) -ne [System.IO.Path]::GetFullPath(".\venv")) {
    throw "Could not activate .\venv"
}
$pythonVersion = python -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
if ($LASTEXITCODE -ne 0) { throw "Could not run Python from .\venv" }
if ($pythonVersion -ne "3.12") { throw "Python 3.12 is required in .\venv; found $pythonVersion" }
python -m pip install -r requirements-dev.txt
if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed" }

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Created .env from .env.example. Set DATABASE_URL, SECRET_KEY, and GROQ_API_KEY as needed."
}

python .\scripts\check_db.py
if ($LASTEXITCODE -ne 0) { throw "Database check failed; update .env and rerun this script." }
python -m alembic upgrade head
if ($LASTEXITCODE -ne 0) { throw "Database migrations failed" }

Write-Host "Setup complete. Start the backend with: .\venv\Scripts\python.exe -m uvicorn api.app:app --reload --port 8000"
Write-Host "Start the frontend in another terminal with: cd Frontend; npm run dev"
