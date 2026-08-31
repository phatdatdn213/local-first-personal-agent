"""Read-only coordinator for explicit local knowledge-search lanes."""

from __future__ import annotations

import asyncio
from pathlib import Path

from src.core.knowledge_search import (
    DEFAULT_KNOWLEDGE_RESULTS,
    MAX_KNOWLEDGE_RESULTS,
    KnowledgeLaneResult,
    KnowledgeLaneStatus,
    KnowledgeMatchType,
    KnowledgeSearchInputError,
    KnowledgeSearchItem,
    KnowledgeSearchMode,
    KnowledgeSearchResult,
    KnowledgeSearchStatus,
    KnowledgeSource,
)
from src.core.search_request import MAX_QUERY_CHARS
from src.memory.store import DataStore
from src.services.knowledge_search_literal import (
    FileLiteralSearch,
    LiteralKnowledgeSearch,
)
from src.services.knowledge_search_semantic import (
    LOCAL_EMBEDDING_BASE_URL,
    LOCAL_EMBEDDING_MODEL,
    LocalSemanticMemorySearch,
    SemanticMemorySearch,
    semantic_memory_item,
)

LITERAL_TIMEOUT_SECONDS = 6.0
SEMANTIC_TIMEOUT_SECONDS = 15.0


class KnowledgeSearchService:
    """Coordinate bounded lanes without granting model or file content authority."""

    def __init__(
        self,
        store: DataStore,
        *,
        notes_dir: Path,
        allowed_roots: list[Path],
        semantic_search: SemanticMemorySearch | None = None,
        file_search: FileLiteralSearch | None = None,
        embedding_lock: asyncio.Lock | None = None,
    ) -> None:
        self._literal_search = LiteralKnowledgeSearch(
            store,
            notes_dir=notes_dir,
            allowed_roots=allowed_roots,
            file_search=file_search,
        )
        self._semantic_search = semantic_search or LocalSemanticMemorySearch(store)
        if (
            self._semantic_search.model_id != LOCAL_EMBEDDING_MODEL
            or self._semantic_search.base_url != LOCAL_EMBEDDING_BASE_URL
        ):
            raise ValueError("Semantic memory lane must use the exact local embedding provider.")
        self._embedding_lock = embedding_lock or asyncio.Lock()

    @property
    def local_model_lock(self) -> asyncio.Lock:
        """Shared composition lock for local embedding and inference consumers."""

        return self._embedding_lock

    async def search(
        self,
        query: str,
        *,
        mode: KnowledgeSearchMode | str = KnowledgeSearchMode.LITERAL,
        max_results: int = DEFAULT_KNOWLEDGE_RESULTS,
    ) -> KnowledgeSearchResult:
        normalized_query = self._validated_query(query)
        selected_mode = self._validated_mode(mode)
        if type(max_results) is not int or not 1 <= max_results <= MAX_KNOWLEDGE_RESULTS:
            raise KnowledgeSearchInputError("Giới hạn kết quả không hợp lệ.")

        literal_items: list[KnowledgeSearchItem] = []
        semantic_items: list[KnowledgeSearchItem] = []
        literal_lane = KnowledgeLaneResult(KnowledgeLaneStatus.NOT_REQUESTED, 0)
        semantic_lane = KnowledgeLaneResult(KnowledgeLaneStatus.NOT_REQUESTED, 0)
        truncated = False

        if selected_mode in {KnowledgeSearchMode.LITERAL, KnowledgeSearchMode.COMBINED}:
            try:
                async with asyncio.timeout(LITERAL_TIMEOUT_SECONDS):
                    literal_items, truncated = await self._literal_search.search(
                        normalized_query,
                        max_results=max_results,
                    )
                literal_lane = KnowledgeLaneResult(
                    KnowledgeLaneStatus.COMPLETED,
                    len(literal_items),
                )
            except TimeoutError:
                literal_lane = KnowledgeLaneResult(
                    KnowledgeLaneStatus.FAILED,
                    0,
                    "literal_search_timeout",
                )
            except Exception:
                literal_lane = KnowledgeLaneResult(
                    KnowledgeLaneStatus.FAILED,
                    0,
                    "literal_search_failed",
                )

        if selected_mode in {
            KnowledgeSearchMode.SEMANTIC_MEMORY,
            KnowledgeSearchMode.COMBINED,
        }:
            try:
                async with self._embedding_lock:
                    async with asyncio.timeout(SEMANTIC_TIMEOUT_SECONDS):
                        matches = await self._semantic_search.search(
                            normalized_query,
                            limit=max_results,
                        )
                semantic_items = [semantic_memory_item(item) for item in matches[:max_results]]
                semantic_lane = KnowledgeLaneResult(
                    KnowledgeLaneStatus.COMPLETED,
                    len(semantic_items),
                )
            except TimeoutError:
                semantic_lane = KnowledgeLaneResult(
                    KnowledgeLaneStatus.FAILED,
                    0,
                    "semantic_memory_timeout",
                )
            except Exception:
                semantic_lane = KnowledgeLaneResult(
                    KnowledgeLaneStatus.FAILED,
                    0,
                    "semantic_memory_failed",
                )

        items = (literal_items + semantic_items)[:max_results]
        truncated = truncated or len(literal_items) + len(semantic_items) > max_results
        return KnowledgeSearchResult(
            mode=selected_mode,
            status=self._overall_status(selected_mode, literal_lane, semantic_lane),
            items=tuple(items),
            lanes={
                "literal": literal_lane,
                "semantic_memory": semantic_lane,
            },
            truncated=truncated,
        )

    @staticmethod
    def _validated_query(query: object) -> str:
        if (
            not isinstance(query, str)
            or not query.strip()
            or len(query) > MAX_QUERY_CHARS
            or "\x00" in query
            or "\n" in query
            or "\r" in query
        ):
            raise KnowledgeSearchInputError("Truy vấn tìm kiếm không hợp lệ.")
        return query.strip()

    @staticmethod
    def _validated_mode(mode: KnowledgeSearchMode | str) -> KnowledgeSearchMode:
        try:
            return KnowledgeSearchMode(mode)
        except (TypeError, ValueError):
            raise KnowledgeSearchInputError("Chế độ tìm kiếm không hợp lệ.") from None

    @staticmethod
    def _overall_status(
        mode: KnowledgeSearchMode,
        literal: KnowledgeLaneResult,
        semantic: KnowledgeLaneResult,
    ) -> KnowledgeSearchStatus:
        requested = [literal] if mode is KnowledgeSearchMode.LITERAL else [semantic]
        if mode is KnowledgeSearchMode.COMBINED:
            requested = [literal, semantic]
        failures = sum(lane.status is KnowledgeLaneStatus.FAILED for lane in requested)
        if failures == len(requested):
            return KnowledgeSearchStatus.FAILED
        if failures:
            return KnowledgeSearchStatus.PARTIAL
        return KnowledgeSearchStatus.COMPLETED


__all__ = [
    "DEFAULT_KNOWLEDGE_RESULTS",
    "KnowledgeLaneResult",
    "KnowledgeLaneStatus",
    "KnowledgeMatchType",
    "KnowledgeSearchInputError",
    "KnowledgeSearchItem",
    "KnowledgeSearchMode",
    "KnowledgeSearchResult",
    "KnowledgeSearchService",
    "KnowledgeSearchStatus",
    "KnowledgeSource",
    "LOCAL_EMBEDDING_BASE_URL",
    "LOCAL_EMBEDDING_MODEL",
    "LocalSemanticMemorySearch",
    "MAX_KNOWLEDGE_RESULTS",
]
