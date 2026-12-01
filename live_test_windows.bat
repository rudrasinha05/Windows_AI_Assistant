@echo off
cd /d "%~dp0"
set LOG=%~dp0e2e_logs\live_install.txt
if not exist e2e_logs mkdir e2e_logs
".venv\Scripts\python.exe" -m pip install "google-genai>=1.50" > "%LOG%" 2>&1
echo pip exit %errorlevel% >> "%LOG%"
".venv\Scripts\python.exe" -X utf8 -m baba5.live_test
echo.
echo Live test poora. Ye window band kar sakte ho.
pause
