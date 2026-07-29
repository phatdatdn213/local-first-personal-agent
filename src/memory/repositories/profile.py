"""Personal profile persistence."""

from __future__ import annotations

import json
from typing import Any

from src.memory.repositories.base import Repository


class ProfileRepository(Repository):
    def get_all(self) -> dict[str, Any]:
        with self._connect() as conn:
            rows = conn.execute("SELECT key, value FROM profile").fetchall()
            if not rows:
                return {}
            return {row["key"]: json.loads(row["value"]) for row in rows}

    def set_field(self, key: str, value: Any) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO profile (key, value) VALUES (?, ?)",
                (key, json.dumps(value)),
            )
