"""Private HTTP projection for the deterministic Local Inbox."""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from src.core.types import ToolCall
from src.memory.repositories.inbox import InboxSchemaUnavailableError
from src.services.inbox import (
    MAX_INBOX_CONTENT_CHARS,
    MAX_INBOX_ITEMS_PER_PAGE,
    MAX_INBOX_OFFSET,
    MAX_INBOX_TITLE_CHARS,
    InboxInputType,
    InboxService,
    InboxState,
)

StageInboxAction = Callable[[ToolCall, str | None], Awaitable[tuple[str, list[dict[str, Any]]]]]


class InboxSchemaStatusResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int
    target_version: int
    ready: bool
    migration_required: bool
    error_code: str | None


class InboxItemResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    input_type: InboxInputType
    content: str
    state: InboxState
    created_at: str
    updated_at: str
    reviewed_at: str | None
    converted_at: str | None
    archived_at: str | None
    conversion_type: Literal["todo", "note", "project_link"] | None
    target_id: int | None
    suggested_conversion: Literal["todo", "note", "project_link"] | None


class InboxPageResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[InboxItemResponse]
    has_more: bool
    limit: int
    offset: int


class _InboxActionBase(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CaptureInboxAction(_InboxActionBase):
    action: Literal["capture_inbox_item"]
    input_type: InboxInputType
    content: str = Field(min_length=1, max_length=MAX_INBOX_CONTENT_CHARS)


class ReviewInboxAction(_InboxActionBase):
    action: Literal["review_inbox_item"]
    item_id: int = Field(ge=1)


class ArchiveInboxAction(_InboxActionBase):
    action: Literal["archive_inbox_item"]
    item_id: int = Field(ge=1)


class ConvertInboxTodoAction(_InboxActionBase):
    action: Literal["convert_inbox_to_todo"]
    item_id: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=MAX_INBOX_TITLE_CHARS)
    due_at: str | None = Field(default=None, max_length=64)


class ConvertInboxNoteAction(_InboxActionBase):
    action: Literal["convert_inbox_to_note"]
    item_id: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=MAX_INBOX_TITLE_CHARS)


class LinkInboxProjectAction(_InboxActionBase):
    action: Literal["link_inbox_to_project"]
    item_id: int = Field(ge=1)
    project_id: int = Field(ge=1)


InboxActionRequest = Annotated[
    CaptureInboxAction
    | ReviewInboxAction
    | ArchiveInboxAction
    | ConvertInboxTodoAction
    | ConvertInboxNoteAction
    | LinkInboxProjectAction,
    Field(discriminator="action"),
]


class InboxActionProposalResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str
    pending_approval: dict[str, Any]


def _existing_item(service: InboxService, item_id: int) -> dict[str, Any]:
    item = service.get(item_id)
    if item is None:
        raise ValueError("inbox_item_not_found")
    return item


def _build_tool_call(service: InboxService, body: InboxActionRequest) -> ToolCall:
    if isinstance(body, CaptureInboxAction):
        arguments: dict[str, Any] = service.normalize_capture(
            input_type=body.input_type,
            content=body.content,
        )
    else:
        item = _existing_item(service, body.item_id)
        arguments = {"item_id": item["id"], "content": item["content"]}
        if isinstance(body, ReviewInboxAction):
            if item["state"] != InboxState.NEW.value:
                raise ValueError("inbox_transition_invalid")
        elif isinstance(body, ArchiveInboxAction):
            if item["state"] not in {InboxState.NEW.value, InboxState.REVIEWED.value}:
                raise ValueError("inbox_transition_invalid")
        elif isinstance(body, ConvertInboxTodoAction):
            if item["state"] != InboxState.REVIEWED.value:
                raise ValueError("inbox_transition_invalid")
            arguments.update(
                {
                    "title": service.normalize_title(body.title),
                    "description": service.todo_description(item["id"], item["content"]),
                }
            )
            if body.due_at is not None:
                arguments["due_at"] = body.due_at
        elif isinstance(body, ConvertInboxNoteAction):
            if item["state"] != InboxState.REVIEWED.value:
                raise ValueError("inbox_transition_invalid")
            arguments["title"] = service.normalize_title(body.title)
        elif isinstance(body, LinkInboxProjectAction):
            if item["state"] != InboxState.REVIEWED.value:
                raise ValueError("inbox_transition_invalid")
            project = service.project_for_link(body.project_id)
            arguments.update({"project_id": project["id"], "project_title": project["title"]})
    return ToolCall(
        id=f"inbox-action-{uuid.uuid4().hex}",
        name=body.action,
        arguments=arguments,
    )


