"""Private HTTP projection for Projects & Goals MVP."""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from src.core.context_exchange import ContextDataClass
from src.core.types import ToolCall
from src.memory.repositories.project import ProjectSchemaUnavailableError
from src.services.projects import (
    DEFAULT_PROJECT_DETAIL_ITEMS,
    MAX_MILESTONE_TITLE_CHARS,
    MAX_PROJECT_DESCRIPTION_CHARS,
    MAX_PROJECT_DETAIL_ITEMS,
    MAX_PROJECT_GOAL_CHARS,
    MAX_PROJECT_OFFSET,
    MAX_PROJECT_TITLE_CHARS,
    MAX_PROJECTS_PER_PAGE,
    MilestoneStatus,
    ProjectService,
    ProjectStatus,
)

StageProjectAction = Callable[
    [ToolCall, str | None],
    Awaitable[tuple[str, list[dict[str, Any]]]],
]


class ProjectProgressResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    todo_completed: int = Field(ge=0)
    todo_total: int = Field(ge=0)
    milestone_completed: int = Field(ge=0)
    milestone_total: int = Field(ge=0)


class ProjectSummaryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    title: str
    goal: str
    description: str
    status: ProjectStatus
    due_at: str | None
    created_at: str
    updated_at: str
    completed_at: str | None
    archived_at: str | None
    data_class: ContextDataClass
    progress: ProjectProgressResponse


class ProjectListItemResponse(BaseModel):
    """Minimum fields needed by the Projects collection view."""

    model_config = ConfigDict(extra="forbid")

    id: int
    title: str
    goal: str
    status: ProjectStatus
    due_at: str | None
    updated_at: str
    data_class: ContextDataClass
    progress: ProjectProgressResponse


class ProjectMilestoneResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    project_id: int
    title: str
    sequence: int
    due_at: str | None
    status: MilestoneStatus
    todo_completed: int = Field(ge=0)
    todo_total: int = Field(ge=0)


class ProjectTodoResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    title: str
    due_at: str | None
    completed: bool
    milestone_id: int | None
    linked_at: str
    milestone_title: str | None
    milestone_sequence: int | None


class ProjectVaultReport(BaseModel):
    title: str
    day: str
    group: str
    content: str


class ProjectDetailResponse(ProjectSummaryResponse):
    vault_reports: list[ProjectVaultReport] = Field(default_factory=list)
    milestones: list[ProjectMilestoneResponse]
    milestone_limit: int = Field(ge=1, le=MAX_PROJECT_DETAIL_ITEMS)
    milestone_offset: int = Field(ge=0, le=MAX_PROJECT_OFFSET)
    milestones_has_more: bool
    todos: list[ProjectTodoResponse]
    todo_limit: int = Field(ge=1, le=MAX_PROJECT_DETAIL_ITEMS)
    todo_offset: int = Field(ge=0, le=MAX_PROJECT_OFFSET)
    todos_has_more: bool


class ProjectPageResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ProjectListItemResponse]
    has_more: bool
    limit: int
    offset: int


class ProjectSchemaStatusResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int
    target_version: int
    ready: bool
    migration_required: bool
    error_code: str | None


class _ProjectActionBase(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CreateProjectAction(_ProjectActionBase):
    action: Literal["create_project"]
    title: str = Field(min_length=1, max_length=MAX_PROJECT_TITLE_CHARS)
    goal: str = Field(min_length=1, max_length=MAX_PROJECT_GOAL_CHARS)
    description: str = Field(default="", max_length=MAX_PROJECT_DESCRIPTION_CHARS)
    due_at: str | None = Field(default=None, max_length=64)
    data_class: ContextDataClass = ContextDataClass.LOCAL_ONLY


class UpdateProjectAction(_ProjectActionBase):
    action: Literal["update_project"]
    project_id: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=MAX_PROJECT_TITLE_CHARS)
    goal: str = Field(min_length=1, max_length=MAX_PROJECT_GOAL_CHARS)
    description: str = Field(default="", max_length=MAX_PROJECT_DESCRIPTION_CHARS)
    due_at: str | None = Field(default=None, max_length=64)


class ChangeProjectStatusAction(_ProjectActionBase):
    action: Literal["change_project_status"]
    project_id: int = Field(ge=1)
    target_status: ProjectStatus


