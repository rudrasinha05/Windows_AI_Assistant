# SILVI — My Windows AI Assistant

**SILVI** (`v6.0.0`) is a voice-first, multi-agent Windows 11 desktop AI assistant built with Python, PySide6, Gemini Live, local Whisper/Kokoro/Ollama fallbacks, and permission-gated Windows Computer Use.

## Quick Start (Windows)

- **Normal Launch (Tray + Ambient HUD + Command Center):**
  ```bat
  start_silvi.bat
  ```
- **Debug Console Launch (Console logs + GUI):**
  ```bat
  start_silvi_debug.bat
  ```
- **CLI / Self-Test:**
  ```bat
  set PYTHONPATH=src
  .\BABA_V5\.venv\Scripts\python.exe -m silvi --selftest
  ```

Both batch launchers resolve `PYTHONPATH=src` and prefer `BABA_V5\.venv\Scripts\pythonw.exe` (or `python.exe` for debug), falling back to system `pythonw`/`python`.

## Architecture Overview

SILVI is organized under `src/silvi/` as a modular, event-driven desktop runtime:

- **Core (`silvi.core`)**: Centralized configuration (`config.py`, `SILVI_HOME` defaulting to `~/SILVI-Assistant`), thread-safe `EventBus` (`events.py`), redacting logging & model builders (`runtime.py`), and genuine Win32/NVML `TelemetrySampler` (`telemetry.py`).
- **Voice (`silvi.voice`)**: Real-time Gemini Live speech-to-speech (`realtime/gemini_live.py`), Silero VAD + echo-guard `Gate`, `WakeWordDetector` (`wakeword/detector.py`), and local `faster-whisper` STT / `kokoro-onnx` TTS providers.
- **Desktop UI (`silvi.desktop`)**:
  - `hud/ambient_hud.py`: Top-center translucent `AmbientHud` capsule (276×50) and `SilviOrb` visualizer that never steals window focus.
  - `dashboard/command_center.py`: `SilviCommandCenter` (11-tab futuristic Windows 11 Fluent dashboard + AI Focus Mode).
  - `visualizations/theme.py`: Dark telemetry design tokens (`#070B14` ink, `#35D7FF` cyan accent) and QSS styling.
  - `computer_use/operator.py`: Win32 + `SendInput` + PIL `DesktopOperator`.
  - `hotkeys.py`: Global Win32 `RegisterHotKey` listener (`Ctrl+Alt+M` mute, `Ctrl+Alt+Space` push-to-talk).
- **Orchestration & State (`silvi.agents`, `silvi.projects`, `silvi.memory`)**: SQLite-backed (`~/SILVI-Assistant/silvi.db`) `TaskSupervisor` with capability-based `AgentRouter` (`gemini`, `ollama`, `hermes`, `claude`, `codex`), `ProjectManager` (generic by default, `ago_enabled=False`), and project-isolated `MemoryStore`.
- **Tools & Integrations (`silvi.tools`, `silvi.integrations`)**: `SkillsRegistry`, local Windows actions/intents, and bounded `MCPManager` with Windows DPAPI token storage.

## Security Notes

- **No Hardcoded Secrets**: `get_gemini_api_key()` reads from `GEMINI_API_KEY`/`GOOGLE_API_KEY`, Windows Credential Manager (`keyring`), or user-local `gemini_key.txt` (gitignored).
- **Log & Audit Redaction**: `redact_secrets()` strips API keys, tokens, and passwords from rotating logs (`~/SILVI-Assistant/logs/silvi.log`) and audit logs (`audit.jsonl`).
- **Least-Privilege Computer Use**: `PermissionManager` enforces `READ_ONLY`, `CONTROLLED_INTERACTION`, and `SENSITIVE` tiers, blocking protected windows (e.g., Windows Security, UAC, password managers) and dangerous shell patterns (`rm -rf`, `del /f`, `format`, `reg delete`, force-push).
- **DPAPI MCP Secrets**: OAuth tokens for MCP servers are encrypted per-user with Windows DPAPI (`win32crypt.CryptUnprotectData`), with no plaintext fallback.
- **Gitignore Hygiene**: `.gitignore` excludes `gemini_key.txt`, `*.dpapi`, `*.db`, `mcp_secrets/`, `.venv/`, `logs/`, `e2e_logs/`, and `backups/`.

## Documentation

See [`docs/`](docs/) for architecture, UI design system, security review, integration contracts, user guide, and QA reports.
