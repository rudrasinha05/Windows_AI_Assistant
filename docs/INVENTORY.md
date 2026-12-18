# Repository Inventory

Grounded inventory of `C:\Users\rudra\BABA-JARVIS-Assistant` after migrating `BABA_V5` into `src/silvi/`.

## Root Files & Launchers

- `pyproject.toml`: Package `silvi-assistant` (`v6.0.0`), Python `>=3.11`, entry point `silvi = "silvi.__main__:main"`.
- `start_silvi.bat`: Launches `pythonw.exe -m silvi` with `PYTHONPATH=src`.
- `start_silvi_debug.bat`: Launches `python.exe -m silvi --console` with `PYTHONPATH=src`.
- `.gitignore`: Excludes secrets (`gemini_key.txt`, `*.dpapi`, `*.key`, `.env*`, `mcp_secrets/`), DBs (`*.db`, `*.sqlite*`), logs (`logs/`, `e2e_logs/`), `backups/`, and `BABA_V5/.venv/`.
- `scripts/migrate_to_silvi_root.ps1`: Mirrors canonical SILVI files to `C:\Users\rudra\SILVI-Windows-AI-Assistant` excluding `BABA_V5`, `.venv`, logs, and caches.

## Source Package (`src/silvi/`)

- `src/silvi/__init__.py`, `__main__.py`
- `src/silvi/core/`: `__init__.py`, `config.py`, `events.py`, `runtime.py`, `telemetry.py`
- `src/silvi/desktop/`: `__init__.py`, `app.py`, `hotkeys.py`, `hud/ambient_hud.py`, `dashboard/command_center.py`, `visualizations/theme.py`, `computer_use/operator.py`, `notifications/__init__.py`, `tray/__init__.py`
- `src/silvi/voice/`: `__init__.py`, `audio/capture.py`, `providers/stt_whisper.py`, `providers/tts_kokoro.py`, `realtime/gemini_live.py`, `vad/__init__.py`, `wakeword/detector.py`
- `src/silvi/agents/`: `__init__.py`, `supervisor.py`, `claude_brain.py`, `ollama_brain.py`
- `src/silvi/projects/`: `__init__.py`, `manager.py`
- `src/silvi/memory/`: `__init__.py`, `store.py`
- `src/silvi/tools/`: `__init__.py`, `skills.py`, `actions.py`, `intents.py`, `winchat.py`
- `src/silvi/integrations/`: `__init__.py`, `mcp_client.py`, `mcp_setup.py`, `connections.py`
- `src/silvi/security/`: `__init__.py`, `permissions.py`, `secrets.py`
- `src/silvi/automation/__init__.py`, `src/silvi/diagnostics/__init__.py`

## Tests (`tests/`)

- `tests/test_desktop_operator.py`: Security & Win32 `DesktopOperator` unit + Notepad E2E tests.
- `tests/test_wave2_voice_hud.py`: `AmbientHud` auto-hide/reappear regression, `SilviOrb`, `WakeWordDetector`, `Gate` VAD/echo-guard, and `gemini_live` tool declaration tests.
- `tests/test_silvi_e2e.py`: Core managers, `SilviCommandCenter` offscreen UI, and `--selftest` subprocess tests.
- `tests/test_branding_security.py`: Branding scan (no user-facing `BABA`/`बाबा`) and secret/gitignore hygiene checks.

## Legacy & Backups

- `BABA_V5/`: Preserved legacy v5 workspace (including `.venv/` used as the active Python runtime).
- `backups/baba_v5_20261218/`: Pre-migration snapshot of `BABA_V5`.