class ChangeProjectDataClassAction(_ProjectActionBase):
    action: Literal["change_project_data_class"]
    project_id: int = Field(ge=1)
    data_class: ContextDataClass


class CreateMilestoneAction(_ProjectActionBase):
    action: Literal["create_project_milestone"]
    project_id: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=MAX_MILESTONE_TITLE_CHARS)
    sequence: int = Field(ge=1, le=10_000)
    due_at: str | None = Field(default=None, max_length=64)


class ChangeMilestoneStatusAction(_ProjectActionBase):
    action: Literal["change_project_milestone_status"]
    project_id: int = Field(ge=1)
    milestone_id: int = Field(ge=1)
    target_status: MilestoneStatus


class LinkTodoAction(_ProjectActionBase):
    action: Literal["link_todo_to_project"]
    project_id: int = Field(ge=1)
    todo_id: int = Field(ge=1)
    milestone_id: int | None = Field(default=None, ge=1)


ProjectActionRequest = Annotated[
    CreateProjectAction
    | UpdateProjectAction
    | ChangeProjectStatusAction
    | ChangeProjectDataClassAction
    | CreateMilestoneAction
    | ChangeMilestoneStatusAction
    | LinkTodoAction,
    Field(discriminator="action"),
]


class ProjectActionProposalResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str
    pending_approval: dict[str, Any]


def _arguments_without_none(value: BaseModel) -> dict[str, Any]:
    arguments = value.model_dump(exclude={"action"})
    return {key: item for key, item in arguments.items() if item is not None}


def _require_mutable_project(service: ProjectService, project_id: int) -> dict[str, Any]:
    project = service.get(project_id)
    if project is None:
        raise ValueError("project_not_found")
    if project["status"] not in {"active", "paused"}:
        raise ValueError("project_not_mutable")
    return project


def _build_tool_call(service: ProjectService, body: ProjectActionRequest) -> ToolCall:
    arguments = _arguments_without_none(body)
    if isinstance(body, CreateProjectAction):
        data_class = arguments.pop("data_class", ContextDataClass.LOCAL_ONLY)
        arguments = {
            key: value
            for key, value in service.normalize_project_values(**arguments).items()
            if value is not None
        }
        arguments["data_class"] = data_class.value
    elif isinstance(body, UpdateProjectAction):
        _require_mutable_project(service, body.project_id)
        values = service.normalize_project_values(
            title=body.title,
            goal=body.goal,
            description=body.description,
            due_at=body.due_at,
        )
        arguments = {
            "project_id": body.project_id,
            **{key: value for key, value in values.items() if value is not None},
        }
    elif isinstance(body, ChangeProjectStatusAction):
        service.validate_transition(body.project_id, body.target_status)
    elif isinstance(body, ChangeProjectDataClassAction):
        project = _require_mutable_project(service, body.project_id)
        if project.get("data_class") == body.data_class.value:
            raise ValueError("project_data_class_unchanged")
    elif isinstance(body, CreateMilestoneAction):
        project = _require_mutable_project(service, body.project_id)
        if any(item["sequence"] == body.sequence for item in project["milestones"]):
            raise ValueError("milestone_sequence_duplicate")
        values = service.normalize_milestone_values(
            title=body.title,
            sequence=body.sequence,
            due_at=body.due_at,
        )
        arguments = {
            "project_id": body.project_id,
            **{key: value for key, value in values.items() if value is not None},
        }
    elif isinstance(body, ChangeMilestoneStatusAction):
        service.validate_milestone_transition(
            body.project_id,
            body.milestone_id,
            body.target_status,
        )
    elif isinstance(body, LinkTodoAction):
        service.validate_link(body.project_id, body.todo_id, body.milestone_id)
    return ToolCall(
        id=f"project-action-{uuid.uuid4().hex}",
        name=body.action,
        arguments=arguments,
    )


