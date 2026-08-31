"""Deterministic, session-bound remote Local Inbox lifecycle workflow."""

from __future__ import annotations

import secrets
import sqlite3
import uuid
from dataclasses import dataclass
from threading import RLock
from time import monotonic
from typing import Any

from src.core.approval import RiskLevel
from src.core.approval_presentation import build_approval_presentation
from src.core.types import AgentInteractionResult, DataClassification, SessionMode, ToolCall
from src.services.inbox import InboxInputType, InboxService, InboxState
from src.services.todos import normalize_todo_timestamp

REMOTE_INBOX_SESSION_TTL_SECONDS = 30 * 60
REMOTE_INBOX_MAX_SESSIONS = 8
_ACTION_PREFIX = "remote-inbox-action-"
_SESSION_PREFIX = "remote-inbox-session-"


class RemoteInboxCaptureError(ValueError):
    """Safe, stable failure at the remote Inbox capture boundary."""

    def __init__(self, code: str, status_code: int) -> None:
        super().__init__(code)
        self.code = code
        self.status_code = status_code


@dataclass(frozen=True, slots=True)
class _PendingInboxAction:
    action_id: str
    tool_name: str
    arguments: dict[str, Any]
    expected_state: str | None
    created_at: float

    def public_dict(self) -> dict[str, Any]:
        presentation = build_approval_presentation(
            self.tool_name,
            self.arguments,
            risk=RiskLevel.LOCAL_WRITE.value,
            scope=_approval_scope(self.tool_name, self.arguments),
        )
        if not presentation.can_approve:
            raise RemoteInboxCaptureError("remote_inbox_preview_unavailable", 409)
        return {
            "id": self.action_id,
            "allow_always": False,
            "presentation": presentation.to_public_dict(),
        }


@dataclass(slots=True)
class _RemoteInboxSession:
    session_id: str
    created_at: float
    last_used_at: float
    pending: _PendingInboxAction | None = None


def _approval_scope(tool_name: str, arguments: dict[str, Any]) -> str:
    if tool_name == "capture_inbox_item":
        return "inbox:capture"
    item_id = arguments.get("item_id")
    if tool_name == "review_inbox_item":
        return f"inbox:{item_id}:review"
    if tool_name == "archive_inbox_item":
        return f"inbox:{item_id}:archive"
    if tool_name == "convert_inbox_to_todo":
        return f"inbox:{item_id}:convert:todo"
    if tool_name == "convert_inbox_to_note":
        return f"inbox:{item_id}:convert:note"
    if tool_name == "link_inbox_to_project":
        return f"inbox:{item_id}:convert:project"
    raise RemoteInboxCaptureError("remote_inbox_action_invalid", 422)


