@echo off
cd /d "%~dp0"
echo Open http://127.0.0.1:8010/ in your browser
".venv\Scripts\python.exe" -m server.admin
pause
