@echo off
setlocal
cd /d "%~dp0"

set "PY=D:\Users\admin\AppData\Local\Programs\Python\Python313\python.exe"
if exist "%PY%" goto havery
set "PY=python"
where python >nul 2>&1
if errorlevel 1 (
  echo [ERROR] Python not found.
  echo Edit this file and set PY to your python.exe path.
  pause
  exit /b 1
)
:havery

rem If the service is already running, just open the browser.
powershell -NoProfile -ExecutionPolicy Bypass -Command "try{(Invoke-WebRequest 'http://127.0.0.1:8777/api/status' -UseBasicParsing -TimeoutSec 2)|Out-Null;exit 0}catch{exit 1}"
if not errorlevel 1 goto open

start "haiguan-ui" /min "%PY%" app.py

rem Wait up to 30 seconds for the service to become ready.
powershell -NoProfile -ExecutionPolicy Bypass -Command "for($i=0;$i -lt 30;$i++){try{(Invoke-WebRequest 'http://127.0.0.1:8777/api/status' -UseBasicParsing -TimeoutSec 1)|Out-Null;exit 0}catch{Start-Sleep -Milliseconds 800}};exit 1"
if not errorlevel 1 goto open

echo.
echo [ERROR] http://127.0.0.1:8777 did not start within 30 seconds.
echo   1. Make sure port 8777 is not used by another program.
echo   2. Run it manually to see the error:
echo        "%PY%" app.py
echo.
pause
exit /b 1

:open
start "" http://127.0.0.1:8777
exit /b 0
