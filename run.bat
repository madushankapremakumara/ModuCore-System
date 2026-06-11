@echo off
setlocal EnableDelayedExpansion
title ModuCore — Modular Auth System

echo.
echo  ===========================================
echo   ModuCore Auth System
echo  ===========================================
echo.

:: ── Step 1: Check Python ─────────────────────
echo  [1/4] Checking Python...
python --version >nul 2>&1
if errorlevel 1 (
    echo.
    echo  [ERROR] Python not found.
    echo  Download from: https://www.python.org/downloads/
    echo  Check "Add Python to PATH" during install.
    echo.
    pause
    exit /b 1
)
for /f "tokens=2" %%v in ('python --version 2^>^&1') do set PY_VER=%%v
echo         Python %PY_VER% found.

:: ── Step 2: Virtual environment ──────────────
echo  [2/4] Setting up virtual environment...
if not exist "venv\" (
    python -m venv venv
    if errorlevel 1 (
        echo  [ERROR] Failed to create venv.
        pause
        exit /b 1
    )
    echo         venv created.
) else (
    echo         venv already exists.
)
call venv\Scripts\activate.bat

:: ── Step 3: Install dependencies ─────────────
echo  [3/4] Checking dependencies...
pip show flask >nul 2>&1
if errorlevel 1 (
    echo         Installing packages...
    pip install -r requirements.txt --quiet
    if errorlevel 1 (
        echo  [ERROR] pip install failed. Check internet connection.
        pause
        exit /b 1
    )
) else (
    echo         Dependencies OK.
)

:: ── Step 4: Get local IP and launch ──────────
echo  [4/4] Starting server...

:: Get local IP address
for /f "tokens=2 delims=:" %%i in ('ipconfig ^| findstr /i "IPv4"') do (
    set RAW_IP=%%i
    goto :got_ip
)
:got_ip
set LOCAL_IP=%RAW_IP: =%

if not exist "db\app.db" (
    echo.
    echo  -----------------------------------------
    echo   FIRST RUN — Database will be created
    echo  -----------------------------------------
    echo   Default login:
    echo     Username : superadmin
    echo     Password : Admin@1234
    echo   (You will be asked to change it)
    echo  -----------------------------------------
)

echo.
echo  ==========================================
echo   ModuCore is running!
echo.
echo   Local:    http://127.0.0.1:5000
echo   Network:  http://%LOCAL_IP%:5000
echo.
echo   Share the Network URL with devices on
echo   your local network to connect.
echo.
echo   Press Ctrl+C to stop the server.
echo  ==========================================
echo.

:: Open browser
start "" cmd /c "timeout /t 2 >nul && start http://127.0.0.1:5000"

set FLASK_DEBUG=0
python app.py

echo.
echo  Server stopped.
call venv\Scripts\deactivate.bat
pause
endlocal
