# Feature Matrix

Status of features in SILVI v6.0.0 grounded in `src/silvi/`:

| Feature | Module | Status | Notes |
| :--- | :--- | :--- | :--- |
| Gemini Live Voice (Hindi/Hinglish/English) | `voice/realtime/gemini_live.py` | Implemented | `gemini-3.8-live`, 16kHz/24kHz, requires API key (falls back to `standby` if missing) |
| Silero VAD + Echo Guard Gate | `voice/realtime/gemini_live.py` | Implemented | Tested in `test_wave2_voice_hud.py` |
| Wake Word Detection | `voice/wakeword/detector.py` | Implemented | Built-in `SILVI`/`सिल्वी`/`uth jao` + custom phrases |
| Offline STT / TTS | `voice/providers/stt_whisper.py`, `tts_kokoro.py` | Implemented | `faster-whisper` (`small`) + `kokoro-onnx` (`kokoro-v1.0.onnx`) |
| Local Brain Fallback | `agents/ollama_brain.py`, `claude_brain.py` | Implemented | Ollama (`qwen2.5:3b` @ `127.0.0.1:11434`) & Claude CLI |
| Ambient HUD & SilviOrb | `desktop/hud/ambient_hud.py` | Implemented | Top-center capsule (276×50), auto-hide/reappear, no focus steal |
| Command Center (11 Tabs) + AI Focus | `desktop/dashboard/command_center.py` | Implemented | PySide6 dark Fluent telemetry dashboard |
| System Tray & Single Instance | `desktop/app.py` | Implemented | `QLocalServer('silvi-desktop-v6')`, tray icon + menu |
| Global Win32 Hotkeys | `desktop/hotkeys.py` | Implemented | `Ctrl+Alt+M` (mute), `Ctrl+Alt+Space` (PTT) |
| Windows Computer Use | `desktop/computer_use/operator.py` | Implemented | Win32 windows/controls, `SendInput` Unicode typing, PIL screenshot |
| Permission & Audit Guardrails | `security/permissions.py` | Implemented | 3 tiers, blocks sensitive windows & dangerous commands, `audit.jsonl` |
| Project Manager (Generic) | `projects/manager.py` | Implemented | SQLite-backed, `ago_enabled=False` by default |
| Multi-Agent Task Supervisor | `agents/supervisor.py` | Implemented | SQLite tasks, dedup, checkpoints, `recover_interrupted()` |
| Semantic Memory | `memory/store.py` | Implemented | Project-isolated search, delete, JSON export |
| Skills Registry | `tools/skills.py` | Implemented | 7 built-in skills with enable/disable & health summary |
| MCP Client (DPAPI) | `integrations/mcp_client.py` | Implemented | Bounded HTTP OAuth client, Windows DPAPI `SecretStore` |
| Real System Telemetry | `core/telemetry.py` | Implemented | Win32 CPU/RAM + optional `nvidia-smi` GPU metrics |
