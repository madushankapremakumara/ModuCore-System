@echo off
setlocal

REM Ensure the script runs in the directory where the batch file is located
cd /d "%~dp0"

echo ========================================
echo  Django Environment Setup and Seeding
echo ========================================

REM 1. Create virtual environment
echo [1/7] Creating virtual environment...
python -m venv .venv
if errorlevel 1 goto :error

REM 2. Activate virtual environment
echo [2/7] Activating virtual environment...
REM 'call' is required so the script doesn't terminate here
call .venv\Scripts\activate.bat

REM 3. Install dependencies
echo [3/7] Installing requirements...
pip install -r requirements.txt
if errorlevel 1 goto :error

REM 4. Database migrations
echo [4/7] Running database migrations...
python manage.py makemigrations
if errorlevel 1 goto :error
python manage.py migrate
if errorlevel 1 goto :error

REM 5. Custom seed command
echo [5/7] Running custom seed command...
python manage.py seed
if errorlevel 1 goto :error

REM 6. Python shell seeds
echo [6/7] Running Python shell seeds...
REM We write commands to a temporary file to safely pipe them into the Django shell
echo from modules.sales_force.seed import seed_statuses > temp_seeds.py
echo seed_statuses(sender=None) >> temp_seeds.py
echo. >> temp_seeds.py
echo from modules.production.seed import seed_statuses >> temp_seeds.py
echo seed_statuses(sender=None) >> temp_seeds.py
echo. >> temp_seeds.py
echo from modules.social_leads.seed import seed_team_members >> temp_seeds.py
echo seed_team_members(sender=None) >> temp_seeds.py
echo. >> temp_seeds.py
echo from modules.inter_com.seed import seed_defaults >> temp_seeds.py
echo seed_defaults(sender=None) >> temp_seeds.py

python manage.py shell < temp_seeds.py
if errorlevel 1 (
    del temp_seeds.py
    goto :error
)
REM Clean up the temporary file
del temp_seeds.py

REM 7. Run development server
echo [7/7] Starting development server...
echo ========================================
python manage.py runserver

goto :eof

:error
echo.
echo ========================================
echo Setup failed. Please check the errors above.
echo ========================================
pause
exit /b 1