@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe py -3 -m venv .venv
if errorlevel 1 goto bad
call .venv\Scripts\activate.bat
python -m pip install -r server\requirements.txt
if errorlevel 1 goto bad
python run_dev.py --open
pause
exit /b
:bad
echo Startup failed. Please install Python 3.11+ and check network access.
pause
