@echo off
setlocal
cd /d "%~dp0"
title COD-Guard Startup
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start-cod-guard.ps1"
set "COD_GUARD_START_EXIT=%ERRORLEVEL%"
echo.
if not "%COD_GUARD_START_EXIT%"=="0" echo COD-Guard startup stopped. See the error above and the service windows.
echo Press any key to close this startup summary.
pause >nul
exit /b %COD_GUARD_START_EXIT%
