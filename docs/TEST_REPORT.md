# Test Report

## Test Run Summary

Command executed in `C:\Users\rudra\BABA-JARVIS-Assistant`:
```powershell
$env:QT_QPA_PLATFORM='offscreen'; .\BABA_V5\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

- **Total Run**: 22 tests in 6.348s
- **Passed**: 20
- **Failed**: 2

## Results by Suite

| Suite | Outcome | Notes |
| :--- | :--- | :--- |
| `test_desktop_operator.py` | 5/5 PASS | Sensitive window block, dangerous command block, unapproved screenshot denial, file search, Notepad Win32 E2E |
| `test_wave2_voice_hud.py` | 7/7 PASS | `AmbientHud` auto-hide/reappear, external hide recovery, state mapping, `SilviOrb`, `WakeWordDetector`, `Gate` VAD/echo guard, AGO removed from live tools |
| `test_silvi_e2e.py` | 7/8 PASS, 1 FAIL | `ProjectManager`, `TaskSupervisor`, `MemoryStore`, `SkillsRegistry`, `TelemetrySampler`, `SilviCommandCenter` (all 11 tabs) PASS; `test_python_m_silvi_selftest_exits_zero` FAILED in sandbox (`[WinError 5] Access is denied: 'C:\\Users\\rudra\\SILVI-Assistant'` during `db_init`) |
| `test_branding_security.py` | 2/3 PASS, 1 FAIL | Gitignore & no-hardcoded-secrets PASS; `test_no_user_facing_legacy_baba_branding_in_silvi` FAILED (legacy `BABA`/`बाबा` strings remain in migrated `claude_brain.py`, `ollama_brain.py`, `connections.py`, `mcp_client.py`, `mcp_setup.py`, `intents.py`, `capture.py`, `gemini_live.py`) |
