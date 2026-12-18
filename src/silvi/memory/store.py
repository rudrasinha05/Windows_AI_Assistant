"""User-controlled persistent Semantic Memory with project isolation."""
from __future__ import annotations
from contextlib import contextmanager
from dataclasses import dataclass, asdict
import json
from pathlib import Path
import sqlite3
import threading
import time
from typing import Any, Iterator
import uuid

from ..core.config import DB_PATH


MEMORY_CATEGORIES = ("preference", "fact", "project_knowledge", "task_history", "context")


@dataclass
class MemoryItem:
    id: str
    category: str
    project_id: str
    content: str
    verified: bool
    created_at: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class MemoryStore:
    """SQLite-backed memory with category & project isolation, search, export, and deletion."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or DB_PATH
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
                CREATE TABLE IF NOT EXISTS memories (
                    id TEXT PRIMARY KEY,
                    category TEXT NOT NULL,
                    project_id TEXT DEFAULT '',
                    content TEXT NOT NULL,
                    verified INTEGER DEFAULT 0,
                    created_at REAL NOT NULL
                )
                """
            )
            conn.commit()

    def add(self, content: str, category: str = "fact", project_id: str = "", verified: bool = False) -> MemoryItem:
        if category not in MEMORY_CATEGORIES:
            category = "fact"
        mid = f"mem-{uuid.uuid4().hex[:8]}"
        now = time.time()
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO memories (id, category, project_id, content, verified, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (mid, category, project_id, content.strip(), 1 if verified else 0, now),
            )
            conn.commit()
        return MemoryItem(id=mid, category=category, project_id=project_id, content=content.strip(), verified=verified, created_at=now)

    def search(self, query: str = "", project_id: str | None = None, category: str | None = None, limit: int = 50) -> list[MemoryItem]:
        clauses = ["1=1"]
        params: list[Any] = []
        if project_id is not None:
            clauses.append("project_id = ?")
            params.append(project_id)
        if category:
            clauses.append("category = ?")
            params.append(category)
        if query:
            clauses.append("LOWER(content) LIKE ?")
            params.append(f"%{query.lower()}%")
        sql = f"SELECT * FROM memories WHERE {' AND '.join(clauses)} ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        with self._lock, self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [
            MemoryItem(
                id=r["id"],
                category=r["category"],
                project_id=r["project_id"],
                content=r["content"],
                verified=bool(r["verified"]),
                created_at=r["created_at"],
            )
            for r in rows
        ]

    def delete(self, memory_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM memories WHERE id=?", (memory_id,))
            conn.commit()
            return cur.rowcount > 0

    def export_json(self, out_path: Path, project_id: str | None = None) -> Path:
        items = [m.to_dict() for m in self.search(project_id=project_id, limit=5000)]
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")
        return out_path

    def import_legacy_markdown(self, legacy_path: Path | None = None) -> int:
        """One-time safe import of non-empty facts from legacy BABA-Assistant/memory.md."""
        from ..core.config import LEGACY_HOME
        src = legacy_path or (LEGACY_HOME / "memory.md")
        if not src.is_file():
            return 0
        existing = {m.content for m in self.search(limit=5000)}
        added = 0
        for raw in src.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw.strip().lstrip("-* ").strip()
            if not line or line.startswith("#") or line in existing:
                continue
            self.add(line, category="fact", verified=True)
            existing.add(line)
            added += 1
        return added
