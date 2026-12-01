@echo off
cd /d "%~dp0"
echo Whisper small vs large-v3-turbo (turbo ~1.6 GB download)
".venv\Scripts\python.exe" -X utf8 -m baba5.diag stt_compare
echo.
echo Lab 5 poora. Ye window band kar sakte ho.
pause
