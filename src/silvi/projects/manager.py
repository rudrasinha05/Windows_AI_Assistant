"""Generic SQLite-backed Project Manager for SILVI (AGO is completely optional)."""
from __future__ import annotations
from contextlib import contextmanager
from dataclasses import dataclass, asdict
import json
from pathlib import Path
import sqlite3
import threading
import time
from typing import Any, Iterator

from ..core.config import DB_PATH


@dataclass
class Project:
    id: str
    name: str
    root_dir: str
    git_remote: str = ""
    status: str = "active"  # active | paused | completed | archived
    adapter: str = "generic"  # generic | ago (only when explicitly enabled)
    permissions: dict[str, Any] | None = None
    created_at: float = 0.0
    updated_at: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ProjectManager:
    """Manages independent user projects without hard-coding AGO."""

    def __init__(self, db_path: Path | None = None, ago_enabled: bool = False) -> None:
        self.db_path = db_path or DB_PATH
        self.ago_enabled = ago_enabled
        self._lock = threading.RLock()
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

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS projects (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    root_dir TEXT NOT NULL,
                    git_remote TEXT DEFAULT '',
                    status TEXT DEFAULT 'active',
                    adapter TEXT DEFAULT 'generic',
                    permissions_json TEXT DEFAULT '{}',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS app_state (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def add_project(
        self,
        project_id: str,
        name: str,
        root_dir: str,
        git_remote: str = "",
        adapter: str = "generic",
        permissions: dict[str, Any] | None = None,
    ) -> Project:
        if adapter == "ago" and not self.ago_enabled:
            raise PermissionError("AGO adapter is disabled; enable ago_enabled in settings first.")
        now = time.time()
        perms = permissions or {"read": True, "write": False, "git_push": False}
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO projects (id, name, root_dir, git_remote, status, adapter, permissions_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, 'active', ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name=excluded.name,
                    root_dir=excluded.root_dir,
                    git_remote=excluded.git_remote,
                    adapter=excluded.adapter,
                    permissions_json=excluded.permissions_json,
                    updated_at=excluded.updated_at
                """,
                (project_id, name, root_dir, git_remote, adapter, json.dumps(perms), now, now),
            )
            conn.commit()
        return self.get_project(project_id)  # type: ignore[return-value]

    def list_projects(self) -> list[Project]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM projects ORDER BY updated_at DESC").fetchall()
        out = []
        for r in rows:
            if r["adapter"] == "ago" and not self.ago_enabled:
                continue
            out.append(self._row_to_project(r))
        return out

    def get_project(self, project_id: str) -> Project | None:
        with self._lock, self._connect() as conn:
            r = conn.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
        return self._row_to_project(r) if r else None

    def set_active_project(self, project_id: str) -> bool:
        if self.get_project(project_id) is None:
            return False
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO app_state (key, value) VALUES ('active_project', ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (project_id,),
            )
            conn.commit()
        return True

    def get_active_project(self) -> Project | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT value FROM app_state WHERE key='active_project'").fetchone()
        if row:
            proj = self.get_project(row["value"])
            if proj:
                return proj
        projs = self.list_projects()
        return projs[0] if projs else None

    def control(self, action: str, project_id: str | None = None) -> str:
        proj = self.get_project(project_id) if project_id else self.get_active_project()
        if proj is None:
            return "No active project is configured."
        act = action.strip().lower()
        new_status = "active" if act in ("continue", "resume", "start") else ("paused" if act == "pause" else "")
        if not new_status:
            return f"Unknown project control action: {action}"
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE projects SET status=?, updated_at=? WHERE id=?",
                (new_status, time.time(), proj.id),
            )
            conn.commit()
        return f"Project '{proj.name}' is now {new_status}."

    def spoken_summary(self) -> str:
        projs = self.list_projects()
        if not projs:
            return "Abhi koi project registered nahi hai. Command Center ke Projects tab se project add kar sakte hain."
        active = self.get_active_project()
        return f"Total {len(projs)} project(s). Active project: {active.name if active else 'None'} ({active.status if active else ''})."

    @staticmethod
    def _row_to_project(r: sqlite3.Row) -> Project:
        return Project(
            id=r["id"],
            name=r["name"],
            root_dir=r["root_dir"],
            git_remote=r["git_remote"] or "",
            status=r["status"] or "active",
            adapter=r["adapter"] or "generic",
            permissions=json.loads(r["permissions_json"] or "{}"),
            created_at=r["created_at"],
            updated_at=r["updated_at"],
        )
