# SILVI Architecture

## High-Level Topology

SILVI (`src/silvi/`) separates real-time voice I/O, non-blocking Qt desktop UI, durable SQLite orchestration, and permission-gated OS automation behind a thread-safe `EventBus` (`silvi.core.events.BUS`).

```
+-----------------------------------------------------------------------+
|                        SilviApp (desktop/app.py)                      |
|  - Single-instance QLocalServer ('silvi-desktop-v6')                  |
|  - System Tray + Global Hotkeys (Ctrl+Alt+M)                          |
+-------------------+-------------------------------+-------------------+
                    | Qt Signals (Thread-safe)      |
                    v                               v
+-----------------------------------+   +-------------------------------+
|   AmbientHud & SilviOrb (HUD)     |   |   SilviCommandCenter (11 tabs)|
|   Top-center, no-focus capsule    |   |   Home, AI Focus, Chat, ...   |
+-------------------+---------------+   +---------------+---------------+
                    |                                   |
                    +---------------+-------------------+
                                    | EventBus (BUS)
                                    v
+-----------------------------------------------------------------------+
|                     Core Runtime & Persistence                        |
|  - config.py (SILVI_HOME, DEFAULTS v8, GRAPHICS_PROFILES, UI_MODES)   |
|  - telemetry.py (Win32 GetSystemTimes, GlobalMemoryStatusEx, NVML)    |
|  - silvi.db: ProjectManager | TaskSupervisor | MemoryStore            |
+-------------------+-------------------------------+-------------------+
                    |                               |
                    v                               v
+-----------------------------------+   +-------------------------------+
|   Voice Pipeline (silvi.voice)    |   |   Security & OS Automation    |
|   - LiveSilvi (gemini-3.8-live)   |   |   - PermissionManager + Audit |
|   - Gate (Silero VAD + EchoGuard) |   |   - DesktopOperator (Win32)   |
|   - WakeWordDetector              |   |   - MCPManager (DPAPI)        |
|   - STT (Whisper) / TTS (Kokoro)  |   |   - AgentRouter (5 agents)    |
+-----------------------------------+   +-------------------------------+
```

## Module Breakdown (`src/silvi/`)

| Package | Key Modules | Responsibility |
| :--- | :--- | :--- |
| `silvi.core` | `config.py`, `events.py`, `runtime.py`, `telemetry.py` | Config persistence, `EventBus`, redacting logging, local model factories, real CPU/RAM/GPU telemetry |
| `silvi.voice` | `realtime/gemini_live.py`, `wakeword/detector.py`, `audio/capture.py`, `providers/stt_whisper.py`, `providers/tts_kokoro.py` | Gemini Live speech-to-speech, VAD gate, wake-word matching, offline STT/TTS |
| `silvi.desktop` | `hud/ambient_hud.py`, `dashboard/command_center.py`, `visualizations/theme.py`, `computer_use/operator.py`, `hotkeys.py`, `app.py` | Translucent HUD, 11-tab Command Center, Fluent theme, Win32 automation, global hotkeys, tray/app lifecycle |
| `silvi.agents` | `supervisor.py`, `claude_brain.py`, `ollama_brain.py` | Durable SQLite `TaskSupervisor`, capability-based `AgentRouter`, Claude & Ollama adapters |
| `silvi.projects` | `manager.py` | SQLite `ProjectManager` with optional `ago_enabled` gate |
| `silvi.memory` | `store.py` | Project-isolated `MemoryStore` (`preference`, `fact`, `project_knowledge`, `task_history`, `context`) |
| `silvi.tools` | `skills.py`, `actions.py`, `intents.py`, `winchat.py` | `SkillsRegistry` (7 built-in skills), local OS actions, intent routing |
| `silvi.integrations` | `mcp_client.py`, `mcp_setup.py`, `connections.py` | Bounded HTTP MCP client with Windows DPAPI `SecretStore` |
| `silvi.security` | `permissions.py`, `secrets.py` | 3-tier `PermissionManager`, JSONL audit log, `redact_secrets()`, `get_gemini_api_key()` |

## Data & State Storage

- **Runtime Home**: `%USERPROFILE%\SILVI-Assistant` (overridable via `SILVI_HOME`), with legacy model fallback to `%USERPROFILE%\BABA-Assistant\models`.
- **SQLite Database**: `silvi.db` stores `projects`, `app_state`, `tasks`, and `memories` tables using thread-local connections guarded by `RLock`.
- **Logs**: Rotating log at `logs/silvi.log` (2 MB × 3) and permission audit trail at `logs/audit.jsonl`.
