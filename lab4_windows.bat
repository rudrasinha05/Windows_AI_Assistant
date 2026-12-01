@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" -X utf8 -m baba5.diag tts_real
".venv\Scripts\python.exe" -X utf8 -m baba5.selftest --speak > selftest_result.txt 2>&1
type selftest_result.txt
echo.
echo Lab 4 poora. Ye window band kar sakte ho.
pause
