# Four-Folder Consolidation & Migration Report

## Audited Source Folders (`C:\Users\rudra\`)
1. `BABA-AI-Lab` (actual folder; `BABA-AI Lab` with space not present): 2 files (`opencode.json`, `.opencode\skills\bdr-development\SKILL.md`) — historical opencode config only, no Python source.
2. `BABA-Assistant`: 88 inspected files (runtime data: `gemini_key.txt`, `mcp_secrets/`, `memory.md`, `desktop_settings.json`, `models/`, `logs/`, `ago_loop_logs/`). Zero `.py` source code.
3. `BABA-Desktop-Assistant`: 1 inspected non-excluded file (`settings.json`) + `data\baba.sqlite`. Zero `.py` source code.
4. `BABA-JARVIS-Assistant`: 217 inspected files — authoritative source (`src/silvi/`, `tests/`, `docs/`, plus legacy `BABA_V5/`).

## SHA-256 Audit Summary
- Report directory: `C:\Users\rudra\SILVI_Consolidation_Report_20261219_001006`
- Inspected files: **306** | Exact duplicate entries: **38** | Same-path conflicts: **2** (`settings.json` in `BABA-Desktop-Assistant` vs `BABA-JARVIS-Assistant`) | Unique candidates in other folders: **88** (all runtime/model/log artifacts, no unique Python modules).

## Unique Capabilities Retained & Integrated into `src/silvi/`
- `src/silvi/voice/providers/models.py`: Migrated from `BABA_V5/baba5/models.py` (Kokoro + Whisper model downloader, rebranded to SILVI).
- `src/silvi/memory/store.py`: Added `import_legacy_markdown()` to safely import facts from `BABA-Assistant/memory.md` without copying or deleting legacy files.
- `src/silvi/core/config.py` & `src/silvi/security/secrets.py`: Preserve read-only fallback to `BABA-Assistant/models/` and `BABA-Assistant/gemini_key.txt`.
- Unified launchers (`start_silvi.bat`, `start_silvi_debug.bat`) resolve `.venv` cleanly from both `C:\Users\rudra\SILVI-Windows-AI-Assistant` and `C:\Users\rudra\BABA-JARVIS-Assistant`.

## Canonical Destination & Rollback
- Canonical root: `C:\Users\rudra\SILVI-Windows-AI-Assistant`
- Originals & backups preserved untouched in `C:\Users\rudra\BABA-JARVIS-Assistant\BABA_V5`, `backups\baba_v5_20261218`, and all four original folders.
