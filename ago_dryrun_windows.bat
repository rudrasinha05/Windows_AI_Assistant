@echo off
rem ago_loop dry run: reads the AGO checklist, changes nothing
cd /d "%~dp0"
".venv\Scripts\python.exe" -X utf8 -m baba5.ago_loop dry-run > ago_dryrun.txt 2>&1
".venv\Scripts\python.exe" -X utf8 -m baba5.ago_loop queue >> ago_dryrun.txt 2>&1
type ago_dryrun.txt
pause
