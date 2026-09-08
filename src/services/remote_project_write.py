"""Deterministic, session-bound remote Project approval workflow."""

from __future__ import annotations

import secrets
import uuid
from dataclasses import dataclass
from threading import RLock
from time import monotonic
from typing import Any

from src.core.approval import RiskLevel
from src.core.approval_presentation import build_approval_presentation
from src.core.types import AgentInteractionResult, DataClassification, SessionMode, ToolCall
from src.services.projects import MilestoneStatus, ProjectService, ProjectStatus
from src.tools.builtin.project_tools import PROJECT_ACTION_TOOL_NAMES

REMOTE_PROJECT_SESSION_TTL_SECONDS = 30 * 60
REMOTE_PROJECT_MAX_SESSIONS = 8


class RemoteProjectWriteError(ValueError):
    """One safe, stable failure at the remote Project write boundary."""

    def __init__(self, code: str, status_code: int) -> None:
        super().__init__(code)
        self.code = code
        self.status_code = status_code


@dataclass(frozen=True, slots=True)
class _PendingProject:
    action_id: str
    tool_name: str
    arguments: dict[str, Any]
    project_revision: str | None
    created_at: float

    def public_dict(self) -> dict[str, Any]:
        presentation = build_approval_presentation(
            self.tool_name,
            self.arguments,
            risk=RiskLevel.LOCAL_WRITE.value,
            scope=_approval_scope(self.tool_name, self.arguments),
        )
        if not presentation.can_approve:
            raise RemoteProjectWriteError("remote_project_preview_unavailable", 409)
        return {
            "id": self.action_id,
            "allow_always": False,
            "presentation": presentation.to_public_dict(),
        }


@dataclass(slots=True)
class _RemoteProjectSession:
    session_id: str
    created_at: float
    last_used_at: float
    pending: _PendingProject | None = None


def _approval_scope(tool_name: str, arguments: dict[str, Any]) -> str:
    project_id = arguments.get("project_id")
    if tool_name == "create_project":
        return "project:create"
    if tool_name == "update_project":
        return f"project:{project_id}:update"
    if tool_name == "change_project_status":
        return f"project:{project_id}:status:{arguments.get('target_status')}"
    if tool_name == "change_project_data_class":
        return f"project:{project_id}:data-class:{arguments.get('data_class')}"
    if tool_name == "create_project_milestone":
        return f"project:{project_id}:milestone:create"
    if tool_name == "change_project_milestone_status":
        return (
            f"project:{project_id}:milestone:{arguments.get('milestone_id')}:"
            f"status:{arguments.get('target_status')}"
        )
    if tool_name == "link_todo_to_project":
        return f"project:{project_id}:todo:{arguments.get('todo_id')}:link"
    raise RemoteProjectWriteError("remote_project_action_invalid", 422)


