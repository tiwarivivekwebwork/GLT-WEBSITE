@echo off
REM One-click start. Uses port 8010 so old copies still running on port 8000 cannot get in the way.
REM Needs Python 3.10+ and Node 18+. (MongoDB is optional: without it a temporary in-memory database is used.)
setlocal
cd /d "%~dp0"
set PORT=8010

echo.
echo [1/5] Checking that this folder has the new admin code...
findstr /C:"admin_login" backend\app\routers\admin.py >nul 2>&1
if errorlevel 1 (
  echo.
  echo   PROBLEM: this folder has the OLD files ^(no admin login in backend\app\routers\admin.py^).
  echo   Unzip glt-app-complete.zip into a NEW empty folder, copy your .env into it, and run this file from there.
  echo.
  pause
  exit /b 1
)

echo [2/5] Freeing port %PORT% if something is using it...
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":%PORT% " ^| findstr LISTENING') do taskkill /PID %%a /F >nul 2>&1

echo [3/5] Building the website (first time takes a minute)...
cd frontend
call npm install --silent
call npm run build
if errorlevel 1 ( echo. & echo   PROBLEM: the website build failed. Send me the red text above. & pause & exit /b 1 )
cd ..\backend

echo [4/5] Installing backend packages...
if not exist .venv python -m venv .venv
call .venv\Scripts\activate
pip install -q -r requirements.txt
if errorlevel 1 ( echo. & echo   PROBLEM: pip install failed. Send me the red text above. & pause & exit /b 1 )

echo [5/5] Starting. Your browser opens in a few seconds. KEEP THIS WINDOW OPEN.
start "" cmd /c "timeout /t 7 >nul & start http://127.0.0.1:%PORT%/admin"
python -m uvicorn app.main:app --host 127.0.0.1 --port %PORT%
pause
