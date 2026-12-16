"""Private HTTP projection for the local research library."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from src.memory.store import DataStore
from src.services.research_library import ResearchLibraryService
from src.services.workspace_vaults import read_workspace_research_projections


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
    rd_lab_root: Path | None,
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
            query = body.query.strip().casefold()
            projected = [
                item
                for item in read_workspace_research_projections(rd_lab_root)
                if not query
                or query
                in " ".join(
                    [str(item.get("title", "")), *map(str, item.get("tags", []))]
                ).casefold()
            ]
            projected_summaries = [
                {key: item[key] for key in ("id", "title", "tags", "created_at", "updated_at")}
                for item in projected
            ]
            if body.offset < len(projected_summaries):
                projected_page = projected_summaries[body.offset : body.offset + body.limit]
                remaining = body.limit - len(projected_page)
                managed = service().list(query=body.query, limit=max(remaining, 1), offset=0)
                items = projected_page + (managed["items"][:remaining] if remaining else [])
                has_more = body.offset + len(projected_page) < len(projected_summaries) or bool(
                    managed["items"] if not remaining else managed["has_more"]
                )
            else:
                managed = service().list(
                    query=body.query,
                    limit=body.limit,
                    offset=body.offset - len(projected_summaries),
                )
                items = managed["items"]
                has_more = managed["has_more"]
            return ResearchNotePage(items=items, has_more=has_more)
        except ValueError:
            raise HTTPException(
                status_code=422,
                detail="Điều kiện tìm kiếm nghiên cứu không hợp lệ.",
            ) from None

    @router.get("/{note_id}", response_model=ResearchNoteDetail)
    def get_research(note_id: int) -> ResearchNoteDetail:
        value = next(
            (
                item
                for item in read_workspace_research_projections(rd_lab_root)
                if item["id"] == note_id
            ),
            None,
        )
        if value is None and note_id > 0:
            value = service().get(note_id)
        if value is None:
            raise HTTPException(
                status_code=404,
                detail="Không tìm thấy ghi chú nghiên cứu này.",
            )
        return ResearchNoteDetail(
            **{
                key: value[key]
                for key in (
                    "id",
                    "title",
                    "tags",
                    "created_at",
                    "updated_at",
                    "content",
                    "sources",
                )
            }
        )

    return router


__all__ = [
    "ResearchNoteDetail",
    "ResearchNotePage",
    "ResearchNoteSummary",
    "ResearchSearchRequest",
    "create_research_router",
]
