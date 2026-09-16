"""Approval-once storage workflows for managed Markdown knowledge."""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import uuid
from dataclasses import dataclass
from time import monotonic
from typing import Any, Awaitable, Callable, Mapping

from src.core.types import AgentInteractionResult, DataClassification, SessionMode
from src.services.managed_markdown import VaultHealthScanner
from src.services.notes import NotesService
from src.services.personal_os import PersonalOSService, PersonalOSError

_ID = re.compile(r"^[0-9a-f]{32}$")
_ACTION_PREFIX = "remote-knowledge-action-"
_SESSION_PREFIX = "remote-knowledge-session-"
_TTL = 30 * 60
_TITLES = {
    "learning_plan": "Kết quả Cố vấn",
    "language_practice": "Kết quả Luyện ngoại ngữ",
    "email_draft": "Bản nháp email",
    "public_research": "Kết quả nghiên cứu",
    "personal_research": "Kết quả nghiên cứu cá nhân",
}


class RemoteKnowledgeStorageError(ValueError):
    def __init__(self, code: str, status_code: int) -> None:
        super().__init__(code)
        self.code = code
        self.status_code = status_code


def _canonical_result(execution: object) -> tuple[str, str, str, list[str]]:
    if not isinstance(execution, Mapping):
        raise RemoteKnowledgeStorageError("specialist_execution_invalid", 409)
    execution_id = execution.get("execution_id")
    workflow = execution.get("workflow")
    result = execution.get("result")
    if (
        not isinstance(execution_id, str)
        or not _ID.fullmatch(execution_id)
        or execution.get("state") != "completed"
        or workflow not in _TITLES
        or not isinstance(result, Mapping)
        or not isinstance(result.get("schema_version"), str)
        or not result["schema_version"].endswith(".v1")
    ):
        raise RemoteKnowledgeStorageError("specialist_result_not_eligible", 409)
    if workflow == "personal_research":
        provenance = result.get("provenance")
        if (
            result.get("schema_version") != "personal_research_result.v1"
            or set(result) != {"schema_version", "summary", "claims", "sources", "provenance"}
            or not isinstance(provenance, Mapping)
            or set(provenance) != {"request_id", "specialist_id", "channel", "result_sha256"}
            or provenance.get("request_id") != execution_id
            or provenance.get("specialist_id") != execution.get("specialist_id")
            or provenance.get("channel") != execution.get("execution_channel")
        ):
            raise RemoteKnowledgeStorageError("specialist_result_provenance_invalid", 409)
    raw = json.dumps(
        result,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    if len(raw.encode("utf-8")) > 96_000:
        raise RemoteKnowledgeStorageError("specialist_result_too_large", 422)
    fingerprint = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    pretty = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2, sort_keys=True)
    content = f"# {_TITLES[workflow]}\n\n```json\n{pretty}\n```"
    return execution_id, fingerprint, content, ["specialist", str(workflow)]


@dataclass(slots=True)
class _Pending:
    action_id: str
    kind: str
    identity: str
    fingerprint: str
    title: str
    content: str
    tags: list[str]
    review: tuple[tuple[str, str], ...] = ()
    before: str = ""
    after: str = ""
    target: str = ""

    def public(self) -> dict[str, Any]:
        source = {
            "specialist": "Kết quả Trợ lý chuyên môn",
            "manual": "Secretary",
            "metadata": "Obsidian",
            "personal_os": "Personal OS",
        }[self.kind]
        return {
            "id": self.action_id,
            "allow_always": False,
            "presentation": {
                "title": (
                    "Lưu kết quả này vào Kiến thức"
                    if self.kind == "specialist"
                    else (
                        "Lưu ghi chú vào Kiến thức"
                        if self.kind == "manual"
                        else (
                            "Áp dụng đề xuất Personal OS"
                            if self.kind == "personal_os"
                            else "Cập nhật metadata ghi chú"
                        )
                    )
                ),
                "description": (
                    "Bản xem trước chưa sửa note trong Personal OS."
                    if self.kind == "personal_os"
                    else "Bản xem trước chưa thay đổi file hoặc SQLite."
                ),
                "impact": (
                    "Tạo đúng một ghi chú managed."
                    if self.kind in {"specialist", "manual"}
                    else (
                        "Sửa đúng section theo diff; giữ recovery copy và đọc lại."
                        if self.kind == "personal_os"
                        else "Chỉ cập nhật title và tag trong SQLite."
                    )
                ),
                "fields": [
                    {"label": "Tiêu đề", "value": self.title},
                    *([] if self.kind == "personal_os" else [{"label": "Nguồn", "value": source}]),
                    *({"label": label, "value": value} for label, value in self.review),
                    *(
                        []
                        if self.kind == "personal_os"
                        else [{"label": "Tag", "value": ", ".join(self.tags)}]
                    ),
                    *(
                        [
                            {
                                "label": "Base SHA-256",
                                "value": self.target + "\n" + self.fingerprint,
                                "detail": True,
                            },
                            {"label": "Exact diff", "value": self.content, "format": "diff"},
                            {
                                "label": "Trước",
                                "value": self.before,
                                "format": "diff",
                                "detail": True,
                            },
                            {"label": "Sau", "value": self.after, "format": "diff", "detail": True},
                        ]
                        if self.kind == "personal_os"
                        else []
                    ),
                ],
                "can_approve": True,
            },
        }


