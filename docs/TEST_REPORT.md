# Test Report

## Full Verification Suite

Command executed in `C:\Users\rudra\BABA-JARVIS-Assistant`:
```powershell
.\BABA_V5\.venv\Scripts\python.exe -W default -m unittest discover -s tests -v
```

- **Total Run**: 34 tests in 14.03s
- **Result**: **34 PASS, 0 FAIL, 0 UNVERIFIED**

| Suite | Outcome | Coverage |
| :--- | :--- | :--- |
| `tests/test_branding_security.py` | **3/3 PASS** | Zero legacy `BABA`/`बाबा` user-facing strings, zero hardcoded secrets, UTF-8 no-BOM clean, `.gitignore` verified |
| `tests/test_desktop_operator.py` | **5/5 PASS** | Sensitive window & dangerous command blocks, unapproved screenshot denial, file search, Notepad Win32 E2E |
| `tests/test_wave2_voice_hud.py` | **7/7 PASS** | `AmbientHud` auto-hide/reappear & external hide recovery, `SilviOrb`, `WakeWordDetector`, `Gate` VAD/echo guard, AGO removed from live tools |
| `tests/test_silvi_e2e.py` | **7/7 PASS** | `ProjectManager`, `TaskSupervisor`, `MemoryStore`, `SkillsRegistry`, `TelemetrySampler`, `SilviCommandCenter`, `--selftest` exit 0, 0 SQLite `ResourceWarning`s |
| `tests/test_screen_vision.py` | **9/9 PASS** | `LiveScreenCapturer` real `1920x1080` capture & 10 FPS streaming, `ActionOverlay` non-focus-stealing rect, `ScreenAnalyzer` cloud consent guard, `SilviCommandCenter` `screen` tab + `AgentConstellationWidget` + `Ctrl+K` |
| `tests/test_real_windows_checks.py` | **3/3 PASS** | Real Windows QPA render & screenshot (`AmbientHud` + `SilviCommandCenter` + `SilviOrb` + `Live Screen` + `AgentConstellationWidget`), `sounddevice` 19 audio devices (8 in / 11 out), `probe_providers()` (`hermes=True`, `claude=True`, `codex=True`) |
