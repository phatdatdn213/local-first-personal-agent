"""HTTP validation and response projection for approval dispatch."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException

from src.core.sessions import SessionManager, SessionNotFoundError
from src.core.types import AgentInteractionResult
from src.interfaces.api_models import ApprovalRequest, ChatResponse
from src.services.approval_dispatch import ApprovalDispatch
from src.services.context_exchange import ContextExchangeError
from src.services.data_deletion import DataDeletionError
from src.services.remote_knowledge_storage import RemoteKnowledgeStorageError
from src.services.remote_inbox_capture import RemoteInboxCaptureError
from src.services.remote_todo_write import RemoteTodoWriteError
from src.services.remote_project_write import RemoteProjectWriteError
from src.services.calendar import RemoteCalendarWriteError
from src.services.activity_history import RemoteActivityWriteError
from src.services.workspace_reminders import WorkspaceReminderError

ApprovalError = (
    ContextExchangeError
    | RemoteKnowledgeStorageError
    | RemoteInboxCaptureError
    | RemoteTodoWriteError
    | RemoteProjectWriteError
    | RemoteCalendarWriteError
    | RemoteActivityWriteError
    | DataDeletionError
    | WorkspaceReminderError
)
DOMAIN_ERRORS = (
    ContextExchangeError,
    RemoteKnowledgeStorageError,
    RemoteInboxCaptureError,
    RemoteTodoWriteError,
    RemoteProjectWriteError,
    RemoteCalendarWriteError,
    RemoteActivityWriteError,
    DataDeletionError,
    WorkspaceReminderError,
)


def create_approvals_router(
    *,
    dispatch: ApprovalDispatch,
    current_sessions: Callable[[], SessionManager],
    verify_approval_access: Callable[..., None],
    require_session_id: Callable[[str | None], str],
    error_response: Callable[[ApprovalError], HTTPException],
    chat_response: Callable[[AgentInteractionResult, str], ChatResponse],
    pending_response: Callable[[Iterable[object]], list[dict[str, Any]]],
) -> APIRouter:
    router = APIRouter()

    @router.get("/approvals", dependencies=[Depends(verify_approval_access)])
    async def list_approvals(
        x_session_id: str | None = Header(default=None),
    ) -> list[dict[str, Any]]:
        session_id = require_session_id(x_session_id)
        try:
            pending = dispatch.pending(session_id)
        except DOMAIN_ERRORS as error:
            raise error_response(error) from None
        if pending is not None:
            return pending
        try:
            async with current_sessions().lease(session_id) as lease:
                return pending_response(await lease.agent.pending_approvals_snapshot())
        except SessionNotFoundError:
            raise HTTPException(status_code=404, detail="Phiên không tồn tại.") from None

    async def decide(
        action_id: str, session_id: str, *, approve: bool, always_allow: bool = False
    ) -> ChatResponse:
        try:
            result = await dispatch.decide(
                session_id=session_id,
                action_id=action_id,
                approve=approve,
                always_allow=always_allow,
            )
        except DOMAIN_ERRORS as error:
            raise error_response(error) from None
        if result is not None:
            return chat_response(result, session_id)
        try:
            async with current_sessions().lease(session_id) as lease:
                result = (
                    await lease.agent.approve_result(action_id, always_allow=always_allow)
                    if approve
                    else await lease.agent.reject_result(action_id)
                )
                return chat_response(result, lease.session_id)
        except SessionNotFoundError:
            raise HTTPException(status_code=404, detail="Phiên không tồn tại.") from None

    @router.post(
        "/approvals/{action_id}/approve",
        response_model=ChatResponse,
        dependencies=[Depends(verify_approval_access)],
    )
    async def approve_action(
        action_id: str, req: ApprovalRequest, x_session_id: str | None = Header(default=None)
    ) -> ChatResponse:
        return await decide(
            action_id, require_session_id(x_session_id), approve=True, always_allow=req.always_allow
        )

    @router.post(
        "/approvals/{action_id}/reject",
        response_model=ChatResponse,
        dependencies=[Depends(verify_approval_access)],
    )
    async def reject_action(
        action_id: str, x_session_id: str | None = Header(default=None)
    ) -> ChatResponse:
        return await decide(action_id, require_session_id(x_session_id), approve=False)

    return router
