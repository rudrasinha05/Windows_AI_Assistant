@echo off
cd /d "%~dp0"
set OUT=%~dp0probe2_claude.txt
echo probe2 %date% %time% > "%OUT%"
echo ===== A restricted haiku %time% >> "%OUT%"
echo Reply in Hindi Devanagari in one short sentence: who are you? | claude -p --restricted --strict-mcp-config --tools "WebSearch" --model haiku --output-format stream-json --verbose --include-partial-messages >> "%OUT%" 2>&1
echo ===== B restricted sonnet %time% >> "%OUT%"
echo Reply in Hindi Devanagari in one short sentence: who are you? | claude -p --restricted --strict-mcp-config --tools "WebSearch" --model sonnet --output-format stream-json --verbose --include-partial-messages >> "%OUT%" 2>&1
echo ===== C websearch sonnet %time% >> "%OUT%"
echo Aaj Delhi ka mausam kaisa hai? Hindi Devanagari me ek line. | claude -p --restricted --strict-mcp-config --tools "WebSearch" --allowedTools "WebSearch" --model sonnet --output-format stream-json --verbose >> "%OUT%" 2>&1
echo ===== done %time% >> "%OUT%"
