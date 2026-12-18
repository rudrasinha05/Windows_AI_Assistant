"""Durable SQLite Task Supervisor & Capability-Based Multi-Agent Router."""
from __future__ import annotations
from contextlib import contextmanager
from dataclasses import dataclass, asdict
from enum import Enum
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import threading
import time
from typing import Any, Iterator
import uuid

from ..core.config import DB_PATH
from ..core.events import BUS


class TaskState(str, Enum):
    PENDING = "PENDING"
    PLANNING = "PLANNING"
    RUNNING = "RUNNING"
    VERIFYING = "VERIFYING"
    COMPLETED = "COMPLETED"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"
    PAUSED = "PAUSED"
    CANCELLED = "CANCELLED"
    NEEDS_APPROVAL = "NEEDS_APPROVAL"


@dataclass
class AgentCapability:
    name: str
    available: bool
    strengths: tuple[str, ...]
    cost_tier: str  # free | low | medium | high


class AgentRouter:
    """Discovers available AI/coding agents and routes tasks by capability, not hard-coded roles."""

    def discover(self) -> list[AgentCapability]:
        return [
            AgentCapability("gemini", True, ("voice", "multimodal", "reasoning", "fast"), "low"),
            AgentCapability("ollama", True, ("local", "offline", "privacy", "fast"), "free"),
            AgentCapability("hermes", shutil.which("hermes") is not None or (Path.home() / "AppData/Local/hermes/bin/hermes.exe").is_file(), ("terminal", "browser", "files", "github"), "low"),
            AgentCapability("claude", shutil.which("claude") is not None, ("coding", "architecture", "review", "refactor"), "medium"),
            AgentCapability("codex", shutil.which("codex") is not None, ("coding", "tests", "debugging", "cli"), "medium"),
        ]

    @staticmethod
    def _cli_path(name: str) -> str | None:
        found = shutil.which(name)
        if found:
            return found
        if name == "hermes":
            candidate = Path.home() / "AppData/Local/hermes/bin/hermes.exe"
            if candidate.is_file():
                return str(candidate)
        return None

    def probe_providers(self, ollama_url: str = "http://127.0.0.1:11434/api/tags", timeout: float = 0.5) -> dict[str, dict]:
        """Check REAL availability of each provider (no hardcoded True). Never raises."""
        results: dict[str, dict] = {}
        # Gemini: API key present (value never returned)
        try:
            from ..security.secrets import get_gemini_api_key
            has_key = get_gemini_api_key() is not None
            results["gemini"] = {"available": has_key, "detail": "API key configured" if has_key else "No Gemini API key found"}
        except Exception as exc:  # pragma: no cover - defensive
            results["gemini"] = {"available": False, "detail": f"Key lookup failed: {type(exc).__name__}"}
        # Ollama: quick local HTTP check
        try:
            import urllib.request
            with urllib.request.urlopen(ollama_url, timeout=timeout) as resp:
                ok = 200 <= resp.status < 300
                models: list[str] = []
                if ok:
                    try:
                        data = json.loads(resp.read().decode("utf-8", errors="ignore") or "{}")
                        models = [m.get("name", "") for m in data.get("models", []) if isinstance(m, dict)]
                    except Exception:
                        models = []
            results["ollama"] = {"available": ok, "detail": f"{len(models)} model(s) installed" if ok else f"HTTP {resp.status}", "models": models}
        except Exception as exc:
            close = getattr(exc, "close", None)  # HTTPError holds an open response; close it to avoid ResourceWarning
            if callable(close):
                try:
                    close()
                except Exception:
                    pass
            results["ollama"] = {"available": False, "detail": f"Not reachable ({type(exc).__name__})", "models": []}
        # CLI agents
        for name in ("hermes", "claude", "codex"):
            path = self._cli_path(name)
            results[name] = {"available": path is not None, "detail": path or f"{name} CLI not found on PATH"}
        return results

    def select(self, required_capabilities: tuple[str, ...]) -> AgentCapability:
        agents = [a for a in self.discover() if a.available]
        if not agents:
            return AgentCapability("ollama", False, ("local",), "free")
        best = max(agents, key=lambda a: sum(1 for c in required_capabilities if c in a.strengths))
        return best


@dataclass
class DurableTask:
    id: str
    project_id: str
    title: str
    goal: str
    state: TaskState
    assigned_agent: str
    depends_on: list[str]
    checkpoint: str = ""
    evidence: str = ""
    error: str = ""
    retries: int = 0
    max_retries: int = 3
    requires_approval: bool = False
    created_at: float = 0.0
    updated_at: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["state"] = self.state.value
        return d


