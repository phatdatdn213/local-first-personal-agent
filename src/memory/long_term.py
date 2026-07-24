"""Long-term memory with vector search."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Any

from src.llm.embeddings import EmbeddingProvider
from src.memory.store import DataStore


@dataclass
class MemoryEntry:
    id: int
    content: str
    category: str
    score: float


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(x * x for x in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


class LongTermMemory:
    def __init__(self, store: DataStore, embeddings: EmbeddingProvider) -> None:
        self._store = store
        self._embeddings = embeddings

    async def save(self, content: str, category: str = "general") -> int:
        embedding = await self._embeddings.embed(content)
        return self._store.insert_memory(content, category, embedding)

    async def search(self, query: str, limit: int = 5) -> list[MemoryEntry]:
        query_embedding = await self._embeddings.embed(query)
        rows = self._store.get_all_memories()

        scored: list[MemoryEntry] = []
        for row in rows:
            raw = row.get("embedding")
            if not raw:
                continue
            embedding = json.loads(raw)
            score = _cosine_similarity(query_embedding, embedding)
            scored.append(
                MemoryEntry(
                    id=row["id"],
                    content=row["content"],
                    category=row["category"],
                    score=score,
                )
            )

        scored.sort(key=lambda m: m.score, reverse=True)
        return scored[:limit]

    def list_all(self) -> list[dict[str, Any]]:
        return self._store.get_all_memories()
