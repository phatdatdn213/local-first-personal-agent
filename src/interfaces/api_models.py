"""Stable HTTP request/response contracts shared by API routers."""

from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field
from src.core.types import DataClassification, SessionMode
from src.core.calendar_request import (
    MAX_LOCAL_CALENDAR_DESCRIPTION_CHARS,
    MAX_LOCAL_CALENDAR_LOCATION_CHARS,
    MAX_LOCAL_CALENDAR_TIMESTAMP_CHARS,
    MAX_LOCAL_CALENDAR_TITLE_CHARS,
)
from src.services.remote_todo_write import MAX_REMOTE_TODO_DESCRIPTION_CHARS
from src.services.notes import MAX_NOTE_SLUG_CHARS
from src.services.mentor_todo_proposals import MAX_MENTOR_TODO_PROPOSALS


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=20_000)
    session_mode: SessionMode = SessionMode.LOCAL_ASSISTANT


class WorkspaceReminderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: Literal["work_knowledge", "strategist_lab"]
    key: str = Field(pattern=r"^[0-9a-f]{64}$")
    day: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    time: str = Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")


class ChatResponse(BaseModel):
    response: str
    finished: bool
    pending_approvals: list[dict[str, Any]] = Field(default_factory=list)
    session_id: str
    session_mode: SessionMode
    effective_classification: DataClassification
    run_id: str
    trace_id: str


class ApprovalRequest(BaseModel):
    always_allow: bool = False


class TodoProposalRequest(BaseModel):
    # Preserve the public OpenAPI component identity shared with another Todo DTO.
    __module__ = "src.interfaces.api"

    model_config = ConfigDict(extra="forbid")

    action: Literal[
        "create_todo",
        "update_todo",
        "complete_todo",
        "archive_todo",
        "restore_todo",
    ] = "create_todo"
    todo_id: int | None = Field(default=None, ge=1)
    title: str = Field(default="", max_length=256)
    description: str = Field(default="", max_length=MAX_REMOTE_TODO_DESCRIPTION_CHARS)
    due_at: str | None = Field(default=None, max_length=64)
    daily: Literal["start", "stop"] | None = None
    repeat_interval: Literal["daily", "weekly", "monthly"] | None = None
    repeat_on: int | None = Field(default=None, strict=True, ge=1, le=31)
    repeat_rule_id: int | None = Field(default=None, strict=True, ge=1)


class TodoProposalResponse(BaseModel):
    session_id: str
    pending_approval: dict[str, Any]


class CalendarItemResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    title: str
    start_at: str
    end_at: str | None = None
    source: str
    all_day: bool = False


class CalendarLocalActionRequest(BaseModel):
    """Browser input only; destination and external-sync authority are omitted."""

    model_config = ConfigDict(extra="forbid")

    action: Literal[
        "create_local_calendar_event",
        "update_local_calendar_event",
        "delete_local_calendar_event",
    ]
    event_id: int | None = Field(default=None, ge=1)
    title: str | None = Field(default=None, max_length=MAX_LOCAL_CALENDAR_TITLE_CHARS)
    start_at: str | None = Field(default=None, max_length=MAX_LOCAL_CALENDAR_TIMESTAMP_CHARS)
    end_at: str | None = Field(
        default=None,
        max_length=MAX_LOCAL_CALENDAR_TIMESTAMP_CHARS,
    )
    description: str | None = Field(
        default=None,
        max_length=MAX_LOCAL_CALENDAR_DESCRIPTION_CHARS,
    )
    location: str | None = Field(default=None, max_length=MAX_LOCAL_CALENDAR_LOCATION_CHARS)


class CalendarActionProposalResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str
    pending_approval: dict[str, Any]


class NoteSummaryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    title: str
    slug: str
    tags: list[str]
    created_at: str
    updated_at: str


class NoteDetailResponse(NoteSummaryResponse):
    content: str


class KnowledgeProposalResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str
    pending_approval: dict[str, Any]


class NoteMetadataReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["review_metadata"]
    slug: str = Field(min_length=1, max_length=MAX_NOTE_SLUG_CHARS)
    fingerprint: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")


class ScheduledTaskResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    title: str
    run_at: str | None = None
    cron: str | None = None
    channel: str
    status: str
    created_at: str
    last_run_at: str | None = None


class MentorTodoSelectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage_id: str = Field(min_length=2, max_length=2, pattern=r"^p[1-8]$")
    activity_index: int = Field(ge=0, le=7)
    due_at: str | None = Field(default=None, max_length=64)


class MentorTodoProposalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    selections: list[MentorTodoSelectionRequest] = Field(
        min_length=1,
        max_length=MAX_MENTOR_TODO_PROPOSALS,
    )


class MentorTodoProposalResponse(BaseModel):
    session_id: str
    proposals: list[dict[str, Any]]
    pending_approvals: list[dict[str, Any]]
