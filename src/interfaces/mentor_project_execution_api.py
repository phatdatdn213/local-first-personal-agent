"""HTTP projection for deterministic Mentor-to-Project execution."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from src.core.types import ToolCall
from src.integrations.orchestrator_cloud import (
    OrchestratorCloudBridge,
    OrchestratorCloudBridgeError,
)
from src.services.mentor_project_execution import (
    MentorProjectExecutionError,
    MentorProjectWorkflow,
    build_mentor_project_workflow,
    milestone_action_arguments,
    relation_action_arguments,
)
from src.services.projects import ProjectService
from src.services.todos import TodoService, TodoStatus

StageProjectAction = Callable[
    [ToolCall, str | None],
    Awaitable[tuple[str, list[dict[str, Any]]]],
]


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MentorProjectMilestoneResponse(_StrictModel):
    title: str = Field(min_length=1, max_length=180)
    sequence: int | None = Field(default=None, ge=1, le=10_000)
    state: Literal["ready", "already_imported", "conflict"]


class MentorProjectActivityResponse(_StrictModel):
    activity_index: int = Field(ge=0, le=7)
    title: str = Field(min_length=1, max_length=180)
    source_identity: str = Field(pattern=r"^mentor_todo\.v1\.[0-9a-f]{64}$")
    todo_state: Literal["ready", "already_imported", "conflict"]
    relation_state: Literal["blocked", "ready", "already_linked", "conflict"]


class MentorProjectStageResponse(_StrictModel):
    stage_id: str = Field(pattern=r"^p[1-8]$")
    title: str = Field(min_length=1, max_length=300)
    objective: str = Field(min_length=1, max_length=2_000)
    source_identity: str = Field(pattern=r"^mentor_project_stage\.v1\.[0-9a-f]{64}$")
    milestone: MentorProjectMilestoneResponse
    activities: list[MentorProjectActivityResponse] = Field(min_length=1, max_length=8)


class MentorProjectResponse(_StrictModel):
    id: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=180)
    status: Literal["active", "paused"]


class MentorProjectWorkflowResponse(_StrictModel):
    schema_version: Literal["mentor_project_execution.v1"] = "mentor_project_execution.v1"
    execution_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    project: MentorProjectResponse
    stages: list[MentorProjectStageResponse] = Field(min_length=1, max_length=8)


class _ActionBase(_StrictModel):
    project_id: int = Field(ge=1)
    stage_id: str = Field(pattern=r"^p[1-8]$")


class CreateMentorMilestoneAction(_ActionBase):
    action: Literal["create_project_milestone"]
    sequence: int = Field(strict=True, ge=1, le=10_000)
    due_at: str | None = Field(default=None, max_length=64)


class LinkMentorTodoAction(_ActionBase):
    action: Literal["link_todo_to_project"]
    activity_index: int = Field(ge=0, le=7)


MentorProjectActionRequest = Annotated[
    CreateMentorMilestoneAction | LinkMentorTodoAction,
    Field(discriminator="action"),
]


class MentorProjectActionResponse(_StrictModel):
    status: Literal["approval_required", "already_imported", "already_linked"]
    session_id: str | None = None
    pending_approval: dict[str, Any] | None = None


async def _workflow(
    *,
    execution_id: str,
    project_id: int,
    bridge: OrchestratorCloudBridge,
    projects: ProjectService,
    todos: TodoService,
) -> MentorProjectWorkflow:
    try:
        execution = await bridge.get_execution(execution_id)
    except OrchestratorCloudBridgeError as error:
        raise HTTPException(
            status_code=502,
            detail=f"Không thể đọc execution an toàn ({error.code}).",
        ) from None
    try:
        project = projects.get(project_id)
        if project is None:
            raise MentorProjectExecutionError("mentor_project_not_found")
        return build_mentor_project_workflow(
            execution,
            project,
            todos.list(status=TodoStatus.ALL),
        )
    except (MentorProjectExecutionError, RuntimeError) as error:
        code = getattr(error, "code", "mentor_project_unavailable")
        raise HTTPException(
            status_code=409,
            detail=f"Mentor → Project chưa đủ điều kiện ({code}).",
        ) from None


def create_mentor_project_execution_router(
    *,
    get_bridge: Callable[[], OrchestratorCloudBridge],
    get_project_service: Callable[[], ProjectService],
    get_todo_service: Callable[[], TodoService],
    stage_project_action: StageProjectAction,
    verify_access: Callable[..., None],
) -> APIRouter:
    router = APIRouter(
        prefix="/orchestrator/cloud/handoffs",
        tags=["mentor-project-execution"],
        dependencies=[Depends(verify_access)],
    )

    @router.get(
        "/{execution_id}/mentor-project-execution",
        response_model=MentorProjectWorkflowResponse,
    )
    async def get_workflow(
        execution_id: str,
        project_id: int = Query(ge=1),
    ) -> MentorProjectWorkflowResponse:
        if len(execution_id) != 32 or any(
            character not in "0123456789abcdef" for character in execution_id
        ):
            raise HTTPException(status_code=404, detail="Execution không tồn tại.")
        value = await _workflow(
            execution_id=execution_id,
            project_id=project_id,
            bridge=get_bridge(),
            projects=get_project_service(),
            todos=get_todo_service(),
        )
        return MentorProjectWorkflowResponse.model_validate(value.to_mapping())

    @router.post(
        "/{execution_id}/mentor-project-execution/actions",
        response_model=MentorProjectActionResponse,
    )
    async def propose_action(
        execution_id: str,
        body: MentorProjectActionRequest,
        x_session_id: str | None = Header(default=None),
    ) -> MentorProjectActionResponse:
        if len(execution_id) != 32 or any(
            character not in "0123456789abcdef" for character in execution_id
        ):
            raise HTTPException(status_code=404, detail="Execution không tồn tại.")
        workflow = await _workflow(
            execution_id=execution_id,
            project_id=body.project_id,
            bridge=get_bridge(),
            projects=get_project_service(),
            todos=get_todo_service(),
        )
        try:
            if isinstance(body, CreateMentorMilestoneAction):
                status, arguments = milestone_action_arguments(
                    workflow,
                    body.stage_id,
                    sequence=body.sequence,
                    due_at=body.due_at,
                )
                source_identity = workflow.stage(body.stage_id).source_identity
                tool_name = "create_project_milestone"
            else:
                status, arguments = relation_action_arguments(
                    workflow,
                    body.stage_id,
                    body.activity_index,
                )
                source_identity = workflow.activity(
                    body.stage_id,
                    body.activity_index,
                ).source_identity
                tool_name = "link_todo_to_project"
        except MentorProjectExecutionError as error:
            if error.code == "mentor_project_milestone_sequence_conflict":
                detail = (
                    "Sequence milestone đã được dùng. Hãy chọn sequence khác rồi tạo preview lại."
                )
            elif error.code == "mentor_project_milestone_options_invalid":
                detail = "Sequence hoặc hạn milestone không hợp lệ."
            else:
                detail = f"Mentor → Project action bị khóa ({error.code})."
            raise HTTPException(
                status_code=409,
                detail=detail,
            ) from None
        if arguments is None:
            return MentorProjectActionResponse(status=status)

        tool_call = ToolCall(
            id=f"mentor-project-{source_identity.rsplit('.', 1)[-1]}",
            name=tool_name,
            arguments=arguments,
        )
        try:
            session_id, approvals = await stage_project_action(tool_call, x_session_id)
        except ValueError as error:
            detail = (
                "Hãy xử lý hành động đang chờ trước khi tạo đề xuất mới."
                if str(error) == "pending_approval_exists"
                else "Không thể tạo exact Mentor → Project preview."
            )
            raise HTTPException(status_code=409, detail=detail) from None
        if len(approvals) != 1:
            raise HTTPException(
                status_code=409,
                detail="Không thể tạo exact Mentor → Project preview.",
            )
        return MentorProjectActionResponse(
            status="approval_required",
            session_id=session_id,
            pending_approval=approvals[0],
        )

    return router


__all__ = [
    "MentorProjectActionResponse",
    "MentorProjectWorkflowResponse",
    "create_mentor_project_execution_router",
]