class RemoteProjectWriteService:
    """Own exact Project previews, one-time receipts and revision-bound writes."""

    def __init__(
        self,
        projects: ProjectService,
        *,
        backup_snapshot_id: str,
        ttl_seconds: float = REMOTE_PROJECT_SESSION_TTL_SECONDS,
        max_sessions: int = REMOTE_PROJECT_MAX_SESSIONS,
    ) -> None:
        if len(backup_snapshot_id) != 32 or any(
            character not in "0123456789abcdef" for character in backup_snapshot_id
        ):
            raise ValueError("remote_project_backup_receipt_invalid")
        if ttl_seconds <= 0 or max_sessions <= 0:
            raise ValueError("remote_project_session_bounds_invalid")
        self._projects = projects
        self._ttl_seconds = ttl_seconds
        self._max_sessions = max_sessions
        self._sessions: dict[str, _RemoteProjectSession] = {}
        self._consumed_receipts: dict[str, float] = {}
        self._lock = RLock()
        self._write_count = 0

    def _prune(self, now: float) -> None:
        self._consumed_receipts = {
            action_id: consumed_at
            for action_id, consumed_at in self._consumed_receipts.items()
            if now - consumed_at < self._ttl_seconds
        }
        expired = [
            session_id
            for session_id, session in self._sessions.items()
            if now - session.last_used_at >= self._ttl_seconds
        ]
        for session_id in expired:
            session = self._sessions.pop(session_id)
            if session.pending is not None:
                self._consumed_receipts[session.pending.action_id] = now

    def _session(self, session_id: str, now: float) -> _RemoteProjectSession:
        self._prune(now)
        session = self._sessions.get(session_id)
        if session is None:
            raise RemoteProjectWriteError("remote_project_session_not_found", 404)
        session.last_used_at = now
        return session

    def owns_session(self, session_id: str) -> bool:
        now = monotonic()
        with self._lock:
            self._prune(now)
            return session_id in self._sessions

    @staticmethod
    def _result(
        *,
        response: str,
        pending: tuple[dict[str, Any], ...] = (),
        finished: bool,
    ) -> AgentInteractionResult:
        return AgentInteractionResult(
            response=response,
            finished=finished,
            pending_approvals=pending,
            run_id=uuid.uuid4().hex,
            trace_id=uuid.uuid4().hex,
            session_mode=SessionMode.LOCAL_ASSISTANT,
            effective_classification=DataClassification.LOCAL_ONLY,
        )

    def _project_revision(self, tool_call: ToolCall) -> str | None:
        if tool_call.name == "create_project":
            return None
        project_id = tool_call.arguments.get("project_id")
        project = self._projects.get(project_id)
        if project is None:
            raise RemoteProjectWriteError("remote_project_not_found", 409)
        revision = project.get("updated_at")
        if not isinstance(revision, str) or not revision:
            raise RemoteProjectWriteError("remote_project_revision_invalid", 409)
        return revision

    def stage(
        self,
        tool_call: ToolCall,
        *,
        session_id: str | None = None,
    ) -> tuple[str, AgentInteractionResult]:
        if tool_call.name not in PROJECT_ACTION_TOOL_NAMES or tool_call.parse_error is not None:
            raise RemoteProjectWriteError("remote_project_action_invalid", 422)
        revision = self._project_revision(tool_call)
        now = monotonic()
        with self._lock:
            self._prune(now)
            if session_id is None:
                if len(self._sessions) >= self._max_sessions:
                    raise RemoteProjectWriteError("remote_project_session_capacity", 429)
                session_id = secrets.token_urlsafe(24)
                session = _RemoteProjectSession(session_id, now, now)
                self._sessions[session_id] = session
            else:
                session = self._session(session_id, now)
            if session.pending is not None:
                raise RemoteProjectWriteError("remote_project_pending_exists", 409)
            pending = _PendingProject(
                action_id=uuid.uuid4().hex,
                tool_name=tool_call.name,
                arguments=dict(tool_call.arguments),
                project_revision=revision,
                created_at=now,
            )
            public = pending.public_dict()
            session.pending = pending
        return session_id, self._result(
            response="Một thay đổi Project đang chờ bạn kiểm tra. Chưa có dữ liệu nào bị thay đổi.",
            pending=(public,),
            finished=False,
        )

    def pending(self, session_id: str) -> list[dict[str, Any]]:
        now = monotonic()
        with self._lock:
            session = self._session(session_id, now)
            return [session.pending.public_dict()] if session.pending is not None else []

    def _write(self, pending: _PendingProject) -> None:
        arguments = pending.arguments
        revision = pending.project_revision
        name = pending.tool_name
        if name == "create_project":
            self._projects.create(**arguments)
            return
        if revision is None:
            raise RemoteProjectWriteError("remote_project_revision_invalid", 409)
        project_id = arguments.get("project_id")
        current = self._projects.get(project_id)
        if current is None or current.get("updated_at") != revision:
            raise RemoteProjectWriteError("remote_project_revision_stale", 409)
        if name == "update_project":
            changed = self._projects.update(**arguments, expected_updated_at=revision)
        elif name == "change_project_status":
            changed = self._projects.change_status(
                project_id,
                ProjectStatus(arguments.get("target_status")),
                expected_updated_at=revision,
            )
        elif name == "change_project_data_class":
            changed = self._projects.change_data_class(
                project_id,
                arguments.get("data_class"),
                expected_updated_at=revision,
            )
        elif name == "create_project_milestone":
            changed = (
                self._projects.create_milestone(
                    **arguments,
                    expected_updated_at=revision,
                )
                is not None
            )
        elif name == "change_project_milestone_status":
            changed = self._projects.change_milestone_status(
                project_id,
                arguments.get("milestone_id"),
                MilestoneStatus(arguments.get("target_status")),
                expected_updated_at=revision,
            )
        elif name == "link_todo_to_project":
            changed = self._projects.link_todo(
                project_id,
                arguments.get("todo_id"),
                arguments.get("milestone_id"),
                expected_updated_at=revision,
            )
        else:
            raise RemoteProjectWriteError("remote_project_action_invalid", 422)
        if not changed:
            latest = self._projects.get(project_id)
            if latest is not None and latest.get("updated_at") != revision:
                raise RemoteProjectWriteError("remote_project_revision_stale", 409)
            raise RemoteProjectWriteError("remote_project_write_failed", 409)

    def approve(
        self,
        *,
        session_id: str,
        action_id: str,
        always_allow: bool,
    ) -> AgentInteractionResult:
        if always_allow:
            raise RemoteProjectWriteError("remote_always_allow_denied", 403)
        now = monotonic()
        with self._lock:
            session = self._session(session_id, now)
            pending = session.pending
            if action_id in self._consumed_receipts:
                raise RemoteProjectWriteError("remote_project_receipt_consumed", 409)
            if pending is None or not secrets.compare_digest(pending.action_id, action_id):
                raise RemoteProjectWriteError("remote_project_approval_not_found", 404)
            # Consume before persistence. Uncertain/stale results cannot reuse authority.
            session.pending = None
            self._consumed_receipts[action_id] = now
        try:
            self._write(pending)
        except RemoteProjectWriteError:
            raise
        except (RuntimeError, ValueError) as error:
            raise RemoteProjectWriteError("remote_project_write_failed", 409) from error
        with self._lock:
            self._write_count += 1
        return self._result(
            response="Đã ghi đúng một thay đổi Project sau khi bạn cho phép.",
            finished=True,
        )

    def reject(self, *, session_id: str, action_id: str) -> AgentInteractionResult:
        now = monotonic()
        with self._lock:
            session = self._session(session_id, now)
            pending = session.pending
            if action_id in self._consumed_receipts:
                raise RemoteProjectWriteError("remote_project_receipt_consumed", 409)
            if pending is None or not secrets.compare_digest(pending.action_id, action_id):
                raise RemoteProjectWriteError("remote_project_approval_not_found", 404)
            session.pending = None
            self._consumed_receipts[action_id] = now
        return self._result(
            response="Đã từ chối thay đổi Project. Dữ liệu không bị thay đổi.",
            finished=True,
        )

    @property
    def write_count(self) -> int:
        with self._lock:
            return self._write_count


__all__ = ["RemoteProjectWriteError", "RemoteProjectWriteService"]
