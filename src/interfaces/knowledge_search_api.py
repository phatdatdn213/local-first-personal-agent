"""Private HTTP projection for bounded local knowledge search."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from src.core.search_request import MAX_QUERY_CHARS
from src.services.knowledge_search import (
    DEFAULT_KNOWLEDGE_RESULTS,
    MAX_KNOWLEDGE_RESULTS,
    KnowledgeLaneStatus,
    KnowledgeMatchType,
    KnowledgeSearchInputError,
    KnowledgeSearchMode,
    KnowledgeSearchService,
    KnowledgeSearchStatus,
    KnowledgeSource,
)


class KnowledgeSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=MAX_QUERY_CHARS)
    mode: KnowledgeSearchMode = KnowledgeSearchMode.LITERAL
    max_results: int = Field(
        default=DEFAULT_KNOWLEDGE_RESULTS,
        ge=1,
        le=MAX_KNOWLEDGE_RESULTS,
    )


class KnowledgeSearchItemResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: KnowledgeSource
    source_label: str
    match_type: KnowledgeMatchType
    title: str
    excerpt: str
    reference: str
    score: float | None = None


class KnowledgeLaneResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: KnowledgeLaneStatus
    result_count: int = Field(ge=0, le=MAX_KNOWLEDGE_RESULTS)
    error_code: str | None = None


class KnowledgeSearchResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: KnowledgeSearchMode
    status: KnowledgeSearchStatus
    items: list[KnowledgeSearchItemResponse]
    lanes: dict[str, KnowledgeLaneResponse]
    truncated: bool


def create_knowledge_search_router(
    *,
    get_service: Callable[[], KnowledgeSearchService],
    verify_knowledge_access: Callable[..., None],
) -> APIRouter:
    router = APIRouter(
        prefix="/knowledge-search",
        tags=["local-knowledge"],
        dependencies=[Depends(verify_knowledge_access)],
    )

    @router.post("", response_model=KnowledgeSearchResponse)
    async def search_knowledge(body: KnowledgeSearchRequest) -> KnowledgeSearchResponse:
        try:
            result = await get_service().search(
                body.query,
                mode=body.mode,
                max_results=body.max_results,
            )
        except KnowledgeSearchInputError:
            raise HTTPException(
                status_code=422,
                detail="Điều kiện tìm kiếm kiến thức không hợp lệ.",
            ) from None
        return KnowledgeSearchResponse(**result.to_mapping())

    return router


__all__ = [
    "KnowledgeLaneResponse",
    "KnowledgeSearchItemResponse",
    "KnowledgeSearchRequest",
    "KnowledgeSearchResponse",
    "create_knowledge_search_router",
]
