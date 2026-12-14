@echo off
setlocal
cd /d %~dp0

echo [GateKey] Starting Docker infrastructure...
docker compose -f deploy/docker-compose.yml up -d
if errorlevel 1 (
  echo.
  echo [GateKey] Docker is not ready.
  echo Start Docker Desktop, wait until it is running, then run this file again.
  pause
  exit /b 1
)

echo [GateKey] Starting API...
start "PaidAccess API" cmd /k ".\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000"

echo [GateKey] Starting Bot...
start "PaidAccess Bot" cmd /k ".\.venv\Scripts\python.exe -m app.bot.main"

echo.
echo [GateKey] Started.
echo API: http://127.0.0.1:8000/healthz
echo Bot: @GatePassAppBot
echo.
pause
