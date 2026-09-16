"""Governed, one-shot context packages for the Secretary boundary."""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import uuid
from dataclasses import dataclass, replace
from threading import RLock
from time import monotonic
from typing import Any, Mapping, Protocol

from src.core.context_exchange import (
    CONTEXT_ALLOWED_FIELDS,
    FINGERPRINT,
    REQUEST_ID,
    ContextContractError,
    ContextDataClass,
    WorkContextV1,
    ContextDestination,
    ContextEgressDecision,
    canonical_context_classification,
    context_egress_decision,
    parse_context_source_id,
    validate_requested_fields,
)
from src.core.types import AgentInteractionResult, DataClassification, SessionMode
from src.memory.repositories.project import ProjectSchemaUnavailableError
from src.memory.store import DataStore
from src.services.notes import NotesService
from src.services.projects import ProjectService
from src.services.todos import TodoService
from src.services.personal_os import PersonalOSService
from src.services.remote_knowledge_storage import RemoteKnowledgeStorageService

CONTEXT_PACKAGE_SCHEMA = "assistant_context_package.v1"
CONTEXT_RECEIPT_SCHEMA = "assistant_context_receipt.v1"
MAX_CONTEXT_FIELD_CHARS = 1_000
MAX_CONTEXT_PACKAGE_BYTES = 12_000
MAX_CONTEXT_RECORDS = 256
_TTL_SECONDS = 30 * 60
_ACTION_PREFIX = "context-egress-action-"
_SESSION_PREFIX = "context-egress-session-"
_CONTROL = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2060\u2066-\u2069\ufeff]"
)
_SENSITIVE = re.compile(
    r"(?i)(api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret|"
    r"password|authorization\s*:\s*bearer|-----BEGIN [A-Z ]*PRIVATE KEY-----|"
    r"AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{35}|"
    r"gh[pousr]_[0-9A-Za-z]{36,255}|github_pat_[0-9A-Za-z_]{20,255}|"
    r"xox(?:a|b|p|r|s)-[0-9A-Za-z-]{10,255}|"
    r"sk-(?:proj-)?[0-9A-Za-z_-]{20,255}|(?:sk|rk)_live_[0-9A-Za-z]{16,255}|"
    r"(?:npm_|pypi-|glpat-)[0-9A-Za-z_-]{16,255}|"
    r"bearer\s+[0-9A-Za-z._~+/=-]{16,255}|"
    r"eyJ[0-9A-Za-z_-]{8,}\.[0-9A-Za-z_-]{8,}\.[0-9A-Za-z_-]{8,}|"
    r"(?:https?|ssh)://[^\s/@:]+:[^\s/@]+@)"
)
_ABSOLUTE_PATH = re.compile(
    r"(?:^|[\s\"'`(])(?:"
    r"/(?:Users|home|private|var|etc|opt|tmp|Volumes|srv|mnt|root|usr|bin|sbin|lib|Library|Applications)/"
    r"|~/|[A-Za-z]:\\\\|\\\\\\\\[^\\\\\s]+\\\\[^\\\\\s]+)"
)


class ContextExchangeError(ValueError):
    def __init__(self, code: str, status_code: int) -> None:
        super().__init__(code)
        self.code = code
        self.status_code = status_code


@dataclass(frozen=True, slots=True)
class ContextSourceSnapshot:
    source_id: str
    source_type: str
    revision: str
    fingerprint: str
    classification: ContextDataClass
    provenance: Mapping[str, str]
    fields: Mapping[str, Any]
    truncated_fields: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        try:
            parsed_type, _identity = parse_context_source_id(self.source_id)
        except ContextContractError as error:
            raise ValueError("context_source_snapshot_invalid") from error
        provenance_keys = frozenset(self.provenance)
        if (
            self.source_type not in CONTEXT_ALLOWED_FIELDS
            or parsed_type != self.source_type
            or FINGERPRINT.fullmatch(self.fingerprint) is None
            or not isinstance(self.classification, ContextDataClass)
            or not isinstance(self.revision, str)
            or not 1 <= len(self.revision) <= 128
            or frozenset(self.fields) != CONTEXT_ALLOWED_FIELDS[self.source_type]
            or any(
                not isinstance(key, str) or not isinstance(value, str)
                for key, value in self.provenance.items()
            )
            or not provenance_keys
            <= {
                "canonical_owner",
                "classification_source",
                "source_type",
                "source_origin",
            }
            or self.provenance.get("canonical_owner") != "assistant_backend"
            or self.provenance.get("classification_source") != "trusted_local_rule"
            or self.provenance.get("source_type") != self.source_type
            or not set(self.truncated_fields) <= set(self.fields)
        ):
            raise ValueError("context_source_snapshot_invalid")


