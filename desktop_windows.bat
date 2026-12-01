@echo off
REM BABA desktop: tray icon + top-center listening indicator (no console). First run installs PySide6.
cd /d "%~dp0"
".venv\Scripts\python.exe" -c "import PySide6" 2>nul || ".venv\Scripts\python.exe" -m pip install "PySide6-Essentials>=6.8"
start "" ".venv\Scripts\pythonw.exe" -X utf8 baba_desktop.pyw %*
