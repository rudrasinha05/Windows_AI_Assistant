@echo off
REM BABA desktop with a console window showing the log (for testing).
cd /d "%~dp0"
".venv\Scripts\python.exe" -c "import PySide6" 2>nul || ".venv\Scripts\python.exe" -m pip install "PySide6-Essentials>=6.8"
".venv\Scripts\python.exe" -X utf8 -m baba5.desktop --console %*
pause
