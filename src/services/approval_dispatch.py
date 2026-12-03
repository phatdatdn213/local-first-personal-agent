"""Ordered approval ownership across existing domains, without new authority.

Context and Knowledge take precedence; Secretary recognizes Inbox/Todo/Project;
WORK recognizes Inbox/Calendar/Activity/Todo then Project; TODO uses Todo.
Local actions not claimed here remain with the leased Agent session.
Domain services retain session validation, expiry, receipts and write semantics.
"""

from __future__ import annotations

from asyncio import to_thread
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, TypeAlias

from src.core.access_profile import AccessProfile
from src.core.types import AgentInteractionResult
from src.services.context_exchange import ContextExchangeService
from src.services.data_deletion import DataDeletionService
from src.services.remote_knowledge_storage import RemoteKnowledgeStorageService
from src.services.remote_inbox_capture import RemoteInboxCaptureService
from src.services.remote_todo_write import RemoteTodoWriteService
from src.services.remote_project_write import RemoteProjectWriteService
from src.services.calendar import RemoteCalendarWriteService
from src.services.activity_history import RemoteActivityWriteService
from src.services.workspace_reminders import WorkspaceReminderService

ApprovalOwner: TypeAlias = (
    ContextExchangeService
    | RemoteKnowledgeStorageService
    | RemoteInboxCaptureService
    | RemoteTodoWriteService
    | RemoteProjectWriteService
    | RemoteCalendarWriteService
    | RemoteActivityWriteService
    | DataDeletionService
    | WorkspaceReminderService
)


@dataclass(frozen=True)
class ApprovalDispatch:
    profile: AccessProfile
    secretary_enabled: Callable[[], bool]
    context: Callable[[], ContextExchangeService]
    knowledge: Callable[[], RemoteKnowledgeStorageService]
    inbox: Callable[[], RemoteInboxCaptureService]
    todo: Callable[[], RemoteTodoWriteService]
    project: Callable[[], RemoteProjectWriteService]
    calendar: Callable[[], RemoteCalendarWriteService]
    activity: Callable[[], RemoteActivityWriteService]
    deletion: Callable[[], DataDeletionService] | None = None
    tailnet_local_chat: bool = False
    workspace_reminders: Callable[[], WorkspaceReminderService] | None = None

    def owner(self, session_id: str, action_id: str | None = None) -> ApprovalOwner | None:
        if self.workspace_reminders is not None and WorkspaceReminderService.owns_session(
            session_id if action_id is None else action_id
        ):
            return self.workspace_reminders()
        if self.deletion is not None:
            deletion = self.deletion()
            if (
                deletion.owns_session(session_id)
                if action_id is None
                else deletion.owns_action(action_id)
            ):
                return deletion
        context = self.context()
        if (
            context.owns_session(session_id)
            if action_id is None
            else context.owns_action(action_id)
        ):
            return context
        knowledge = self.knowledge()
        if (
            knowledge.owns_session(session_id)
            if action_id is None
            else knowledge.owns_action(action_id)
        ):
            return knowledge
        if self.secretary_enabled():
            if (
                self.inbox().owns_session(session_id)
                if action_id is None
                else RemoteInboxCaptureService.owns_action(action_id)
            ):
                return self.inbox()
            if (
                self.todo().owns_session(session_id)
                if action_id is None
                else RemoteTodoWriteService.owns_action(action_id)
            ):
                return self.todo()
            project = self.project()
            if project.owns_session(session_id):
                return project
        if self.profile is AccessProfile.TAILNET_WORK_WRITE:
            if (
                self.inbox().owns_session(session_id)
                if action_id is None
                else RemoteInboxCaptureService.owns_action(action_id)
            ):
                return self.inbox()
            if (
                self.calendar().owns_session(session_id)
                if action_id is None
                else RemoteCalendarWriteService.owns_action(action_id)
            ):
                return self.calendar()
            if (
                self.activity().owns_session(session_id)
                if action_id is None
                else RemoteActivityWriteService.owns_action(action_id)
            ):
                return self.activity()
            if (
                self.todo().owns_session(session_id)
                if action_id is None
                else RemoteTodoWriteService.owns_action(action_id)
            ):
                return self.todo()
            project = self.project()
            if self.tailnet_local_chat and not project.owns_session(session_id):
                return None
            return project
        if self.profile is AccessProfile.TAILNET_TODO_WRITE:
            return self.todo()
        return None

    def pending(self, session_id: str) -> list[dict[str, Any]] | None:
        owner = self.owner(session_id)
        return None if owner is None else owner.pending(session_id)

    async def decide(
        self, *, session_id: str, action_id: str, approve: bool, always_allow: bool = False
    ) -> AgentInteractionResult | None:
        owner = self.owner(session_id, action_id)
        if owner is None:
            return None
        if not approve:
            return owner.reject(session_id=session_id, action_id=action_id)
        if isinstance(owner, (DataDeletionService, WorkspaceReminderService)):
            return await to_thread(
                owner.approve, session_id=session_id, action_id=action_id, always_allow=always_allow
            )
        # No retry or fallback on errors.
        if isinstance(owner, RemoteKnowledgeStorageService):
            return await owner.approve(
                session_id=session_id, action_id=action_id, always_allow=always_allow
            )
        return owner.approve(session_id=session_id, action_id=action_id, always_allow=always_allow)