class ContextSourceResolver(Protocol):
    def read(self, source_id: str) -> ContextSourceSnapshot | None: ...


def _canonical_bytes(value: object) -> bytes:
    try:
        rendered = json.dumps(
            value,
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    except (TypeError, ValueError) as error:
        raise ContextExchangeError("context_source_invalid", 409) from error
    return rendered


def _fingerprint(value: object) -> str:
    return hashlib.sha256(_canonical_bytes(value)).hexdigest()


def _bounded_field(value: object) -> tuple[Any, bool]:
    if value is None:
        return None, False
    if isinstance(value, bool):
        return value, False
    if type(value) is int:
        return value, False
    if isinstance(value, str):
        return value[:MAX_CONTEXT_FIELD_CHARS], len(value) > MAX_CONTEXT_FIELD_CHARS
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        normalized = [item[:200] for item in value[:12]]
        return normalized, len(value) > 12 or any(len(item) > 200 for item in value)
    raise ContextExchangeError("context_source_invalid", 409)


class CanonicalContextSourceResolver:
    """Resolve narrow source projections without exporting path or whole stores."""

    def __init__(self, store: DataStore, notes: NotesService) -> None:
        self._store = store
        self._notes = notes

    def read(self, source_id: str) -> ContextSourceSnapshot | None:
        try:
            source_type, identity = parse_context_source_id(source_id)
        except ContextContractError as error:
            raise ContextExchangeError(str(error), 422) from None
        raw: dict[str, Any]
        provenance_source: str | None = None
        stored_data_class: str | None = None
        revision: str | None
        if source_type == "todo":
            value = TodoService(self._store).get(int(identity))
            if value is None:
                return None
            raw = {field: value.get(field) for field in CONTEXT_ALLOWED_FIELDS[source_type]}
            revision = value.get("metadata_updated_at") or value.get("created_at")
        elif source_type == "project":
            try:
                value = ProjectService(self._store).get(int(identity))
            except ProjectSchemaUnavailableError as error:
                raise ContextExchangeError("context_source_unavailable", 409) from error
            if value is None:
                return None
            raw = {field: value.get(field) for field in CONTEXT_ALLOWED_FIELDS[source_type]}
            revision = value.get("updated_at") or value.get("created_at")
            stored_data_class = value.get("data_class")
        else:
            value = self._notes.get_managed_context_source(identity)
            if value is None:
                return None
            provenance_source = value["provenance_source"]
            raw = {field: value.get(field) for field in CONTEXT_ALLOWED_FIELDS[source_type]}
            revision = value.get("updated_at") or value.get("created_at")

        classification = canonical_context_classification(
            source_type,
            provenance_source=provenance_source,
            stored_data_class=stored_data_class,
        )
        source_fingerprint = _fingerprint(
            {
                "classification": classification.value,
                "fields": raw,
                "provenance_source": provenance_source,
                "stored_data_class": stored_data_class,
                "source_id": source_id,
            }
        )
        bounded: dict[str, Any] = {}
        truncated: list[str] = []
        for field in sorted(CONTEXT_ALLOWED_FIELDS[source_type]):
            bounded[field], was_truncated = _bounded_field(raw[field])
            if was_truncated:
                truncated.append(field)
        return ContextSourceSnapshot(
            source_id=source_id,
            source_type=source_type,
            revision=(revision if isinstance(revision, str) and revision else source_fingerprint),
            fingerprint=source_fingerprint,
            classification=classification,
            provenance={
                "canonical_owner": "assistant_backend",
                "classification_source": "trusted_local_rule",
                "source_type": source_type,
                **({"source_origin": provenance_source} if provenance_source is not None else {}),
            },
            fields=bounded,
            truncated_fields=tuple(truncated),
        )


@dataclass(frozen=True, slots=True)
class ContextProposal:
    session_id: str
    pending_approval: dict[str, Any]


@dataclass(frozen=True, slots=True)
class _ExchangeRecord:
    request_fingerprint: str
    session_id: str | None = None
    action_id: str | None = None
    source: ContextSourceSnapshot | None = None
    purpose: str | None = None
    destination: ContextDestination | None = None
    requested_fields: tuple[str, ...] = ()
    caller_data_class: ContextDataClass | None = None
    package: Mapping[str, Any] | None = None
    package_fingerprint: str | None = None
    receipt_id: str | None = None
    state: str = "reserved"


def _safe_text(value: object, *, code: str, maximum: int) -> str:
    if not isinstance(value, str):
        raise ContextExchangeError(code, 422)
    normalized = value.strip()
    if not 1 <= len(normalized) <= maximum or _CONTROL.search(normalized):
        raise ContextExchangeError(code, 422)
    return normalized


def _assert_package_safe(fields: Mapping[str, Any]) -> None:
    def assert_safe_text(value: object) -> None:
        if isinstance(value, str):
            if _CONTROL.search(value):
                raise ContextExchangeError("context_unsafe_text_denied", 403)
            return
        if isinstance(value, Mapping):
            for item in value.values():
                assert_safe_text(item)
            return
        if isinstance(value, list):
            for item in value:
                assert_safe_text(item)

    assert_safe_text(fields)
    rendered = _canonical_bytes(fields).decode("utf-8")
    if _SENSITIVE.search(rendered):
        raise ContextExchangeError("context_sensitive_content_denied", 403)
    if _ABSOLUTE_PATH.search(rendered):
        raise ContextExchangeError("context_filesystem_path_denied", 403)


def _build_package(
    source: ContextSourceSnapshot,
    *,
    purpose: str,
    destination: ContextDestination,
    requested_fields: tuple[str, ...],
) -> dict[str, Any]:
    fields = {field: source.fields[field] for field in requested_fields}
    _assert_package_safe(fields)
    package = {
        "schema_version": CONTEXT_PACKAGE_SCHEMA,
        "source_id": source.source_id,
        "source_revision": source.revision,
        "source_fingerprint": source.fingerprint,
        "provenance": dict(source.provenance),
        "classification": source.classification.value,
        "purpose": purpose,
        "destination": destination.value,
        "fields": fields,
        "egress_manifest": {
            "decision": ContextEgressDecision.APPROVAL_REQUIRED.value,
            "authorization": "one_shot_receipt",
            "field_names": list(requested_fields),
            "truncated_fields": [
                field for field in requested_fields if field in source.truncated_fields
            ],
            "excludes": [
                "filesystem_paths",
                "secrets_and_credentials",
                "database_dump",
                "vault_dump",
            ],
        },
    }
    _assert_package_safe(package)
    if len(_canonical_bytes(package)) > MAX_CONTEXT_PACKAGE_BYTES:
        raise ContextExchangeError("context_package_too_large", 422)
    return package


class ContextExchangeService:
    """Stage, approve, and consume an exact package once, without persistence."""

    def __init__(self, resolver: ContextSourceResolver) -> None:
        self._resolver = resolver
        self._records: dict[str, _ExchangeRecord] = {}
        self._sessions: dict[str, tuple[float, str]] = {}
        self._lock = RLock()

    @staticmethod
    def owns_action(value: str) -> bool:
        return isinstance(value, str) and value.startswith(_ACTION_PREFIX)

    @staticmethod
    def owns_session(value: str) -> bool:
        return isinstance(value, str) and value.startswith(_SESSION_PREFIX)

    @staticmethod
    def _result(message: str) -> AgentInteractionResult:
        return AgentInteractionResult(
            response=message,
            finished=True,
            pending_approvals=(),
            run_id=uuid.uuid4().hex,
            trace_id=uuid.uuid4().hex,
            session_mode=SessionMode.LOCAL_ASSISTANT,
            effective_classification=DataClassification.LOCAL_ONLY,
        )

    def _request_fingerprint(self, values: object) -> str:
        return _fingerprint(values)

    def _reserve(self, request_id: str, fingerprint: str) -> None:
        with self._lock:
            existing = self._records.get(request_id)
            if existing is not None:
                code = (
                    "context_request_replayed"
                    if existing.request_fingerprint == fingerprint
                    else "context_request_conflict"
                )
                raise ContextExchangeError(code, 409)
            if len(self._records) >= MAX_CONTEXT_RECORDS:
                raise ContextExchangeError("context_receipt_capacity", 429)
            self._records[request_id] = _ExchangeRecord(fingerprint)

    def _release(self, request_id: str, fingerprint: str) -> None:
        with self._lock:
            current = self._records.get(request_id)
            if current is not None and current.request_fingerprint == fingerprint:
                self._records.pop(request_id, None)

    def _record_for_session(self, session_id: str) -> tuple[str, _ExchangeRecord]:
        item = self._sessions.get(session_id)
        if item is None or monotonic() - item[0] >= _TTL_SECONDS:
            self._sessions.pop(session_id, None)
            raise ContextExchangeError("context_session_not_found", 404)
        request_id = item[1]
        record = self._records.get(request_id)
        if record is None:
            raise ContextExchangeError("context_receipt_missing", 409)
        return request_id, record

    @staticmethod
    def _pending(record: _ExchangeRecord) -> dict[str, Any]:
        source = record.source
        package = record.package
        if (
            source is None
            or package is None
            or record.action_id is None
            or record.package_fingerprint is None
            or record.purpose is None
            or record.destination is None
        ):
            raise ContextExchangeError("context_preview_unavailable", 409)
        fields = package["fields"]
        presentation_fields = [
            {"label": "Nguồn", "value": source.source_id},
            {"label": "Phân loại backend", "value": source.classification.value},
            {"label": "Đích", "value": "ChatGPT qua Secretary/n8n"},
            {"label": "Mục đích", "value": record.purpose},
            *[
                {
                    "label": f"Chia sẻ: {field}",
                    "value": json.dumps(value, ensure_ascii=False, separators=(",", ":"))
                    if not isinstance(value, str)
                    else value,
                }
                for field, value in fields.items()
            ],
            {"label": "Fingerprint package", "value": record.package_fingerprint},
        ]
        if record.caller_data_class is not None:
            presentation_fields.insert(
                2,
                {
                    "label": "Nhãn caller (chỉ tham khảo)",
                    "value": record.caller_data_class.value,
                },
            )
        return {
            "id": record.action_id,
            "allow_always": False,
            "presentation": {
                "title": "Cho phép gửi Context Package này",
                "description": (
                    "Bản xem trước chưa gửi dữ liệu và chưa tạo quyền egress. "
                    "Chỉ các trường hiển thị bên dưới sẽ được đóng gói."
                ),
                "impact": (
                    "Nếu cho phép, backend tạo một receipt dùng một lần; "
                    "lần lấy package kế tiếp sẽ gửi đúng nội dung này tới ChatGPT."
                ),
                "fields": presentation_fields,
                "can_approve": True,
            },
        }

    def stage(
        self,
        *,
        client_request_id: object,
        source_id: object,
        purpose: object,
        requested_fields: object,
        destination: object,
        caller_data_class: object = None,
    ) -> ContextProposal:
        if (
            not isinstance(client_request_id, str)
            or REQUEST_ID.fullmatch(client_request_id) is None
        ):
            raise ContextExchangeError("context_request_id_invalid", 422)
        if not isinstance(destination, str) or (
            caller_data_class is not None and not isinstance(caller_data_class, str)
        ):
            raise ContextExchangeError("context_request_invalid", 422)
        try:
            source_type, _identity = parse_context_source_id(source_id)
            fields = validate_requested_fields(source_type, requested_fields)
            normalized_destination = ContextDestination(destination)
            caller_class = (
                None if caller_data_class is None else ContextDataClass(caller_data_class)
            )
        except (ContextContractError, TypeError, ValueError) as error:
            code = (
                str(error) if isinstance(error, ContextContractError) else "context_request_invalid"
            )
            raise ContextExchangeError(code, 422) from None
        normalized_purpose = _safe_text(purpose, code="context_purpose_invalid", maximum=500)
        request_fingerprint = self._request_fingerprint(
            {
                "caller_data_class": caller_class.value if caller_class else None,
                "destination": normalized_destination.value,
                "fields": fields,
                "purpose": normalized_purpose,
                "source_id": source_id,
            }
        )
        self._reserve(client_request_id, request_fingerprint)
        try:
            source = self._resolver.read(str(source_id))
            if source is None:
                raise ContextExchangeError("context_source_not_found", 404)
            decision = context_egress_decision(source.classification)
            if decision is ContextEgressDecision.DENIED:
                raise ContextExchangeError(
                    "context_company_egress_denied"
                    if source.classification is ContextDataClass.COMPANY
                    else "context_local_only_egress_denied",
                    403,
                )
            package = _build_package(
                source,
                purpose=normalized_purpose,
                destination=normalized_destination,
                requested_fields=fields,
            )
            package_fingerprint = _fingerprint(package)
            session_id = f"{_SESSION_PREFIX}{secrets.token_urlsafe(18)}"
            action_id = f"{_ACTION_PREFIX}{uuid.uuid4().hex}"
            record = _ExchangeRecord(
                request_fingerprint=request_fingerprint,
                session_id=session_id,
                action_id=action_id,
                source=source,
                purpose=normalized_purpose,
                destination=normalized_destination,
                requested_fields=fields,
                caller_data_class=caller_class,
                package=package,
                package_fingerprint=package_fingerprint,
                state="preview",
            )
            with self._lock:
                self._records[client_request_id] = record
                self._sessions[session_id] = (monotonic(), client_request_id)
            return ContextProposal(session_id, self._pending(record))
        except Exception:
            self._release(client_request_id, request_fingerprint)
            raise

    def list_pending(self) -> tuple[ContextProposal, ...]:
        with self._lock:
            sessions = tuple(self._sessions)
        proposals: list[ContextProposal] = []
        for session_id in sessions:
            try:
                _request_id, record = self._record_for_session(session_id)
            except ContextExchangeError:
                continue
            if record.state == "preview":
                proposals.append(ContextProposal(session_id, self._pending(record)))
        return tuple(proposals)

    def pending(self, session_id: str) -> list[dict[str, Any]]:
        _request_id, record = self._record_for_session(session_id)
        return [self._pending(record)] if record.state == "preview" else []

    def _reread(self, record: _ExchangeRecord) -> ContextSourceSnapshot:
        assert record.source is not None
        current = self._resolver.read(record.source.source_id)
        if current is None:
            raise ContextExchangeError("context_source_stale", 409)
        if current.classification is not record.source.classification:
            raise ContextExchangeError("context_classification_changed", 409)
        if (
            current.revision != record.source.revision
            or current.fingerprint != record.source.fingerprint
        ):
            raise ContextExchangeError("context_source_stale", 409)
        return current

    def approve(
        self,
        *,
        session_id: str,
        action_id: str,
        always_allow: bool,
    ) -> AgentInteractionResult:
        if always_allow:
            raise ContextExchangeError("context_always_allow_denied", 403)
        with self._lock:
            request_id, record = self._record_for_session(session_id)
            if record.state != "preview":
                raise ContextExchangeError("context_receipt_consumed", 409)
            if record.action_id is None or not secrets.compare_digest(record.action_id, action_id):
                raise ContextExchangeError("context_approval_not_found", 404)
            try:
                self._reread(record)
            except ContextExchangeError:
                self._records[request_id] = replace(record, state="invalid")
                raise
            self._records[request_id] = replace(
                record,
                receipt_id=uuid.uuid4().hex,
                state="approved",
            )
        return self._result(
            "Đã tạo một Context Package receipt dùng một lần; chưa gửi dữ liệu ra ngoài."
        )

    def reject(self, *, session_id: str, action_id: str) -> AgentInteractionResult:
        with self._lock:
            request_id, record = self._record_for_session(session_id)
            if record.state != "preview":
                raise ContextExchangeError("context_receipt_consumed", 409)
            if record.action_id is None or not secrets.compare_digest(record.action_id, action_id):
                raise ContextExchangeError("context_approval_not_found", 404)
            self._records[request_id] = replace(record, state="rejected")
        return self._result("Đã từ chối; không tạo package và không gửi dữ liệu.")

    def consume(
        self,
        *,
        client_request_id: object,
        expected_package_fingerprint: object,
    ) -> dict[str, Any]:
        if (
            not isinstance(client_request_id, str)
            or REQUEST_ID.fullmatch(client_request_id) is None
        ):
            raise ContextExchangeError("context_request_id_invalid", 422)
        if (
            not isinstance(expected_package_fingerprint, str)
            or FINGERPRINT.fullmatch(expected_package_fingerprint) is None
        ):
            raise ContextExchangeError("context_package_fingerprint_invalid", 422)
        with self._lock:
            record = self._records.get(client_request_id)
            if record is None:
                raise ContextExchangeError("context_receipt_not_found", 404)
            if record.state == "consumed":
                raise ContextExchangeError("context_receipt_replayed", 409)
            if record.state != "approved" or record.receipt_id is None or record.package is None:
                raise ContextExchangeError("context_receipt_not_approved", 409)
            if record.package_fingerprint != expected_package_fingerprint:
                raise ContextExchangeError("context_package_altered", 409)
            try:
                self._reread(record)
            except ContextExchangeError:
                self._records[client_request_id] = replace(record, state="invalid")
                raise
            self._records[client_request_id] = replace(record, state="consumed")
            package = dict(record.package)
            receipt_id = record.receipt_id
        return {
            "schema_version": CONTEXT_RECEIPT_SCHEMA,
            "receipt_id": receipt_id,
            "package_fingerprint": expected_package_fingerprint,
            "package": package,
        }


__all__ = [
    "CONTEXT_PACKAGE_SCHEMA",
    "CONTEXT_RECEIPT_SCHEMA",
    "CanonicalContextSourceResolver",
    "ContextExchangeError",
    "ContextExchangeService",
    "ContextProposal",
    "ContextSourceResolver",
    "ContextSourceSnapshot",
]


class PersonalOSContextExchange:
    """Local-only T08 work sessions; no export or model execution authority.

    Explicit composition only. Caller selects an allowed note and supplies work
    instructions, never source/hash/classification. Restart invalidates sessions.
    """

    def __init__(
        self, personal_os: PersonalOSService, writer: RemoteKnowledgeStorageService
    ) -> None:
        self._personal_os = personal_os
        self._writer = writer
        self._work: dict[str, tuple[float, WorkContextV1, str]] = {}
        self._lock = RLock()

    def sources(self) -> list[dict[str, str]]:
        result = []
        for path, rule in self._personal_os.rules.items():
            self._personal_os._validate(path)
            result.append(
                {"target_note": path, "section": rule.section, "permission": "LOCAL_ONLY_NO_EGRESS"}
            )
        return result

    def begin(self, target: str, fields: Mapping[str, Any], *, destination: str) -> dict[str, Any]:
        if destination != "local_human":
            raise ContextExchangeError("personal_os_egress_denied", 403)
        with self._lock:
            self._work = {k: v for k, v in self._work.items() if monotonic() - v[0] <= _TTL_SECONDS}
            if len(self._work) >= MAX_CONTEXT_RECORDS:
                raise ContextExchangeError("personal_os_context_capacity", 409)
            if set(fields) & {
                "source",
                "source_content",
                "authoritative_inputs",
                "source_permission",
                "required_handoff",
            }:
                raise ContextExchangeError("personal_os_context_authority_denied", 403)
            source = self._personal_os.read(target).source
            package = self._personal_os.context(
                target, {**fields, "authoritative_inputs": [source]}
            )
            identity = uuid.uuid4().hex
            self._work[identity] = (monotonic(), package, target)
            return {
                "work_id": identity,
                "expires_in_seconds": _TTL_SECONDS,
                "permission": "LOCAL_ONLY_NO_EGRESS",
                "context": package.model_dump(),
            }

    def status(self, work_id: str) -> dict[str, str]:
        if not re.fullmatch(r"[0-9a-f]{32}", work_id):
            raise ContextExchangeError("personal_os_context_missing_or_expired", 404)
        with self._lock:
            # Expiry releases payload and closes prepared receipts before projection.
            self._writer.list_pending_personal_os()
            receipt = self._personal_os.receipts.state(work_id)
            if receipt is not None:
                return {"state": receipt}
            item = self._work.get(work_id)
            if item is None or monotonic() - item[0] >= _TTL_SECONDS:
                self._work.pop(work_id, None)
                return {"state": "expired"}
            return {"state": "draft"}

    def finish(
        self, work_id: str, advisory: Mapping[str, Any]
    ) -> tuple[str, AgentInteractionResult]:
        from src.core.context_exchange import WorkResultV1

        with self._lock:
            item = self._work.get(work_id)
            if item is None or monotonic() - item[0] > _TTL_SECONDS:
                raise ContextExchangeError("personal_os_context_missing_or_expired", 409)
            _, package, target = item
            allowed = {
                "deliverable",
                "evidence",
                "acceptance",
                "assumptions",
                "latest_boss_input_applied",
                "outcome",
                "replacement",
                "next_action",
            }
            if set(advisory) != allowed:
                raise ContextExchangeError("personal_os_result_authority_denied", 403)
            payload = WorkResultV1.model_validate(
                {
                    **advisory,
                    "schema_version": "personal_os.t11.v1",
                    "request_id": work_id,
                    "source": package.source,
                    "target_note": target,
                    "section": self._personal_os.rules[target].section,
                    "document_state": "WORKING_PROPOSAL",
                    "update_state": "PREPARED",
                }
            )
            # Consume before staging: no uncertain operation is retried automatically.
            self._work.pop(work_id)
            return self._writer.stage_work_result(payload.model_dump())
