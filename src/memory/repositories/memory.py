"""Long-term memory persistence."""

from __future__ import annotations

import json
from typing import Any

from src.memory.repositories.base import Repository, inserted_id, utcnow


class MemoryRepository(Repository):
    def insert(
        self, content: str, category: str = "general", embedding: list[float] | None = None
    ) -> int:
        with self._connect() as conn:
            cursor = conn.execute(
                "INSERT INTO memories (content, category, embedding, created_at) VALUES (?, ?, ?, ?)",
                (content, category, json.dumps(embedding) if embedding else None, utcnow()),
            )
            return inserted_id(cursor)

    def list_all(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, content, category, embedding, created_at FROM memories ORDER BY id DESC"
            ).fetchall()
            return [dict(row) for row in rows]

    def delete(self, memory_id: int) -> bool:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
            return cursor.rowcount == 1
