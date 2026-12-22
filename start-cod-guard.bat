@echo off
setlocal
cd /d "%~dp0"

echo [1/3] Checking Docker Desktop...
docker info >nul 2>&1
if errorlevel 1 (
    echo Docker Desktop is not running.
    echo Please start Docker Desktop, wait until it is ready, and run this script again.
    pause
    exit /b 1
)

echo [2/3] Locating Python...
set "PYTHON=%~dp0.venv\Scripts\python.exe"
if not exist "%PYTHON%" set "PYTHON=python"
"%PYTHON%" --version >nul 2>&1
if errorlevel 1 (
    echo Python was not found. Create .venv or install Python 3.13 first.
    pause
    exit /b 1
)

echo [3/3] Starting isolated local COD-Guard stack (PostgreSQL 17, Redis 8, Mailpit, API, Celery workers, Beat, Portal)...
"%PYTHON%" scripts\local_stack.py up
if errorlevel 1 (
    echo.
    echo Startup failed. Check Docker Desktop, port availability ^(5173, 8000, 8025^), and compose logs.
    pause
    exit /b 1
)

start "" "http://localhost:5173/"
start "" "http://localhost:8025/"

echo.
echo COD-Guard local stack is healthy ^(synthetic data only^):
echo   Merchant portal: http://localhost:5173/
echo   Buyer desk:      http://localhost:5173/buyer
echo   Local inbox:     http://localhost:8025/
echo   API docs:        http://localhost:8000/docs
echo.
echo To stop the stack later:
echo   "%PYTHON%" scripts\local_stack.py stop
echo.
pause
