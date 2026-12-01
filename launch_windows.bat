@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (echo Pehle setup_windows.bat chalao & pause & exit /b 1)
start "BABA" ".venv\Scripts\pythonw.exe" -m baba5
