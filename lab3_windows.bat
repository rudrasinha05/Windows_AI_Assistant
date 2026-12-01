@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" -X utf8 -m baba5.diag kokoro_lab whisper_gpu nvsmi
echo.
echo Lab 3 poora. Ye window band kar sakte ho.
pause
