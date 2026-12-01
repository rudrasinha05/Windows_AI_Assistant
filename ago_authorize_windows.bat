@echo off
rem Founder only: choose what ago_loop may do on its own (asks you to type haan)
cd /d "%~dp0"
".venv\Scripts\python.exe" -X utf8 -m baba5.ago_loop authorize
pause