def create_inbox_router(
    *,
    get_service: Callable[[], InboxService],
    stage_action: StageInboxAction,
    verify_inbox_access: Callable[..., None],
    allow_action: Callable[[str], bool],
) -> APIRouter:
    router = APIRouter(
        prefix="/inbox",
        tags=["inbox"],
        dependencies=[Depends(verify_inbox_access)],
    )

    @router.get("/schema-status", response_model=InboxSchemaStatusResponse)
    def schema_status() -> InboxSchemaStatusResponse:
        value = get_service().schema_status()
        return InboxSchemaStatusResponse(
            version=value.version,
            target_version=value.target_version,
            ready=value.ready,
            migration_required=value.migration_required,
            error_code=value.error_code,
        )

    @router.get("", response_model=InboxPageResponse)
    def list_items(
        state: InboxState | None = None,
        limit: int = Query(default=25, ge=1, le=MAX_INBOX_ITEMS_PER_PAGE),
        offset: int = Query(default=0, ge=0, le=MAX_INBOX_OFFSET),
    ) -> InboxPageResponse:
        try:
            return InboxPageResponse(**get_service().list(state=state, limit=limit, offset=offset))
        except InboxSchemaUnavailableError:
            raise HTTPException(
                status_code=409, detail="Local Inbox schema chưa được migrate."
            ) from None

    @router.get("/{item_id}", response_model=InboxItemResponse)
    def get_item(item_id: int) -> InboxItemResponse:
        try:
            item = get_service().get(item_id)
        except (InboxSchemaUnavailableError, ValueError):
            raise HTTPException(status_code=409, detail="Local Inbox chưa sẵn sàng.") from None
        if item is None:
            raise HTTPException(status_code=404, detail="Inbox item không tồn tại.")
        return InboxItemResponse(**item)

    @router.post("/actions", response_model=InboxActionProposalResponse)
    async def propose_action(
        body: InboxActionRequest,
        x_session_id: str | None = Header(default=None),
    ) -> InboxActionProposalResponse:
        if not allow_action(body.action):
            raise HTTPException(status_code=422, detail="Inbox action không được phép.")
        try:
            service = get_service()
            if not service.schema_status().ready:
                raise InboxSchemaUnavailableError("inbox_schema_not_ready")
            tool_call = _build_tool_call(service, body)
            session_id, approvals = await stage_action(tool_call, x_session_id)
        except InboxSchemaUnavailableError:
            raise HTTPException(
                status_code=409, detail="Local Inbox schema chưa được migrate."
            ) from None
        except ValueError as error:
            detail = (
                "Hãy xử lý hành động đang chờ trước khi tạo đề xuất mới."
                if str(error) == "pending_approval_exists"
                else "Inbox action không hợp lệ hoặc dữ liệu đã thay đổi."
            )
            raise HTTPException(status_code=409, detail=detail) from None
        if len(approvals) != 1:
            raise HTTPException(status_code=409, detail="Không thể tạo exact Inbox preview.")
        return InboxActionProposalResponse(
            session_id=session_id,
            pending_approval=approvals[0],
        )

    return router


__all__ = [
    "InboxActionProposalResponse",
    "InboxItemResponse",
    "InboxPageResponse",
    "InboxSchemaStatusResponse",
    "create_inbox_router",
]
