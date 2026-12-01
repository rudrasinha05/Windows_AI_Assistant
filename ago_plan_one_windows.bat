@echo off
rem One READ-ONLY planning call on the next AGO item (uses a little Claude/Codex limit; changes nothing)
cd /d "%~dp0"
".venv\Scripts\python.exe" -X utf8 -m baba5.ago_loop plan-one > ago_plan_one.txt 2>&1
type ago_plan_one.txt
pause
