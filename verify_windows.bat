@echo off
cd /d "%~dp0"
set OUT=%~dp0verify_result.txt
echo verify %date% %time% > "%OUT%"
".venv\Scripts\python.exe" -X utf8 -m unittest discover -s tests >> "%OUT%" 2>&1
echo tests exit %errorlevel% >> "%OUT%"
set BABA5_LOGS=%~dp0e2e_logs\tray
if exist "%BABA5_LOGS%\baba.log" del "%BABA5_LOGS%\baba.log"
start "BABA" ".venv\Scripts\pythonw.exe" -m baba5
echo tray started >> "%OUT%"
