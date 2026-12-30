@echo off
setlocal
cd /d "%~dp0"
set "FYP_DB=%CD%\server\accept-020.sqlite3"
set "FYP_POSTGRES_DSN="
set "FYP_WECHAT_APP_ID="
set "FYP_WECHAT_APP_SECRET="
set "FYP_MIMO_ENABLED=0"
set "MIMO_API_KEY="
".venv\Scripts\python.exe" -m uvicorn server.app.main:app --host 127.0.0.1 --port 8020
endlocal
