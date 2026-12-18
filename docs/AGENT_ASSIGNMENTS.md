# Agent Assignments & Multi-Agent Routing

## Runtime Agent Router (`silvi.agents.supervisor.AgentRouter`)

SILVI routes tasks by capability rather than hard-coded roles. `AgentRouter.discover()` probes local availability and scores agents against required capability tags:

| Agent | Discovery Check | Strengths | Cost Tier |
| :--- | :--- | :--- | :--- |
| `gemini` | Always available (cloud API) | `voice`, `multimodal`, `reasoning`, `fast` | `low` |
| `ollama` | Always registered (local HTTP `127.0.0.1:11434`) | `local`, `offline`, `privacy`, `fast` | `free` |
| `hermes` | `shutil.which("hermes")` or `%LOCALAPPDATA%\hermes\bin\hermes.exe` | `terminal`, `browser`, `files`, `github` | `low` |
| `claude` | `shutil.which("claude")` | `coding`, `architecture`, `review`, `refactor` | `medium` |
| `codex` | `shutil.which("codex")` | `coding`, `tests`, `debugging`, `cli` | `medium` |

## Task Lifecycle (`TaskSupervisor`)

Tasks are persisted in `silvi.db` (`tasks` table) with deduplication (`dedup_key` via SHA-256 of `project_id:title:goal` for non-terminal states), retry limits (`max_retries=3`), checkpoints, and crash recovery (`recover_interrupted()` transitions `RUNNING` tasks to `PAUSED` on startup).

Valid `TaskState` values:
`PENDING`, `PLANNING`, `RUNNING`, `VERIFYING`, `COMPLETED`, `BLOCKED`, `FAILED`, `PAUSED`, `CANCELLED`, `NEEDS_APPROVAL`.

## Build Swarm Ownership (v6.0 Migration)

- **desktop-app**: `src/silvi/desktop/app.py`, `src/silvi/__main__.py`
- **docs-writer**: `README.md`, `docs/*.md`
- **qa-verifier**: `tests/test_silvi_e2e.py`, `tests/test_branding_security.py`
