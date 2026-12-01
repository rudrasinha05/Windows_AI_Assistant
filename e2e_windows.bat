@echo off
cd /d "%~dp0"
set BABA5_LOGS=%~dp0e2e_logs
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'baba5\.(selftest|__main__|playcmds)|-m baba5( |$)' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
".venv\Scripts\python.exe" -X utf8 -m baba5.e2e
echo.
echo E2E poora. Ye window band kar sakte ho.
pause