class RemoteKnowledgeStorageService:
    def __init__(
        self,
        notes: NotesService,
        scanner: VaultHealthScanner,
        get_execution: Callable[[str], Awaitable[dict[str, Any]]],
        personal_os: PersonalOSService | None = None,
    ) -> None:
        self._personal_os = personal_os
        self._notes = notes
        self._scanner = scanner
        self._get_execution = get_execution
        self._sessions: dict[str, tuple[float, _Pending | None]] = {}
        self._expired: dict[str, None] = {}
        self._consumed: set[str] = set()
        self._pending_specialist_identities: set[str] = set()

    @staticmethod
    def owns_action(value: str) -> bool:
        return isinstance(value, str) and value.startswith(_ACTION_PREFIX)

    @staticmethod
    def owns_session(value: str) -> bool:
        return isinstance(value, str) and value.startswith(_SESSION_PREFIX)

    @staticmethod
    def _result(message: str, *, pending: _Pending | None = None) -> AgentInteractionResult:
        return AgentInteractionResult(
            response=message,
            finished=pending is None,
            pending_approvals=(() if pending is None else (pending.public(),)),
            run_id=uuid.uuid4().hex,
            trace_id=uuid.uuid4().hex,
            session_mode=SessionMode.LOCAL_ASSISTANT,
            effective_classification=DataClassification.LOCAL_ONLY,
        )

    def _session(self, session_id: str) -> _Pending | None:
        item = self._sessions.get(session_id)
        if item is None and session_id in self._expired:
            raise RemoteKnowledgeStorageError("personal_os_expired", 410)
        if item is None or monotonic() - item[0] >= _TTL:
            self._sessions.pop(session_id, None)
            if item is not None and item[1] is not None and item[1].kind == "personal_os":
                self._expired[session_id] = None
                if len(self._expired) > 256:
                    self._expired.pop(next(iter(self._expired)))
                if self._personal_os is not None:
                    try:
                        self._personal_os.reject(item[1].identity)
                    except PersonalOSError:
                        raise RemoteKnowledgeStorageError(
                            "personal_os_apply_needs_review", 409
                        ) from None
                raise RemoteKnowledgeStorageError("personal_os_expired", 410)
            if item is not None and item[1] is not None and item[1].kind == "specialist":
                self._pending_specialist_identities.discard(item[1].identity)
            raise RemoteKnowledgeStorageError("knowledge_session_not_found", 404)
        return item[1]

    async def stage_specialist(
        self, execution_id: str, *, session_id: str | None
    ) -> tuple[str, AgentInteractionResult]:
        if not _ID.fullmatch(execution_id):
            raise RemoteKnowledgeStorageError("specialist_execution_invalid", 404)
        execution = await self._get_execution(execution_id)
        identity, fingerprint, content, tags = _canonical_result(execution)
        if self._notes.get(f"specialist-{identity}") is not None:
            raise RemoteKnowledgeStorageError("specialist_result_already_saved", 409)
        if identity in self._pending_specialist_identities:
            raise RemoteKnowledgeStorageError("specialist_result_proposal_exists", 409)
        title = _TITLES[str(execution["workflow"])]
        if session_id is None or not self.owns_session(session_id):
            session_id = f"{_SESSION_PREFIX}{secrets.token_urlsafe(18)}"
        elif self._session(session_id) is not None:
            raise RemoteKnowledgeStorageError("knowledge_pending_exists", 409)
        pending = _Pending(
            f"{_ACTION_PREFIX}{uuid.uuid4().hex}",
            "specialist",
            identity,
            fingerprint,
            title,
            content,
            tags,
        )
        self._sessions[session_id] = (monotonic(), pending)
        self._pending_specialist_identities.add(identity)
        return session_id, self._result("Đã tạo preview; chưa ghi dữ liệu.", pending=pending)

    def stage_manual(
        self,
        *,
        request_id: str,
        title: str,
        content: str,
        tags: list[str],
        session_id: str | None,
    ) -> tuple[str, AgentInteractionResult]:
        if not _ID.fullmatch(request_id):
            raise RemoteKnowledgeStorageError("secretary_request_invalid", 422)
        if self._notes.get(f"secretary-{request_id}") is not None:
            raise RemoteKnowledgeStorageError("secretary_note_already_saved", 409)
        normalized_title = title.strip()
        normalized_content = content.strip()
        if not 1 <= len(normalized_title) <= 256 or not 1 <= len(normalized_content) <= 128_000:
            raise RemoteKnowledgeStorageError("secretary_note_invalid", 422)
        if (
            not isinstance(tags, list)
            or len(tags) > 20
            or any(not isinstance(tag, str) or not 1 <= len(tag.strip()) <= 80 for tag in tags)
        ):
            raise RemoteKnowledgeStorageError("secretary_note_invalid", 422)
        normalized_tags = [tag.strip() for tag in tags]
        raw = json.dumps(
            [normalized_title, normalized_content, normalized_tags],
            ensure_ascii=False,
            separators=(",", ":"),
        )
        fingerprint = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        if session_id is None or not self.owns_session(session_id):
            session_id = f"{_SESSION_PREFIX}{secrets.token_urlsafe(18)}"
        elif self._session(session_id) is not None:
            raise RemoteKnowledgeStorageError("knowledge_pending_exists", 409)
        pending = _Pending(
            f"{_ACTION_PREFIX}{uuid.uuid4().hex}",
            "manual",
            request_id,
            fingerprint,
            normalized_title,
            normalized_content,
            normalized_tags,
        )
        self._sessions[session_id] = (monotonic(), pending)
        return session_id, self._result(
            "Đã tạo preview ghi chú; chưa ghi dữ liệu.", pending=pending
        )

    def list_pending_personal_os(self) -> tuple[tuple[str, dict[str, Any]], ...]:
        """Project only live Personal OS previews into the local approval inbox."""
        active = []
        for session_id in tuple(self._sessions):
            try:
                pending = self._session(session_id)
            except RemoteKnowledgeStorageError:
                continue
            if pending is not None and pending.kind == "personal_os":
                active.append((session_id, pending.public()))
        return tuple(active)

    def stage_work_result(self, payload: Mapping[str, Any]) -> tuple[str, AgentInteractionResult]:
        if self._personal_os is None:
            raise RemoteKnowledgeStorageError("personal_os_disabled", 403)
        self.list_pending_personal_os()
        patch = self._personal_os.preview(payload)
        session_id = f"{_SESSION_PREFIX}{secrets.token_urlsafe(18)}"
        pending = _Pending(
            f"{_ACTION_PREFIX}{uuid.uuid4().hex}",
            "personal_os",
            patch.request_id,
            patch.source.version,
            patch.target.rsplit("/", 1)[-1],
            patch.diff,
            [],
            patch.review,
            patch.before.decode(),
            patch.after.decode(),
            patch.target,
        )
        self._sessions[session_id] = (monotonic(), pending)
        return session_id, self._result("PREPARED; vault chưa thay đổi.", pending=pending)

    def stage_metadata_review(
        self, *, slug: str, fingerprint: str, session_id: str | None
    ) -> tuple[str, AgentInteractionResult]:
        report = self._scanner.scan()
        item = next((value for value in report.items if value["slug"] == slug), None)
        if (
            item is None
            or item["status"] != "metadata_review_required"
            or item["fingerprint"] != fingerprint
            or not isinstance(item["candidate_title"], str)
            or not isinstance(item["candidate_tags"], list)
        ):
            raise RemoteKnowledgeStorageError("note_revision_stale", 409)
        if session_id is None or not self.owns_session(session_id):
            session_id = f"{_SESSION_PREFIX}{secrets.token_urlsafe(18)}"
        elif self._session(session_id) is not None:
            raise RemoteKnowledgeStorageError("knowledge_pending_exists", 409)
        pending = _Pending(
            f"{_ACTION_PREFIX}{uuid.uuid4().hex}",
            "metadata",
            slug,
            fingerprint,
            item["candidate_title"],
            "",
            list(item["candidate_tags"]),
        )
        self._sessions[session_id] = (monotonic(), pending)
        return session_id, self._result(
            "Đã tạo preview metadata; SQLite chưa thay đổi.", pending=pending
        )

    def pending(self, session_id: str) -> list[dict[str, Any]]:
        pending = self._session(session_id)
        return [] if pending is None else [pending.public()]

    async def approve(
        self, *, session_id: str, action_id: str, always_allow: bool
    ) -> AgentInteractionResult:
        if always_allow:
            raise RemoteKnowledgeStorageError("remote_always_allow_denied", 403)
        pending = self._session(session_id)
        if action_id in self._consumed:
            raise RemoteKnowledgeStorageError("knowledge_receipt_consumed", 409)
        if pending is None or not secrets.compare_digest(pending.action_id, action_id):
            raise RemoteKnowledgeStorageError("knowledge_approval_not_found", 404)
        self._sessions[session_id] = (monotonic(), None)
        self._consumed.add(action_id)
        if pending.kind == "specialist":
            self._pending_specialist_identities.discard(pending.identity)
        if pending.kind == "personal_os":
            if self._personal_os is None:
                raise RemoteKnowledgeStorageError("personal_os_disabled", 403)
            try:
                state = self._personal_os.apply_approved(pending.identity)
            except PersonalOSError as error:
                raise RemoteKnowledgeStorageError(str(error), 409) from None
            return self._result(state)
        if pending.kind == "metadata":
            report = self._scanner.scan()
            current = next(
                (value for value in report.items if value["slug"] == pending.identity), None
            )
            if current is None or current["fingerprint"] != pending.fingerprint:
                raise RemoteKnowledgeStorageError("note_revision_stale", 409)
            if not self._notes.update_metadata_from_scan(
                slug=pending.identity,
                title=pending.title,
                tags=pending.tags,
            ):
                raise RemoteKnowledgeStorageError("note_metadata_write_failed", 409)
            return self._result("Đã cập nhật metadata sau khi bạn cho phép.")
        if pending.kind == "manual":
            try:
                self._notes.create_secretary_note(
                    request_id=pending.identity,
                    title=pending.title,
                    content=pending.content,
                    tags=pending.tags,
                )
            except (RuntimeError, ValueError) as error:
                code = (
                    str(error)
                    if str(error).startswith("secretary_")
                    else "secretary_note_write_failed"
                )
                raise RemoteKnowledgeStorageError(code, 409) from error
            return self._result("Đã lưu đúng một ghi chú Secretary vào Kiến thức.")
        execution = await self._get_execution(pending.identity)
        _, fingerprint, _, _ = _canonical_result(execution)
        if fingerprint != pending.fingerprint:
            raise RemoteKnowledgeStorageError("specialist_result_stale", 409)
        try:
            self._notes.create_specialist_result(
                execution_id=pending.identity,
                title=pending.title,
                content=pending.content,
                tags=pending.tags,
            )
        except (RuntimeError, ValueError) as error:
            code = (
                str(error)
                if str(error).startswith("specialist_")
                else "specialist_note_write_failed"
            )
            raise RemoteKnowledgeStorageError(code, 409) from error
        return self._result("Đã lưu đúng một kết quả vào Kiến thức.")

    def reject(self, *, session_id: str, action_id: str) -> AgentInteractionResult:
        pending = self._session(session_id)
        if action_id in self._consumed:
            raise RemoteKnowledgeStorageError("knowledge_receipt_consumed", 409)
        if pending is None or not secrets.compare_digest(pending.action_id, action_id):
            raise RemoteKnowledgeStorageError("knowledge_approval_not_found", 404)
        self._sessions[session_id] = (monotonic(), None)
        self._consumed.add(action_id)
        if pending.kind == "specialist":
            self._pending_specialist_identities.discard(pending.identity)
        if pending.kind == "personal_os" and self._personal_os is not None:
            try:
                self._personal_os.reject(pending.identity)
            except PersonalOSError as error:
                raise RemoteKnowledgeStorageError(str(error), 409) from None
        return self._result("Đã từ chối; dữ liệu không thay đổi.")
