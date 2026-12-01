@echo off
rem AGO development status (read-only)
cd /d "%~dp0"
".venv\Scripts\python.exe" -X utf8 -m baba5.ago_loop status > ago_status.txt 2>&1
type ago_status.txt
pause
