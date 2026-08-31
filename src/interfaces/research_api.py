"""Private HTTP projection for the local research library."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from src.memory.store import DataStore
from src.services.research_library import ResearchLibraryService


class ResearchSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(default="", max_length=160)
    limit: int = Field(default=25, ge=1, le=50)
    offset: int = Field(default=0, ge=0, le=10_000)


class ResearchNoteSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    title: str
    tags: list[str]
    created_at: str
    updated_at: str


class ResearchNotePage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ResearchNoteSummary]
    has_more: bool


class ResearchNoteDetail(ResearchNoteSummary):
    content: str
    sources: list[str]


def create_research_router(
    *,
    get_store: Callable[[], DataStore],
    notes_dir: Path,
    verify_research_access: Callable[..., None],
) -> APIRouter:
    router = APIRouter(
        prefix="/research-notes",
        tags=["research-library"],
        dependencies=[Depends(verify_research_access)],
    )

    def service() -> ResearchLibraryService:
        return ResearchLibraryService(get_store(), notes_dir)

    @router.post("/search", response_model=ResearchNotePage)
    def search_research(body: ResearchSearchRequest) -> ResearchNotePage:
        try:
            return ResearchNotePage(**service().list(**body.model_dump()))
        except ValueError:
            raise HTTPException(
                status_code=422,
                detail="Điều kiện tìm kiếm nghiên cứu không hợp lệ.",
            ) from None

    @router.get("/{note_id}", response_model=ResearchNoteDetail)
    def get_research(note_id: int) -> ResearchNoteDetail:
        value = service().get(note_id)
        if value is None:
            raise HTTPException(
                status_code=404,
                detail="Không tìm thấy ghi chú nghiên cứu này.",
            )
        return ResearchNoteDetail(**value)

    return router


__all__ = [
    "ResearchNoteDetail",
    "ResearchNotePage",
    "ResearchNoteSummary",
    "ResearchSearchRequest",
    "create_research_router",
]