class TaskSupervisor:
    """Persistent SQLite task engine with deduplication, checkpoints, pause/resume, and crash recovery."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or DB_PATH
        self._lock = threading.RLock()
        self.router = AgentRouter()
        self._init_db()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """Open a connection that commits on success, rolls back on error, and is ALWAYS closed."""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    def probe_providers(self) -> dict[str, dict]:
        """Real availability of Gemini/Ollama/Hermes/Claude/Codex (delegates to the router)."""
        return self.router.probe_providers()

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS tasks (
                    id TEXT PRIMARY KEY,
                    dedup_key TEXT,
                    project_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    goal TEXT NOT NULL,
                    state TEXT NOT NULL,
                    assigned_agent TEXT NOT NULL,
                    depends_on_json TEXT DEFAULT '[]',
                    checkpoint TEXT DEFAULT '',
                    evidence TEXT DEFAULT '',
                    error TEXT DEFAULT '',
                    retries INTEGER DEFAULT 0,
                    max_retries INTEGER DEFAULT 3,
                    requires_approval INTEGER DEFAULT 0,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                )
                """
            )
            conn.commit()

    def submit(
        self,
        project_id: str,
        title: str,
        goal: str,
        required_capabilities: tuple[str, ...] = ("coding",),
        depends_on: list[str] | None = None,
        requires_approval: bool = False,
    ) -> DurableTask:
        dedup_key = hashlib.sha256(f"{project_id}:{title}:{goal}".encode("utf-8")).hexdigest()[:24]
        with self._lock, self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM tasks WHERE dedup_key=? AND state NOT IN ('COMPLETED','CANCELLED','FAILED')",
                (dedup_key,),
            ).fetchone()
            if existing:
                return self._row_to_task(existing)
            agent = self.router.select(required_capabilities).name
            task_id = f"job-{uuid.uuid4().hex[:8]}"
            now = time.time()
            initial_state = TaskState.NEEDS_APPROVAL if requires_approval else TaskState.PENDING
            conn.execute(
                """
                INSERT INTO tasks (id, dedup_key, project_id, title, goal, state, assigned_agent,
                    depends_on_json, requires_approval, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    task_id,
                    dedup_key,
                    project_id,
                    title,
                    goal,
                    initial_state.value,
                    agent,
                    json.dumps(depends_on or []),
                    1 if requires_approval else 0,
                    now,
                    now,
                ),
            )
            conn.commit()
        task = self.get(task_id)
        assert task is not None
        BUS.emit("task_updated", task=task.to_dict())
        return task

    def get(self, task_id: str) -> DurableTask | None:
        with self._lock, self._connect() as conn:
            r = conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        return self._row_to_task(r) if r else None

    def list_tasks(self, project_id: str | None = None) -> list[DurableTask]:
        with self._lock, self._connect() as conn:
            if project_id:
                rows = conn.execute("SELECT * FROM tasks WHERE project_id=? ORDER BY created_at DESC", (project_id,)).fetchall()
            else:
                rows = conn.execute("SELECT * FROM tasks ORDER BY created_at DESC").fetchall()
        return [self._row_to_task(r) for r in rows]

    def transition(
        self,
        task_id: str,
        new_state: TaskState,
        checkpoint: str | None = None,
        evidence: str | None = None,
        error: str | None = None,
    ) -> DurableTask | None:
        task = self.get(task_id)
        if task is None:
            return None
        retries = task.retries + (1 if new_state == TaskState.FAILED else 0)
        if new_state == TaskState.FAILED and retries >= task.max_retries:
            new_state = TaskState.BLOCKED
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                UPDATE tasks SET state=?, checkpoint=?, evidence=?, error=?, retries=?, updated_at=? WHERE id=?
                """,
                (
                    new_state.value,
                    checkpoint if checkpoint is not None else task.checkpoint,
                    evidence if evidence is not None else task.evidence,
                    error if error is not None else task.error,
                    retries,
                    time.time(),
                    task_id,
                ),
            )
            conn.commit()
        updated = self.get(task_id)
        if updated:
            BUS.emit("task_updated", task=updated.to_dict())
        return updated

    def recover_interrupted(self) -> int:
        """On restart, move any mid-flight RUNNING/VERIFYING tasks to PAUSED so irreversible actions are not blindly re-run."""
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "UPDATE tasks SET state=?, updated_at=? WHERE state IN (?, ?)",
                (TaskState.PAUSED.value, time.time(), TaskState.RUNNING.value, TaskState.VERIFYING.value),
            )
            conn.commit()
            return cur.rowcount

    @staticmethod
    def _row_to_task(r: sqlite3.Row) -> DurableTask:
        return DurableTask(
            id=r["id"],
            project_id=r["project_id"],
            title=r["title"],
            goal=r["goal"],
            state=TaskState(r["state"]),
            assigned_agent=r["assigned_agent"],
            depends_on=json.loads(r["depends_on_json"] or "[]"),
            checkpoint=r["checkpoint"] or "",
            evidence=r["evidence"] or "",
            error=r["error"] or "",
            retries=r["retries"],
            max_retries=r["max_retries"],
            requires_approval=bool(r["requires_approval"]),
            created_at=r["created_at"],
            updated_at=r["updated_at"],
        )
