@echo off
rem Continue AGO development within the scope you already allowed (same as telling BABA "AGO ka kaam aage badhao")
cd /d "%~dp0"
".venv\Scripts\python.exe" -X utf8 -m baba5.ago_loop resume
timeout /t 5 >nul