class RemoteInboxCaptureService:
    """Own exact Inbox lifecycle previews, one-time receipts and persistence."""

    def __init__(
        self,
        inbox: InboxService,
        *,
        backup_snapshot_id: str,
        ttl_seconds: float = REMOTE_INBOX_SESSION_TTL_SECONDS,
        max_sessions: int = REMOTE_INBOX_MAX_SESSIONS,
    ) -> None:
        if len(backup_snapshot_id) != 32 or any(
            character not in "0123456789abcdef" for character in backup_snapshot_id
        ):
            raise ValueError("remote_inbox_backup_receipt_invalid")
        if ttl_seconds <= 0 or max_sessions <= 0:
            raise ValueError("remote_inbox_session_bounds_invalid")
        self._inbox = inbox
        self._ttl_seconds = ttl_seconds
        self._max_sessions = max_sessions
        self._sessions: dict[str, _RemoteInboxSession] = {}
        self._consumed_receipts: dict[str, float] = {}
        self._lock = RLock()
        self._write_count = 0
        self._action_counts: dict[str, int] = {}

    @staticmethod
    def owns_action(action_id: str) -> bool:
        return isinstance(action_id, str) and action_id.startswith(_ACTION_PREFIX)

    @staticmethod
    def owns_session(session_id: str) -> bool:
        return isinstance(session_id, str) and session_id.startswith(_SESSION_PREFIX)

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

    def _session(self, session_id: str, now: float) -> _RemoteInboxSession:
        self._prune(now)
        session = self._sessions.get(session_id)
        if session is None:
            raise RemoteInboxCaptureError("remote_inbox_session_not_found", 404)
        session.last_used_at = now
        return session

    @staticmethod
    def _result(
        *, response: str, pending: tuple[dict[str, Any], ...] = (), finished: bool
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

    def _canonical_stage_arguments(self, tool_call: ToolCall) -> tuple[dict[str, Any], str | None]:
        if tool_call.parse_error is not None:
            raise RemoteInboxCaptureError("remote_inbox_action_invalid", 422)
        name = tool_call.name
        supplied = dict(tool_call.arguments)
        if name == "capture_inbox_item":
            if (
                set(supplied) != {"input_type", "content"}
                or supplied.get("input_type") != InboxInputType.TEXT.value
            ):
                raise RemoteInboxCaptureError("remote_inbox_action_invalid", 422)
            try:
                return self._inbox.normalize_capture(**supplied), None
            except (TypeError, ValueError) as error:
                raise RemoteInboxCaptureError("remote_inbox_capture_invalid", 422) from error

        exact_keys = {
            "review_inbox_item": {"item_id", "content"},
            "archive_inbox_item": {"item_id", "content"},
            "convert_inbox_to_todo": {
                "item_id",
                "content",
                "title",
                "description",
            },
            "convert_inbox_to_note": {"item_id", "content", "title"},
            "link_inbox_to_project": {
                "item_id",
                "content",
                "project_id",
                "project_title",
            },
        }
        allowed_keys = exact_keys.get(name)
        if allowed_keys is None or not (
            set(supplied) == allowed_keys
            or (name == "convert_inbox_to_todo" and set(supplied) == allowed_keys | {"due_at"})
        ):
            raise RemoteInboxCaptureError("remote_inbox_action_invalid", 422)
        try:
            item = self._inbox.get(supplied.get("item_id"))
        except (RuntimeError, ValueError, sqlite3.Error) as error:
            raise RemoteInboxCaptureError("remote_inbox_item_stale", 409) from error
        if item is None or supplied.get("content") != item["content"]:
            raise RemoteInboxCaptureError("remote_inbox_item_stale", 409)
        state = str(item["state"])
        if name == "review_inbox_item" and state != InboxState.NEW.value:
            raise RemoteInboxCaptureError("remote_inbox_transition_invalid", 409)
        if name == "archive_inbox_item" and state not in {
            InboxState.NEW.value,
            InboxState.REVIEWED.value,
        }:
            raise RemoteInboxCaptureError("remote_inbox_transition_invalid", 409)
        if name == "convert_inbox_to_todo":
            if state != InboxState.REVIEWED.value:
                raise RemoteInboxCaptureError("remote_inbox_transition_invalid", 409)
            try:
                title = self._inbox.normalize_title(supplied.get("title"))
                due_at = normalize_todo_timestamp(
                    supplied.get("due_at"), field_name="inbox_todo_due_at"
                )
            except ValueError as error:
                raise RemoteInboxCaptureError("remote_inbox_todo_invalid", 422) from error
            description = self._inbox.todo_description(item["id"], item["content"])
            if supplied.get("description") != description:
                raise RemoteInboxCaptureError("remote_inbox_todo_invalid", 422)
            supplied = {
                "item_id": item["id"],
                "content": item["content"],
                "title": title,
                "description": description,
                **({"due_at": due_at} if due_at is not None else {}),
            }
        elif name == "convert_inbox_to_note":
            if state != InboxState.REVIEWED.value:
                raise RemoteInboxCaptureError("remote_inbox_transition_invalid", 409)
            try:
                title = self._inbox.normalize_title(supplied.get("title"))
            except ValueError as error:
                raise RemoteInboxCaptureError("remote_inbox_note_invalid", 422) from error
            supplied = {
                "item_id": item["id"],
                "content": item["content"],
                "title": title,
            }
        elif name == "link_inbox_to_project":
            if state != InboxState.REVIEWED.value:
                raise RemoteInboxCaptureError("remote_inbox_transition_invalid", 409)
            try:
                project = self._inbox.project_for_link(supplied.get("project_id"))
            except ValueError as error:
                raise RemoteInboxCaptureError("remote_inbox_project_invalid", 422) from error
            if supplied.get("project_title") != project["title"]:
                raise RemoteInboxCaptureError("remote_inbox_project_stale", 409)
            supplied = {
                "item_id": item["id"],
                "content": item["content"],
                "project_id": project["id"],
                "project_title": project["title"],
            }
        else:
            supplied = {"item_id": item["id"], "content": item["content"]}
        return supplied, state

    def stage(
        self, tool_call: ToolCall, *, session_id: str | None = None
    ) -> tuple[str, AgentInteractionResult]:
        arguments, expected_state = self._canonical_stage_arguments(tool_call)

        now = monotonic()
        with self._lock:
            self._prune(now)
            if session_id is None:
                if len(self._sessions) >= self._max_sessions:
                    raise RemoteInboxCaptureError("remote_inbox_session_capacity", 429)
                session_id = f"{_SESSION_PREFIX}{secrets.token_urlsafe(18)}"
                session = _RemoteInboxSession(session_id, now, now)
                self._sessions[session_id] = session
            else:
                session = self._session(session_id, now)
            if session.pending is not None:
                raise RemoteInboxCaptureError("remote_inbox_pending_exists", 409)
            pending = _PendingInboxAction(
                action_id=f"{_ACTION_PREFIX}{uuid.uuid4().hex}",
                tool_name=tool_call.name,
                arguments=arguments,
                expected_state=expected_state,
                created_at=now,
            )
            public = pending.public_dict()
            session.pending = pending
        return session_id, self._result(
            response="Một Inbox action đang chờ kiểm tra. Chưa có dữ liệu nào bị thay đổi.",
            pending=(public,),
            finished=False,
        )

    def pending(self, session_id: str) -> list[dict[str, Any]]:
        now = monotonic()
        with self._lock:
            session = self._session(session_id, now)
            return [session.pending.public_dict()] if session.pending is not None else []

    def approve(
        self, *, session_id: str, action_id: str, always_allow: bool
    ) -> AgentInteractionResult:
        if always_allow:
            raise RemoteInboxCaptureError("remote_always_allow_denied", 403)
        now = monotonic()
        with self._lock:
            session = self._session(session_id, now)
            pending = session.pending
            if action_id in self._consumed_receipts:
                raise RemoteInboxCaptureError("remote_inbox_receipt_consumed", 409)
            if pending is None or not secrets.compare_digest(pending.action_id, action_id):
                raise RemoteInboxCaptureError("remote_inbox_approval_not_found", 404)
            # Authority is consumed before persistence, so uncertain writes cannot replay.
            session.pending = None
            self._consumed_receipts[action_id] = now
        try:
            if pending.expected_state is not None:
                current = self._inbox.get(pending.arguments.get("item_id"))
                if (
                    current is None
                    or current["state"] != pending.expected_state
                    or current["content"] != pending.arguments.get("content")
                ):
                    raise RemoteInboxCaptureError("remote_inbox_item_stale", 409)
            if pending.tool_name == "capture_inbox_item":
                self._inbox.capture(**pending.arguments)
            elif pending.tool_name == "review_inbox_item":
                if not self._inbox.review(**pending.arguments):
                    raise RemoteInboxCaptureError("remote_inbox_write_failed", 409)
            elif pending.tool_name == "archive_inbox_item":
                if not self._inbox.archive(**pending.arguments):
                    raise RemoteInboxCaptureError("remote_inbox_write_failed", 409)
            elif pending.tool_name == "convert_inbox_to_todo":
                if self._inbox.convert_to_todo(**pending.arguments) is None:
                    raise RemoteInboxCaptureError("remote_inbox_write_failed", 409)
            elif pending.tool_name == "convert_inbox_to_note":
                if self._inbox.convert_to_note(**pending.arguments) is None:
                    raise RemoteInboxCaptureError("remote_inbox_write_failed", 409)
            elif pending.tool_name == "link_inbox_to_project":
                if not self._inbox.link_to_project(**pending.arguments):
                    raise RemoteInboxCaptureError("remote_inbox_write_failed", 409)
            else:
                raise RemoteInboxCaptureError("remote_inbox_action_invalid", 422)
        except RemoteInboxCaptureError:
            raise
        except (RuntimeError, ValueError, sqlite3.Error) as error:
            raise RemoteInboxCaptureError("remote_inbox_write_failed", 409) from error
        with self._lock:
            self._write_count += 1
            self._action_counts[pending.tool_name] = (
                self._action_counts.get(pending.tool_name, 0) + 1
            )
        return self._result(
            response="Đã ghi đúng một Inbox action sau khi bạn cho phép.",
            finished=True,
        )

    def reject(self, *, session_id: str, action_id: str) -> AgentInteractionResult:
        now = monotonic()
        with self._lock:
            session = self._session(session_id, now)
            pending = session.pending
            if action_id in self._consumed_receipts:
                raise RemoteInboxCaptureError("remote_inbox_receipt_consumed", 409)
            if pending is None or not secrets.compare_digest(pending.action_id, action_id):
                raise RemoteInboxCaptureError("remote_inbox_approval_not_found", 404)
            session.pending = None
            self._consumed_receipts[action_id] = now
        return self._result(
            response="Đã từ chối Inbox action. Dữ liệu không bị thay đổi.",
            finished=True,
        )

    @property
    def write_count(self) -> int:
        with self._lock:
            return self._write_count

    @property
    def action_counts(self) -> tuple[tuple[str, int], ...]:
        with self._lock:
            return tuple(sorted(self._action_counts.items()))


__all__ = ["RemoteInboxCaptureError", "RemoteInboxCaptureService"]
