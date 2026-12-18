# Integration Contracts

## 1. EventBus (`silvi.core.events.BUS`)

- `BUS.subscribe(topic: str, handler: Callable[[SilviEvent], None]) -> Callable[[], None]` (`"*"` for wildcard)
- `BUS.emit(topic: str, **payload) -> SilviEvent` (thread-safe, bounded 200-event history)
- `BUS.recent(topic: str | None = None, limit: int = 50) -> list[SilviEvent]`

## 2. Voice <-> Desktop Qt Bridge

- `AmbientHud`:
  - Inputs: `set_voice_state(state)`, `set_jobs_active(count)`, `push_level(float)` (0.0–1.0)
  - Signals: `mic_clicked()`, `body_clicked()`
- `SilviCommandCenter`:
  - Signals: `send_text_requested(str)`, `toggle_mute_requested()`, `restart_voice_requested()`, `settings_changed(dict)`
- `LiveSilvi` (`silvi.voice.realtime.gemini_live`):
  - Model: `gemini-3.8-live`, 16 kHz input / 24 kHz output, 512-sample (32 ms) frames.
  - Tools exposed via `tool_declarations()`: `open_app`, `open_website`, `play_youtube`, `open_folder`, `set_volume`, `media_control`, `take_screenshot`, `lock_screen`, `close_app`, `desktop_action`, `write_document`, `compose_email`, `whatsapp_draft`, `web_lookup`, `hermes_task`, `mic_off`, `project_status`, `project_control`, `remember`, plus dynamic MCP declarations (`mcp_declarations()`).

## 3. SQLite Persistence (`~/SILVI-Assistant/silvi.db`)

- `ProjectManager`: `projects(id, name, root_dir, git_remote, status, adapter, permissions_json, created_at, updated_at)` and `app_state(key, value)`.
- `TaskSupervisor`: `tasks(id, dedup_key, project_id, title, goal, state, assigned_agent, depends_on_json, checkpoint, evidence, error, retries, max_retries, requires_approval, created_at, updated_at)`.
- `MemoryStore`: `memories(id, category, project_id, content, verified, created_at)`.

## 4. Security & Secrets (`silvi.security`)

- `get_gemini_api_key() -> str | None`: checks `GEMINI_API_KEY`, `GOOGLE_API_KEY`, `keyring("silvi", "gemini_api_key")`, `HOME/gemini_key.txt`, `LEGACY_HOME/gemini_key.txt`.
- `PermissionManager.check(action, level: PermissionLevel, target="", context=None) -> PermissionDecision`
- `MCPManager` (`silvi.integrations.mcp_client`): local config only (`DEFAULT_SERVERS` includes `zomato` HTTP OAuth), DPAPI `SecretStore` in `HOME/mcp_secrets/<sha256>.bin`.

## 5. Telemetry (`TelemetrySampler`)

- `snapshot(voice_latency_ms=None)` returns `{cpu_percent, memory: {percent, used_gb, total_gb, avail_gb}, gpu: {name, util_percent, vram_used_mb, vram_total_mb, temp_c} | None, voice_latency_ms}`.
