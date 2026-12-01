@echo off
cd /d "%~dp0"
echo BABA Live - bas boliye. Band karne ke liye ye window band karo (ya Ctrl+C).
".venv\Scripts\python.exe" -X utf8 -m baba5.live --console
pause
