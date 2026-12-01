@echo off
rem BABA ko band karo (console, tray/desktop, sab)
powershell -NoProfile -Command "$p = Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne $PID -and $_.Name -like 'python*' -and $_.CommandLine -match '-m baba5|baba_desktop\.pyw' }; if ($p) { $p | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }; Write-Host 'BABA band ho gayi.' } else { Write-Host 'BABA chal hi nahi rahi thi.' }"
timeout /t 3 >nul
