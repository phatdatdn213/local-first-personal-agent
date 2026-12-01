"""Private HTTP projection for Activity History and deterministic reviews."""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from src.core.types import ToolCall
from src.memory.repositories.activity import ActivitySchemaUnavailableError
from src.services.activity_history import (
    MAX_REFLECTION_CHARS,
    ActivityHistoryService,
    FocusEndStatus,
    ReviewPeriod,
)

StageActivityAction = Callable[
    [ToolCall, str | None],
    Awaitable[tuple[str, list[dict[str, Any]]]],
]


class ActivitySchemaStatusResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int
    target_version: int
    ready: bool
    migration_required: bool
    history_started_at: str | None
    legacy_browser_history_imported: Literal[False]
    error_code: str | None


class RecordFocusAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["record_focus_session"]
    session_id: str = Field(min_length=1, max_length=128)
    local_date: str = Field(min_length=10, max_length=10)
    timezone: str = Field(min_length=1, max_length=64)
    todo_id: int | None = Field(default=None, ge=1)
    project_id: int | None = Field(default=None, ge=1)
    started_at: str = Field(min_length=1, max_length=64)
    ended_at: str = Field(min_length=1, max_length=64)
    duration_seconds: int = Field(ge=0, le=10_800)
    end_status: FocusEndStatus
    reflection: str = Field(default="", max_length=MAX_REFLECTION_CHARS)


class SetDailyTargetAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["set_daily_focus_target"]
    local_date: str = Field(min_length=10, max_length=10)
    timezone: str = Field(min_length=1, max_length=64)
    target_sessions: int = Field(ge=1, le=24)


class ClearDailyTargetAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["clear_daily_focus_target"]
    local_date: str = Field(min_length=10, max_length=10)
    timezone: str = Field(min_length=1, max_length=64)


ActivityActionRequest = Annotated[
    RecordFocusAction | SetDailyTargetAction | ClearDailyTargetAction,
    Field(discriminator="action"),
]


class ActivityActionProposalResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str
    pending_approval: dict[str, Any]


def _focus_tool_call(service: ActivityHistoryService, body: RecordFocusAction) -> ToolCall:
    values = service.validate_new_focus(
        session_id=body.session_id,
        local_date=body.local_date,
        timezone_name=body.timezone,
        todo_id=body.todo_id,
        project_id=body.project_id,
        started_at=body.started_at,
        ended_at=body.ended_at,
        duration_seconds=body.duration_seconds,
        end_status=body.end_status,
        reflection=body.reflection,
    )
    arguments = {
        key: values[key]
        for key in (
            "session_id",
            "local_date",
            "todo_id",
            "project_id",
            "started_at",
            "ended_at",
            "duration_seconds",
            "end_status",
            "reflection",
        )
        if values[key] is not None
    }
    arguments["timezone_name"] = values["timezone"]
    return ToolCall(
        id=f"activity-action-{uuid.uuid4().hex}",
        name=body.action,
        arguments=arguments,
    )


def _target_tool_call(
    service: ActivityHistoryService, body: SetDailyTargetAction | ClearDailyTargetAction
) -> ToolCall:
    if isinstance(body, ClearDailyTargetAction):
        return ToolCall(
            id=f"activity-action-{uuid.uuid4().hex}",
            name=body.action,
            arguments=service.prepare_clear_daily_target(
                local_date=body.local_date, timezone_name=body.timezone
            ),
        )
    values = service.normalize_daily_target(
        local_date=body.local_date,
        timezone_name=body.timezone,
        target_sessions=body.target_sessions,
    )
    return ToolCall(
        id=f"activity-action-{uuid.uuid4().hex}",
        name=body.action,
        arguments={
            "local_date": values["local_date"],
            "timezone_name": values["timezone"],
            "target_sessions": values["target_sessions"],
        },
    )


def create_activity_history_router(
    *,
    get_service: Callable[[], ActivityHistoryService],
    stage_action: StageActivityAction,
    verify_activity_access: Callable[..., None],
) -> APIRouter:
    router = APIRouter(
        prefix="/activity-history",
        tags=["activity-history"],
        dependencies=[Depends(verify_activity_access)],
    )

    @router.get("/schema-status", response_model=ActivitySchemaStatusResponse)
    def schema_status() -> ActivitySchemaStatusResponse:
        value = get_service().schema_status()
        return ActivitySchemaStatusResponse(
            version=value.version,
            target_version=value.target_version,
            ready=value.ready,
            migration_required=value.migration_required,
            history_started_at=value.history_started_at,
            legacy_browser_history_imported=False,
            error_code=value.error_code,
        )

    @router.get("/review")
    def get_review(
        period: ReviewPeriod = ReviewPeriod.DAILY,
        anchor_date: str = Query(min_length=10, max_length=10),
        timezone: str = Query(min_length=1, max_length=64),
        focus_session_id: str | None = Query(default=None, min_length=1, max_length=128),
    ) -> dict[str, Any]:
        try:
            service = get_service()
            report = service.review(
                period=period,
                anchor_date=anchor_date,
                timezone_name=timezone,
            )
            if focus_session_id is not None:
                report["focus_session_recorded"] = service.focus_is_recorded(focus_session_id)
            return report
        except (ActivitySchemaUnavailableError, RuntimeError):
            raise HTTPException(
                status_code=409,
                detail="Activity History schema chưa được migrate.",
            ) from None
        except ValueError:
            raise HTTPException(status_code=422, detail="Tham số báo cáo không hợp lệ.") from None

    @router.post("/actions", response_model=ActivityActionProposalResponse)
    async def propose_activity_action(
        body: ActivityActionRequest,
        x_session_id: str | None = Header(default=None),
    ) -> ActivityActionProposalResponse:
        try:
            service = get_service()
            if not service.schema_status().ready:
                raise ActivitySchemaUnavailableError("activity_schema_not_ready")
            tool_call = (
                _focus_tool_call(service, body)
                if isinstance(body, RecordFocusAction)
                else _target_tool_call(service, body)
            )
            session_id, approvals = await stage_action(tool_call, x_session_id)
        except ActivitySchemaUnavailableError:
            raise HTTPException(
                status_code=409,
                detail="Activity History schema chưa được migrate.",
            ) from None
        except ValueError as error:
            detail = {
                "pending_approval_exists": "Hãy xử lý hành động đang chờ trước khi tạo đề xuất mới.",
                "daily_target_not_recorded": "Ngày đã chọn chưa có mục tiêu tập trung.",
                "focus_session_duplicate": "Phiên tập trung này đã được lưu.",
            }.get(str(error), "Activity History proposal không hợp lệ hoặc đã tồn tại.")
            raise HTTPException(status_code=409, detail=detail) from None
        if len(approvals) != 1:
            raise HTTPException(status_code=409, detail="Không thể tạo exact Activity preview.")
        return ActivityActionProposalResponse(
            session_id=session_id,
            pending_approval=approvals[0],
        )

    return router


__all__ = [
    "ActivityActionProposalResponse",
    "ActivitySchemaStatusResponse",
    "create_activity_history_router",
]
