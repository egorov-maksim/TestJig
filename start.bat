@echo off
cd /d "%~dp0"
if not exist config.json (
  echo config.json not found. Copy config.example.json to config.json and edit it first.
  pause
  exit /b 1
)
timeout /t 3 >nul
start "" http://127.0.0.1:5000
.venv\Scripts\python app.py
pause
