@echo off
rem Pause AGO development (same as telling BABA "development rok do")
cd /d "%~dp0"
".venv\Scripts\python.exe" -X utf8 -m baba5.ago_loop pause
timeout /t 5 >nul
