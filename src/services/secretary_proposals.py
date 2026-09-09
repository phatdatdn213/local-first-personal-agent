"""Proposal-only coordinator for n8n and future secretary clients."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from threading import RLock
from typing import Any

from src.core.secretary_contract import (
    SecretaryContractError,
    SecretaryDataClass,
    validate_secretary_call,
)
from src.core.types import ToolCall
from src.services.projects import ProjectService
from src.services.remote_inbox_capture import (
    RemoteInboxCaptureError,
    RemoteInboxCaptureService,
)
from src.services.remote_knowledge_storage import (
    RemoteKnowledgeStorageError,
    RemoteKnowledgeStorageService,
)
from src.services.remote_project_write import (
    RemoteProjectWriteError,
    RemoteProjectWriteService,
)
from src.services.remote_todo_write import RemoteTodoWriteError, RemoteTodoWriteService

SECRETARY_PROPOSAL_MAX_RECEIPTS = 256


class SecretaryProposalError(ValueError):
    def __init__(self, code: str, status_code: int) -> None:
        super().__init__(code)
        self.code = code
        self.status_code = status_code


@dataclass(frozen=True, slots=True)
class SecretaryProposal:
    session_id: str
    pending_approval: dict[str, Any]


@dataclass(frozen=True, slots=True)
class _RequestReceipt:
    fingerprint: str


class SecretaryProposalService:
    """Stage exact domain proposals; deliberately exposes no approve method."""

    def __init__(
        self,
        *,
        inbox_writer: RemoteInboxCaptureService,
        todo_writer: RemoteTodoWriteService,
        projects: ProjectService,
        project_writer: RemoteProjectWriteService,
        knowledge_writer: RemoteKnowledgeStorageService,
    ) -> None:
        self._inbox_writer = inbox_writer
        self._todo_writer = todo_writer
        self._projects = projects
        self._project_writer = project_writer
        self._knowledge_writer = knowledge_writer
        self._receipts: dict[str, _RequestReceipt] = {}
        self._pending_sessions: dict[str, str] = {}
        self._lock = RLock()

    def _reserve(self, request_id: str, tool_name: str, arguments: dict[str, Any]) -> str:
        canonical = json.dumps(
            [tool_name, arguments],
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        fingerprint = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        with self._lock:
            existing = self._receipts.get(request_id)
            if existing is not None:
                code = (
                    "secretary_request_replayed"
                    if existing.fingerprint == fingerprint
                    else "secretary_request_conflict"
                )
                raise SecretaryProposalError(code, 409)
            if len(self._receipts) >= SECRETARY_PROPOSAL_MAX_RECEIPTS:
                raise SecretaryProposalError("secretary_receipt_capacity", 429)
            # Reserve before delegating to a domain service.  This closes the
            # check-then-stage race for concurrent deliveries with one request id.
            self._receipts[request_id] = _RequestReceipt(fingerprint)
        return fingerprint

    def _release_reservation(self, request_id: str, fingerprint: str) -> None:
        with self._lock:
            current = self._receipts.get(request_id)
            if current is not None and current.fingerprint == fingerprint:
                self._receipts.pop(request_id, None)

    def _bind_pending_session(self, request_id: str, session_id: str) -> None:
        with self._lock:
            if request_id not in self._receipts:
                raise SecretaryProposalError("secretary_receipt_missing", 409)
            self._pending_sessions[request_id] = session_id

    def _pending_for_session(self, session_id: str) -> list[dict[str, Any]]:
        if self._inbox_writer.owns_session(session_id):
            return self._inbox_writer.pending(session_id)
        if self._todo_writer.owns_session(session_id):
            return self._todo_writer.pending(session_id)
        if self._project_writer.owns_session(session_id):
            return self._project_writer.pending(session_id)
        if self._knowledge_writer.owns_session(session_id):
            return self._knowledge_writer.pending(session_id)
        return []

    def list_pending(self) -> tuple[SecretaryProposal, ...]:
        """Return only still-live previews staged through this coordinator."""

        with self._lock:
            sessions = tuple(self._pending_sessions.items())
        active: list[SecretaryProposal] = []
        inactive: list[tuple[str, str]] = []
        for request_id, session_id in sessions:
            try:
                pending = self._pending_for_session(session_id)
            except (
                RemoteInboxCaptureError,
                RemoteTodoWriteError,
                RemoteProjectWriteError,
                RemoteKnowledgeStorageError,
            ):
                pending = []
            if len(pending) == 1:
                active.append(self._proposal(session_id, tuple(pending)))
            else:
                inactive.append((request_id, session_id))
        if inactive:
            with self._lock:
                for request_id, session_id in inactive:
                    if self._pending_sessions.get(request_id) == session_id:
                        self._pending_sessions.pop(request_id, None)
        return tuple(active)

    @staticmethod
    def _proposal(session_id: str, pending: tuple[dict[str, Any], ...]) -> SecretaryProposal:
        if len(pending) != 1:
            raise SecretaryProposalError("secretary_preview_unavailable", 409)
        return SecretaryProposal(session_id, pending[0])

    async def stage(
        self,
        tool_name: str,
        raw_arguments: dict[str, Any],
        *,
        data_class: SecretaryDataClass,
    ) -> SecretaryProposal:
        try:
            spec, arguments = validate_secretary_call(tool_name, raw_arguments, data_class)
        except SecretaryContractError as error:
            raise SecretaryProposalError(str(error), 422) from None
        if spec.kind.value != "proposal":
            raise SecretaryProposalError("secretary_proposal_tool_denied", 403)
        request_id = arguments.pop("client_request_id")
        fingerprint = self._reserve(request_id, tool_name, arguments)

        try:
            if tool_name == "secretary_stage_capture":
                session_id, result = self._inbox_writer.stage(
                    ToolCall(
                        id=f"secretary-{request_id}",
                        name="capture_inbox_item",
                        arguments={
                            "input_type": arguments["input_type"],
                            "content": arguments["content"],
                        },
                    )
                )
            elif tool_name == "secretary_stage_todo":
                session_id, result = self._todo_writer.stage(
                    action="create_todo",
                    title=arguments["title"],
                    description=arguments.get("description", ""),
                    due_at=arguments.get("due_at"),
                )
            elif tool_name == "secretary_stage_project":
                values = self._projects.normalize_project_values(
                    title=arguments["title"],
                    goal=arguments["goal"],
                    description=arguments.get("description", ""),
                    due_at=arguments.get("due_at"),
                )
                session_id, result = self._project_writer.stage(
                    ToolCall(
                        id=f"secretary-{request_id}",
                        name="create_project",
                        arguments={
                            key: value for key, value in values.items() if value is not None
                        },
                    )
                )
            elif tool_name == "secretary_stage_note":
                session_id, result = self._knowledge_writer.stage_manual(
                    request_id=request_id,
                    title=arguments["title"],
                    content=arguments["content"],
                    tags=arguments.get("tags", []),
                    session_id=None,
                )
            elif tool_name == "secretary_stage_work_result":
                session_id, result = await self._knowledge_writer.stage_specialist(
                    arguments["execution_id"],
                    session_id=None,
                )
            else:
                raise SecretaryProposalError("secretary_proposal_tool_denied", 403)
            proposal = self._proposal(session_id, result.pending_approvals)
            self._bind_pending_session(request_id, session_id)
            return proposal
        except (
            RemoteInboxCaptureError,
            RemoteTodoWriteError,
            RemoteProjectWriteError,
            RemoteKnowledgeStorageError,
        ) as error:
            self._release_reservation(request_id, fingerprint)
            raise SecretaryProposalError(error.code, error.status_code) from None
        except Exception:
            # A deterministic validation/staging failure may be corrected and
            # resubmitted.  A successful stage remains permanently reserved.
            self._release_reservation(request_id, fingerprint)
            raise


__all__ = ["SecretaryProposal", "SecretaryProposalError", "SecretaryProposalService"]
