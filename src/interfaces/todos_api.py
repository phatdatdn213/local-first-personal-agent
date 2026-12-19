"""Todo read and proposal HTTP boundary; no execution authority."""

from __future__ import annotations
from collections.abc import Callable, Iterable
from typing import Any
from fastapi import APIRouter, Depends, Header, HTTPException
from src.config.settings import Settings
from src.core.access_profile import AccessProfile
from src.memory.store import DataStore
from src.interfaces.api_models import TodoProposalRequest, TodoProposalResponse
from src.core.access_profile import todo_action_allowed
from src.services.todos import TodoService, TodoStatus
from src.services.remote_todo_write import RemoteTodoWriteError, RemoteTodoWriteService
from src.services.workspace_vaults import read_workspace_todo_projections
from src.services.workspace_reminders import vault_todo_marker


def create_todos_router(
    *,
    _settings: Settings,
    current_store: Callable[[], DataStore],
    current_remote_todo_write_service: Callable[[], RemoteTodoWriteService],
    verify_api_key: Callable[..., None],
    verify_approval_access: Callable[..., None],
    remote_todo_error: Callable[[RemoteTodoWriteError], HTTPException],
    _pending_approvals_for_http: Callable[[Iterable[object]], list[dict[str, Any]]],
) -> APIRouter:
    router = APIRouter()

    if _settings.access_profile is AccessProfile.TAILNET_WORK_WRITE:

        @router.get("/todos/repeat-rules", dependencies=[Depends(verify_api_key)])
        def repeat_rules() -> list[dict[str, Any]]:
            return TodoService(current_store()).repeat_rules()

    @router.get("/todos", dependencies=[Depends(verify_api_key)])
    def list_todos(
        include_completed: bool = False,
        include_archived: bool = False,
        status: TodoStatus | None = None,
    ) -> list[dict[str, Any]]:
        service = TodoService(current_store())
        stored = service.list(
            include_completed=include_completed,
            include_archived=include_archived,
            status=status,
        )
        if _settings.access_profile is AccessProfile.TAILNET_WORK_WRITE:
            repeat_intervals = service.repeat_intervals()
            for todo in stored:
                if todo["id"] in repeat_intervals:
                    todo["daily_repeat"] = True
                    todo["repeat_interval"] = repeat_intervals[todo["id"]]
        if status not in {TodoStatus.COMPLETED, TodoStatus.ARCHIVED}:
            projections = read_workspace_todo_projections(
                _settings.workspace_work_knowledge_root, include_food=False
            )
            stored.extend(
                row
                for row in projections
                if current_store().find_todo_description(vault_todo_marker(int(str(row["id"]))))
                is None
            )
        return stored

    @router.post(
        "/todos/proposals",
        response_model=TodoProposalResponse,
        dependencies=[Depends(verify_approval_access)],
    )
    def propose_todo(
        req: TodoProposalRequest,
        x_session_id: str | None = Header(default=None),
    ) -> TodoProposalResponse:
        if not todo_action_allowed(_settings.access_profile, req.action):
            raise HTTPException(status_code=403, detail="access_profile_denied")
        try:
            session_id, result = current_remote_todo_write_service().stage(
                action=req.action,
                todo_id=req.todo_id,
                title=req.title,
                description=req.description,
                due_at=req.due_at,
                session_id=x_session_id,
                daily=req.daily,
                repeat_interval=req.repeat_interval,
                repeat_on=req.repeat_on,
                repeat_rule_id=req.repeat_rule_id,
            )
        except RemoteTodoWriteError as error:
            raise remote_todo_error(error) from None
        approvals = _pending_approvals_for_http(result.pending_approvals)
        if len(approvals) != 1:
            raise HTTPException(
                status_code=503,
                detail="Remote Todo preview chưa sẵn sàng.",
            )
        return TodoProposalResponse(
            session_id=session_id,
            pending_approval=approvals[0],
        )

    return router