def create_projects_router(
    *,
    get_service: Callable[[], ProjectService],
    stage_action: StageProjectAction,
    verify_projects_access: Callable[..., None],
    read_vault_reports: Callable[[int], list[dict[str, str]]] | None = None,
) -> APIRouter:
    router = APIRouter(
        prefix="/projects",
        tags=["projects"],
        dependencies=[Depends(verify_projects_access)],
    )

    @router.get("/schema-status", response_model=ProjectSchemaStatusResponse)
    def schema_status() -> ProjectSchemaStatusResponse:
        value = get_service().schema_status()
        return ProjectSchemaStatusResponse(
            version=value.version,
            target_version=value.target_version,
            ready=value.ready,
            migration_required=value.migration_required,
            error_code=value.error_code,
        )

    @router.get("", response_model=ProjectPageResponse)
    def list_projects(
        status: ProjectStatus | None = None,
        limit: int = Query(default=25, ge=1, le=MAX_PROJECTS_PER_PAGE),
        offset: int = Query(default=0, ge=0, le=MAX_PROJECT_OFFSET),
    ) -> ProjectPageResponse:
        try:
            page = get_service().list(status=status, limit=limit, offset=offset)
            safe_fields = set(ProjectListItemResponse.model_fields)
            return ProjectPageResponse(
                items=[
                    ProjectListItemResponse(
                        **{key: value for key, value in item.items() if key in safe_fields}
                    )
                    for item in page["items"]
                ],
                has_more=page["has_more"],
                limit=page["limit"],
                offset=page["offset"],
            )
        except ProjectSchemaUnavailableError:
            raise HTTPException(
                status_code=409, detail="Project schema chưa được migrate."
            ) from None

    @router.get(
        "/{project_id}", response_model=ProjectDetailResponse, response_model_exclude_unset=True
    )
    def get_project(
        project_id: int,
        milestone_limit: int = Query(
            default=DEFAULT_PROJECT_DETAIL_ITEMS,
            ge=1,
            le=MAX_PROJECT_DETAIL_ITEMS,
        ),
        milestone_offset: int = Query(default=0, ge=0, le=MAX_PROJECT_OFFSET),
        todo_limit: int = Query(
            default=DEFAULT_PROJECT_DETAIL_ITEMS,
            ge=1,
            le=MAX_PROJECT_DETAIL_ITEMS,
        ),
        todo_offset: int = Query(default=0, ge=0, le=MAX_PROJECT_OFFSET),
    ) -> ProjectDetailResponse:
        try:
            project = get_service().get_page(
                project_id,
                milestone_limit=milestone_limit,
                milestone_offset=milestone_offset,
                todo_limit=todo_limit,
                todo_offset=todo_offset,
            )
        except (ProjectSchemaUnavailableError, ValueError):
            raise HTTPException(status_code=409, detail="Project schema chưa sẵn sàng.") from None
        if project is None:
            raise HTTPException(status_code=404, detail="Project không tồn tại.")
        reports = read_vault_reports(project_id) if read_vault_reports else []
        if reports:
            project["vault_reports"] = reports
        return ProjectDetailResponse(**project)

    @router.post("/actions", response_model=ProjectActionProposalResponse)
    async def propose_project_action(
        body: ProjectActionRequest,
        x_session_id: str | None = Header(default=None),
    ) -> ProjectActionProposalResponse:
        try:
            service = get_service()
            if not service.schema_status().ready:
                raise ProjectSchemaUnavailableError("project_schema_not_ready")
            tool_call = _build_tool_call(service, body)
            session_id, approvals = await stage_action(tool_call, x_session_id)
        except ProjectSchemaUnavailableError:
            raise HTTPException(
                status_code=409, detail="Project schema chưa được migrate."
            ) from None
        except ValueError as error:
            if str(error) == "pending_approval_exists":
                detail = "Hãy xử lý hành động đang chờ trước khi tạo đề xuất mới."
            else:
                detail = "Thay đổi Project không hợp lệ hoặc không còn khả dụng."
            raise HTTPException(status_code=409, detail=detail) from None
        if len(approvals) != 1:
            raise HTTPException(status_code=409, detail="Không thể tạo exact Project preview.")
        return ProjectActionProposalResponse(
            session_id=session_id,
            pending_approval=approvals[0],
        )

    return router


__all__ = [
    "ProjectActionProposalResponse",
    "ProjectDetailResponse",
    "ProjectPageResponse",
    "ProjectSchemaStatusResponse",
    "create_projects_router",
]
