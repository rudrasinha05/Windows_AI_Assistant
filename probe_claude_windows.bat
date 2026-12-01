@echo off
cd /d "%~dp0"
set OUT=%~dp0probe_claude.txt
echo probe %date% %time% > "%OUT%"
where claude >> "%OUT%" 2>&1
where codex >> "%OUT%" 2>&1
call claude --version >> "%OUT%" 2>&1
call claude --help >> "%OUT%" 2>&1
echo ===== stream test %time% >> "%OUT%"
echo Reply in Hindi Devanagari in one short sentence: who are you? | call claude -p --output-format stream-json --verbose --include-partial-messages --model sonnet --max-turns 2 >> "%OUT%" 2>&1
echo ===== done %time% >> "%OUT%"
