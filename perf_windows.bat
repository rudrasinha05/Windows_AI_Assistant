@echo off
rem BABA kitna CPU/RAM le rahi hai (10 second ka average) -> perf_result.txt
cd /d "%~dp0"
powershell -NoProfile -Command "$a = Get-Process python*,pythonw* -ErrorAction SilentlyContinue | Select Id,CPU; Start-Sleep 10; $b = Get-Process python*,pythonw* -ErrorAction SilentlyContinue; $n=[Environment]::ProcessorCount; $b | ForEach-Object { $p=$_; $o=$a | Where-Object Id -eq $p.Id; $cpu= if($o){ [math]::Round((($p.CPU-$o.CPU)/10)/$n*100,1) } else {'?'}; '{0} pid {1}: CPU {2}%%  RAM {3} MB  cmd: {4}' -f $p.ProcessName,$p.Id,$cpu,[math]::Round($p.WorkingSet64/1MB),(Get-CimInstance Win32_Process -Filter ('ProcessId='+$p.Id)).CommandLine } | Out-File -Encoding utf8 perf_result.txt"
