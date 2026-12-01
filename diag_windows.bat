@echo off
cd /d "%~dp0"
echo BABA V5 - diagnosis (result: diag_result.txt)
rem purane atke hue BABA self-test/console process band karo (sirf BABA ke)
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'baba5\.(selftest|__main__)|-m baba5( |$)' } | ForEach-Object { Write-Host ('band kiya: ' + $_.ProcessId); Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
".venv\Scripts\python.exe" -X utf8 -m baba5.diag %*
echo.
echo Diagnosis poora. Ye window band kar sakte ho.
pause
