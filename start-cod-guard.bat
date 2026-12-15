@echo off
setlocal
cd /d "%~dp0"

echo [1/5] Checking Docker Desktop...
docker info >nul 2>&1
if not errorlevel 1 goto docker_ready
echo Starting Docker Desktop...
start "" "C:\Program Files\Docker\Docker\Docker Desktop.exe"
:wait_docker
timeout /t 3 /nobreak >nul
docker info >nul 2>&1
if errorlevel 1 goto wait_docker
:docker_ready

echo [2/5] Starting PostgreSQL and Redis containers...
docker start cod-guard-postgres cod-guard-redis >nul
:wait_pg
docker exec cod-guard-postgres pg_isready -U postgres -d cod_guard >nul 2>&1
if errorlevel 1 (
    timeout /t 2 /nobreak >nul
    goto wait_pg
)

echo [3/5] Starting Local SMTP & Web Inbox (http://127.0.0.1:8025)...
start "COD-Guard Local Inbox (8025)" cmd /k ""%~dp0.venv\Scripts\python.exe" "C:\Users\arsal\.gemini\antigravity\brain\cfed9fd8-2364-48fe-af7a-fc7d0776d64c\scratch\local_smtp.py" "%~dp0host-data\local-emails.log""

echo [4/5] Starting FastAPI Backend (http://127.0.0.1:8000)...
start "COD-Guard Backend API (8000)" powershell -NoExit -Command "Set-Location '%~dp0'; Get-Content .env | ForEach-Object { if ($_ -match '^([^=]+)=(.*)$') { [Environment]::SetEnvironmentVariable($matches[1], $matches[2], 'Process') } }; .\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --no-access-log"

echo [5/5] Starting React Portal (http://localhost:5173)...
start "COD-Guard React Portal (5173)" cmd /k "cd /d "%~dp0frontend\portal" && npm run dev"

echo Waiting for servers to warm up...
timeout /t 5 /nobreak >nul
start "" "http://localhost:5173/"
start "" "http://127.0.0.1:8025/"

echo.
echo COD-Guard is starting!
echo   Portal:      http://localhost:5173/
echo   Local Inbox: http://127.0.0.1:8025/
echo   API Docs:    http://127.0.0.1:8000/docs
echo.
pause
