"""Exact local semantic lane for existing long-term-memory embeddings."""

from __future__ import annotations

import math
from typing import Protocol

from src.core.knowledge_search import (
    MAX_KNOWLEDGE_EXCERPT_CHARS,
    MAX_KNOWLEDGE_TITLE_CHARS,
    KnowledgeMatchType,
    KnowledgeSearchItem,
    KnowledgeSource,
    clean_knowledge_text,
    knowledge_source_label,
)
from src.llm.embeddings import EmbeddingProvider
from src.llm.resilience import RetryPolicy
from src.memory.long_term import LongTermMemory, MemoryEntry
from src.memory.store import DataStore

LOCAL_EMBEDDING_REQUEST_TIMEOUT_SECONDS = 12.0
LOCAL_EMBEDDING_MODEL = "nomic-embed-text"
LOCAL_EMBEDDING_BASE_URL = "http://127.0.0.1:11434/v1"


class SemanticMemorySearch(Protocol):
    model_id: str
    base_url: str

    async def search(self, query: str, limit: int) -> list[MemoryEntry]: ...


class LocalSemanticMemorySearch:
    """Embed one query and compare only with vectors already in memory."""

    model_id = LOCAL_EMBEDDING_MODEL
    base_url = LOCAL_EMBEDDING_BASE_URL

    def __init__(self, store: DataStore) -> None:
        provider = EmbeddingProvider(
            api_key="ollama",
            model=self.model_id,
            base_url=self.base_url,
            retry_policy=RetryPolicy(
                request_timeout_seconds=LOCAL_EMBEDDING_REQUEST_TIMEOUT_SECONDS,
                max_retries=0,
                base_delay_seconds=0,
                max_delay_seconds=0,
            ),
        )
        self._memory = LongTermMemory(store, provider)

    async def search(self, query: str, limit: int) -> list[MemoryEntry]:
        return await self._memory.search(query, limit=limit)


def semantic_memory_item(item: MemoryEntry) -> KnowledgeSearchItem:
    score = item.score if math.isfinite(item.score) else 0.0
    return KnowledgeSearchItem(
        source=KnowledgeSource.LONG_TERM_MEMORY,
        source_label=knowledge_source_label(KnowledgeSource.LONG_TERM_MEMORY),
        match_type=KnowledgeMatchType.SEMANTIC,
        title=clean_knowledge_text(
            item.category or "general",
            limit=MAX_KNOWLEDGE_TITLE_CHARS,
        ),
        excerpt=clean_knowledge_text(
            item.content,
            limit=MAX_KNOWLEDGE_EXCERPT_CHARS,
        ),
        reference=f"memory:{item.id}",
        score=max(-1.0, min(1.0, score)),
    )


__all__ = [
    "LOCAL_EMBEDDING_BASE_URL",
    "LOCAL_EMBEDDING_MODEL",
    "LocalSemanticMemorySearch",
    "SemanticMemorySearch",
    "semantic_memory_item",
]
