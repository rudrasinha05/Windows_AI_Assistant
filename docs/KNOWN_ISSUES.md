# Known Issues

Grounded in `tests/` execution and source inspection:

1. **Remaining Legacy `BABA`/`बाबा` Branding in Migrated Modules** (`test_branding_security.py` failure):
   - Legacy strings remain in:
     - `src/silvi/agents/claude_brain.py` (system prompt & docstring)
     - `src/silvi/agents/ollama_brain.py` (system prompt & Hindi greeting)
     - `src/silvi/integrations/connections.py`, `mcp_client.py`, `mcp_setup.py` (UI/OAuth labels)
     - `src/silvi/tools/intents.py` (wake/sleep phrases)
     - `src/silvi/voice/audio/capture.py` (docstring)
     - `src/silvi/voice/realtime/gemini_live.py` (comments / `Documents\BABA` string)
   - `src/silvi/desktop/hotkeys.py` also uses logger/thread name `'baba'` / `'baba-hotkeys'`.

2. **`--selftest` Requires Writable `SILVI_HOME` Outside Sandbox** (`test_silvi_e2e.py` failure):
   - When `SILVI_HOME` is unset inside a restricted sandbox, `DB_PATH` defaults to `%USERPROFILE%\SILVI-Assistant\silvi.db`, failing `db_init` with `[WinError 5] Access is denied`. Setting `SILVI_HOME` to a writable directory or running unsandboxed resolves this.

3. **SQLite `ResourceWarning: unclosed database`**:
   - `ProjectManager`, `TaskSupervisor`, and `MemoryStore` use `with self._connect() as conn:`, which commits transactions but does not explicitly call `conn.close()`, emitting `ResourceWarning` under `unittest`.

4. **Notepad Process Left Running in E2E Warning**:
   - `test_notepad_open_type_inspect_close` emits `ResourceWarning: subprocess ... is still running` on teardown.
