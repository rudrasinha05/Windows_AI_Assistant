@echo off
rem Read-only: which coding tools are on this laptop and are they logged in -> tools_probe.txt
cd /d "%~dp0"
(
echo === claude ===
where claude
call claude --version
echo === codex ===
where codex
call codex --version
echo === gh ===
where gh
gh auth status
echo === hermes ===
"%LOCALAPPDATA%\hermes\bin\hermes.exe" --version
echo === git ===
git --version
git -C "%USERPROFILE%\Projects\ago-" status --short --branch
git -C "%USERPROFILE%\Projects\ago-" log --oneline -1
echo === docker ===
docker --version
docker info --format "{{.ServerVersion}}"
echo === python / node ===
python --version
node --version
npm --version
echo === postgres ===
where psql
echo === done ===
) > tools_probe.txt 2>&1
