@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (echo Pehle setup_windows.bat chalao & pause & exit /b 1)
".venv\Scripts\python.exe" -X utf8 -m baba5 --console
pause
