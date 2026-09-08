"""HTTP projection for bounded, read-only secretary tools."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from src.memory.repositories.project import ProjectSchemaUnavailableError
from src.services.secretary_read import SecretaryReadError, SecretaryReadService
from src.services.todos import TodoStatus


class SecretaryMemorySearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=500)
    limit: int = Field(default=10, ge=1, le=20)


def _safe_error(error: SecretaryReadError) -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={"message": "Secretary read không hợp lệ.", "error_code": str(error)},
    )


def create_secretary_router(
    *,
    get_service: Callable[[], SecretaryReadService],
    verify_access: Callable[..., None],
) -> APIRouter:
    router = APIRouter(
        prefix="/secretary",
        tags=["secretary"],
        dependencies=[Depends(verify_access)],
    )

    @router.get("/today")
    def get_today(
        date_value: date | None = Query(default=None, alias="date"),
        timezone: str = Query(default="Asia/Ho_Chi_Minh", min_length=1, max_length=64),
    ) -> dict[str, Any]:
        try:
            local_date = date_value or datetime.now(ZoneInfo(timezone)).date()
            return get_service().get_today(local_date=local_date, timezone_name=timezone)
        except (SecretaryReadError, ZoneInfoNotFoundError) as error:
            safe = (
                error
                if isinstance(error, SecretaryReadError)
                else SecretaryReadError("secretary_timezone_invalid")
            )
            raise _safe_error(safe) from None

    @router.post("/memory/search")
    def search_memory(body: SecretaryMemorySearchRequest) -> dict[str, Any]:
        try:
            return get_service().search_memory(body.query, limit=body.limit)
        except SecretaryReadError as error:
            raise _safe_error(error) from None

    @router.get("/projects/{project_id}")
    def get_project_context(
        project_id: int,
        item_limit: int = Query(default=25, ge=1, le=50),
    ) -> dict[str, Any]:
        try:
            result = get_service().get_project_context(project_id, item_limit=item_limit)
        except ProjectSchemaUnavailableError:
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "Project context chưa sẵn sàng.",
                    "error_code": "secretary_project_schema_unavailable",
                },
            ) from None
        except SecretaryReadError as error:
            raise _safe_error(error) from None
        if result is None:
            raise HTTPException(
                status_code=404,
                detail={
                    "message": "Project context không tồn tại.",
                    "error_code": "secretary_project_not_found",
                },
            )
        return result

    @router.get("/todos")
    def get_todos(
        status: TodoStatus = TodoStatus.ACTIVE,
        limit: int = Query(default=25, ge=1, le=50),
        offset: int = Query(default=0, ge=0, le=10_000),
    ) -> dict[str, Any]:
        try:
            return get_service().get_todos(status=status, limit=limit, offset=offset)
        except SecretaryReadError as error:
            raise _safe_error(error) from None

    @router.get("/notes/{slug}")
    def get_note(slug: str) -> dict[str, Any]:
        try:
            result = get_service().get_note(slug)
        except (OSError, RuntimeError):
            result = None
        if result is None:
            raise HTTPException(
                status_code=404,
                detail={
                    "message": "Note không tồn tại hoặc không đọc được an toàn.",
                    "error_code": "secretary_note_not_found",
                },
            )
        return result

    @router.get("/work-results")
    async def get_work_results(
        state: Literal["completed", "failed", "needs_review"] | None = None,
        limit: int = Query(default=10, ge=1, le=20),
        offset: int = Query(default=0, ge=0, le=10_000),
    ) -> dict[str, Any]:
        try:
            return await get_service().get_recent_work_results(
                state=state,
                limit=limit,
                offset=offset,
            )
        except SecretaryReadError as error:
            raise _safe_error(error) from None

    @router.get("/suggestions")
    async def get_suggestions(
        date_value: date | None = Query(default=None, alias="date"),
        timezone: str = Query(default="Asia/Ho_Chi_Minh", min_length=1, max_length=64),
    ) -> dict[str, Any]:
        try:
            local_date = date_value or datetime.now(ZoneInfo(timezone)).date()
            return await get_service().get_suggestions(
                local_date=local_date,
                timezone_name=timezone,
            )
        except (SecretaryReadError, ZoneInfoNotFoundError) as error:
            safe = (
                error
                if isinstance(error, SecretaryReadError)
                else SecretaryReadError("secretary_timezone_invalid")
            )
            raise _safe_error(safe) from None

    return router


__all__ = ["SecretaryMemorySearchRequest", "create_secretary_router"]
