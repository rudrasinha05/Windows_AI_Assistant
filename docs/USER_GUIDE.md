# SILVI User Guide

## Installation & Requirements

- **OS**: Windows 11 (x64)
- **Python**: `>=3.11` (pre-configured in `BABA_V5\.venv`)
- **Dependencies** (`pyproject.toml`): `PySide6-Essentials`, `google-genai`, `faster-whisper`, `kokoro-onnx`, `sounddevice`, `numpy`, `pystray`, `pillow`, `mcp`, `jsonschema`, `pywin32`, `onnxruntime`.

## Providing Your Gemini API Key (Optional for Standby Mode)

Set one of the following (never commit keys to git):
1. Environment variable: `GEMINI_API_KEY` or `GOOGLE_API_KEY`
2. Windows Credential Manager (`keyring` service `"silvi"`, username `"gemini_api_key"`)
3. Local file: `%USERPROFILE%\SILVI-Assistant\gemini_key.txt`

If no key is configured, SILVI starts cleanly in **Standby** mode so you can still use the Command Center, Projects, Memory, Telemetry, and Computer Use.

## Launching SILVI

- **Standard GUI (no console window)**: Double-click `start_silvi.bat`
- **Debug Console + GUI**: Run `start_silvi_debug.bat`
- **Self-Test**:
  ```bat
  set PYTHONPATH=src
  .\BABA_V5\.venv\Scripts\python.exe -m silvi --selftest
  ```

## Controls & Shortcuts

- **Mute / Unmute Mic**: `Ctrl+Alt+M` or click the mic icon on the top-center Ambient HUD.
- **Push-to-Talk**: `Ctrl+Alt+Space` (configurable in `settings.json`).
- **Wake Words**: `"Hey SILVI"`, `"OK SILVI"`, `"SILVI"`, `"सिल्वी"`, `"Uth jao"`.
- **System Tray Menu**: Open Command Center, AI Focus Mode, Mute/Unmute Mic, Restart Voice Session, Settings, Quit.
