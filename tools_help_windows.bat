@echo off
rem Read-only: save the help text of claude and codex -> tools_help.txt
cd /d "%~dp0"
(
echo ===== claude --help =====
call claude --help
echo ===== codex exec --help =====
call codex exec --help
echo ===== codex login status =====
call codex login status
echo ===== done =====
) > tools_help.txt 2>&1
