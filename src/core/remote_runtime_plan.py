"""Exact, offline plan contract for one bounded remote runtime session."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
from pathlib import Path
import re
from typing import Any


PLAN_SCHEMA_VERSION = "bounded_remote_runtime_plan.v1"
PLAN_PROFILE = "tailnet_work_write"
PLAN_BACKUP_REQUIREMENT = "create_and_verify_encrypted"
PLAN_SERVER = "owned_loopback_backend"
PLAN_SERVE = "owned_private_foreground"
PLAN_CLEANUP = "owned_resources_always"
PLAN_MIN_TTL_SECONDS = 60
PLAN_MAX_TTL_SECONDS = 3600
PLAN_MAX_BYTES = 16 * 1024
PLAN_DATA_SCOPES = frozenset(
    {
        "personal_work_read",
        "personal_inbox_notes_projects",
        "personal_daily_work",
    }
)
PLAN_REQUESTS = frozenset(
    {
        ("GET", "/health"),
        ("GET", "/access-capabilities"),
        ("GET", "/inbox"),
        ("GET", "/inbox/{item_id}"),
        ("GET", "/notes"),
        ("GET", "/notes/{slug}"),
        ("GET", "/projects"),
        ("POST", "/inbox/actions"),
        ("GET", "/todos"),
        ("POST", "/todos/proposals"),
        ("GET", "/calendar"),
        ("POST", "/calendar/actions"),
        ("GET", "/activity-history/schema-status"),
        ("GET", "/activity-history/review"),
        ("POST", "/activity-history/actions"),
        ("GET", "/morning-briefings"),
        ("GET", "/scheduled"),
        ("POST", "/approvals/{action_id}/approve"),
        ("POST", "/approvals/{action_id}/reject"),
    }
)
PLAN_ACTIONS = frozenset(
    {
        "capture_inbox_item",
        "review_inbox_item",
        "convert_inbox_to_note",
        "link_inbox_to_project",
        "create_todo",
        "update_todo",
        "complete_todo",
        "archive_todo",
        "restore_todo",
        "create_local_calendar_event",
        "update_local_calendar_event",
        "delete_local_calendar_event",
        "set_daily_focus_target",
        "record_focus_session",
    }
)
_FINGERPRINT = re.compile(r"[0-9a-f]{64}")


class RemoteRuntimePlanError(ValueError):
    """Stable fail-closed plan error."""


def _parse_utc(value: object, *, field: str) -> datetime:
    if not isinstance(value, str) or len(value) > 40:
        raise RemoteRuntimePlanError(f"remote_runtime_{field}_invalid")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as error:
        raise RemoteRuntimePlanError(f"remote_runtime_{field}_invalid") from error
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise RemoteRuntimePlanError(f"remote_runtime_{field}_invalid")
    return parsed


def _canonical_payload(payload: dict[str, Any]) -> bytes:
    return json.dumps(
        payload,
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def _strict_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for key, item in pairs:
        if key in value:
            raise RemoteRuntimePlanError("remote_runtime_plan_duplicate_field")
        value[key] = item
    return value


@dataclass(frozen=True, slots=True)
class RemoteRuntimePlan:
    profile: str
    port: int
    data_scope: str
    expected_requests: tuple[tuple[str, str], ...]
    expected_actions: tuple[str, ...]
    backup_requirement: str
    server: str
    serve: str
    cleanup_policy: str
    created_at: str
    expires_at: str
    ttl_seconds: int

    def __post_init__(self) -> None:
        created = _parse_utc(self.created_at, field="created_at")
        expires = _parse_utc(self.expires_at, field="expires_at")
        if (
            self.profile != PLAN_PROFILE
            or self.port != 8000
            or self.data_scope not in PLAN_DATA_SCOPES
            or self.backup_requirement != PLAN_BACKUP_REQUIREMENT
            or self.server != PLAN_SERVER
            or self.serve != PLAN_SERVE
            or self.cleanup_policy != PLAN_CLEANUP
            or not PLAN_MIN_TTL_SECONDS <= self.ttl_seconds <= PLAN_MAX_TTL_SECONDS
            or expires - created != timedelta(seconds=self.ttl_seconds)
            or not self.expected_requests
            or len(set(self.expected_requests)) != len(self.expected_requests)
            or any(request not in PLAN_REQUESTS for request in self.expected_requests)
            or any(action not in PLAN_ACTIONS for action in self.expected_actions)
        ):
            raise RemoteRuntimePlanError("remote_runtime_plan_invalid")

    def payload(self) -> dict[str, Any]:
        return {
            "backup_requirement": self.backup_requirement,
            "cleanup_policy": self.cleanup_policy,
            "created_at": self.created_at,
            "data_scope": self.data_scope,
            "expected_actions": list(self.expected_actions),
            "expected_requests": [list(item) for item in self.expected_requests],
            "expires_at": self.expires_at,
            "port": self.port,
            "profile": self.profile,
            "schema_version": PLAN_SCHEMA_VERSION,
            "serve": self.serve,
            "server": self.server,
            "ttl_seconds": self.ttl_seconds,
        }

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(_canonical_payload(self.payload())).hexdigest()

    def document(self) -> dict[str, Any]:
        return {**self.payload(), "fingerprint": self.fingerprint}

    def validate_approval(self, approved_fingerprint: object, *, now: datetime) -> None:
        if (
            not isinstance(approved_fingerprint, str)
            or _FINGERPRINT.fullmatch(approved_fingerprint) is None
            or not hmac.compare_digest(self.fingerprint, approved_fingerprint)
        ):
            raise RemoteRuntimePlanError("remote_runtime_fingerprint_mismatch")
        current = now.astimezone(timezone.utc)
        if current < _parse_utc(self.created_at, field="created_at"):
            raise RemoteRuntimePlanError("remote_runtime_plan_not_active")
        if current >= _parse_utc(self.expires_at, field="expires_at"):
            raise RemoteRuntimePlanError("remote_runtime_plan_expired")


def build_remote_runtime_plan(
    *,
    now: datetime,
    ttl_seconds: int = 900,
) -> RemoteRuntimePlan:
    created = now.astimezone(timezone.utc)
    expires = created + timedelta(seconds=ttl_seconds)
    return RemoteRuntimePlan(
        profile=PLAN_PROFILE,
        port=8000,
        data_scope="personal_work_read",
        expected_requests=(("GET", "/health"), ("GET", "/access-capabilities")),
        expected_actions=(),
        backup_requirement=PLAN_BACKUP_REQUIREMENT,
        server=PLAN_SERVER,
        serve=PLAN_SERVE,
        cleanup_policy=PLAN_CLEANUP,
        created_at=created.isoformat(),
        expires_at=expires.isoformat(),
        ttl_seconds=ttl_seconds,
    )


def build_inbox_knowledge_runtime_plan(
    *,
    now: datetime,
    ttl_seconds: int = 900,
    include_sample_setup: bool = False,
) -> RemoteRuntimePlan:
    """Build the exact Phase 22 two-conversion runtime plan offline."""

    created = now.astimezone(timezone.utc)
    expires = created + timedelta(seconds=ttl_seconds)
    return RemoteRuntimePlan(
        profile=PLAN_PROFILE,
        port=8000,
        data_scope="personal_inbox_notes_projects",
        expected_requests=(
            ("GET", "/health"),
            ("GET", "/access-capabilities"),
            ("GET", "/inbox"),
            ("GET", "/projects"),
            ("GET", "/notes"),
            ("GET", "/notes/{slug}"),
            ("POST", "/inbox/actions"),
            ("POST", "/approvals/{action_id}/approve"),
            ("POST", "/approvals/{action_id}/reject"),
        ),
        expected_actions=(
            (
                "capture_inbox_item",
                "capture_inbox_item",
                "review_inbox_item",
                "review_inbox_item",
                "convert_inbox_to_note",
                "link_inbox_to_project",
            )
            if include_sample_setup
            else ("convert_inbox_to_note", "link_inbox_to_project")
        ),
        backup_requirement=PLAN_BACKUP_REQUIREMENT,
        server=PLAN_SERVER,
        serve=PLAN_SERVE,
        cleanup_policy=PLAN_CLEANUP,
        created_at=created.isoformat(),
        expires_at=expires.isoformat(),
        ttl_seconds=ttl_seconds,
    )


def build_mobile_daily_work_runtime_plan(
    *,
    now: datetime,
    ttl_seconds: int = 1800,
    resume_after_todo_checkpoint: bool = False,
) -> RemoteRuntimePlan:
    """Build the exact Phase 23 representative-write live plan offline."""

    created = now.astimezone(timezone.utc)
    expires = created + timedelta(seconds=ttl_seconds)
    return RemoteRuntimePlan(
        profile=PLAN_PROFILE,
        port=8000,
        data_scope="personal_daily_work",
        expected_requests=(
            ("GET", "/health"),
            ("GET", "/access-capabilities"),
            ("GET", "/todos"),
            ("POST", "/todos/proposals"),
            ("GET", "/calendar"),
            ("POST", "/calendar/actions"),
            ("GET", "/activity-history/schema-status"),
            ("GET", "/activity-history/review"),
            ("POST", "/activity-history/actions"),
            ("GET", "/morning-briefings"),
            ("GET", "/scheduled"),
            ("GET", "/projects"),
            ("GET", "/notes"),
            ("GET", "/inbox"),
            ("POST", "/approvals/{action_id}/approve"),
            ("POST", "/approvals/{action_id}/reject"),
        ),
        expected_actions=(
            (
                "create_local_calendar_event",
                "update_local_calendar_event",
                "delete_local_calendar_event",
                "set_daily_focus_target",
                "record_focus_session",
            )
            if resume_after_todo_checkpoint
            else (
                "create_todo",
                "update_todo",
                "complete_todo",
                "archive_todo",
                "restore_todo",
                "create_local_calendar_event",
                "update_local_calendar_event",
                "delete_local_calendar_event",
                "set_daily_focus_target",
                "record_focus_session",
            )
        ),
        backup_requirement=PLAN_BACKUP_REQUIREMENT,
        server=PLAN_SERVER,
        serve=PLAN_SERVE,
        cleanup_policy=PLAN_CLEANUP,
        created_at=created.isoformat(),
        expires_at=expires.isoformat(),
        ttl_seconds=ttl_seconds,
    )


def write_remote_runtime_plan(path: Path, plan: RemoteRuntimePlan) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        with target.open("xb") as stream:
            stream.write(_canonical_payload(plan.document()) + b"\n")
    except FileExistsError as error:
        raise RemoteRuntimePlanError("remote_runtime_plan_output_exists") from error
    target.chmod(0o600)


def load_remote_runtime_plan(path: Path) -> RemoteRuntimePlan:
    source = Path(path)
    if source.is_symlink() or not source.is_file():
        raise RemoteRuntimePlanError("remote_runtime_plan_file_invalid")
    raw = source.read_bytes()
    if not 1 <= len(raw) <= PLAN_MAX_BYTES:
        raise RemoteRuntimePlanError("remote_runtime_plan_file_invalid")
    try:
        value = json.loads(raw, object_pairs_hook=_strict_object)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise RemoteRuntimePlanError("remote_runtime_plan_json_invalid") from error
    expected = {
        "backup_requirement",
        "cleanup_policy",
        "created_at",
        "data_scope",
        "expected_actions",
        "expected_requests",
        "expires_at",
        "fingerprint",
        "port",
        "profile",
        "schema_version",
        "serve",
        "server",
        "ttl_seconds",
    }
    if not isinstance(value, dict) or set(value) != expected:
        raise RemoteRuntimePlanError("remote_runtime_plan_fields_invalid")
    if value["schema_version"] != PLAN_SCHEMA_VERSION:
        raise RemoteRuntimePlanError("remote_runtime_plan_schema_invalid")
    try:
        requests = tuple(tuple(item) for item in value["expected_requests"])
        actions = tuple(value["expected_actions"])
        plan = RemoteRuntimePlan(
            profile=value["profile"],
            port=value["port"],
            data_scope=value["data_scope"],
            expected_requests=requests,
            expected_actions=actions,
            backup_requirement=value["backup_requirement"],
            server=value["server"],
            serve=value["serve"],
            cleanup_policy=value["cleanup_policy"],
            created_at=value["created_at"],
            expires_at=value["expires_at"],
            ttl_seconds=value["ttl_seconds"],
        )
    except (TypeError, RemoteRuntimePlanError) as error:
        raise RemoteRuntimePlanError("remote_runtime_plan_invalid") from error
    fingerprint = value["fingerprint"]
    if (
        not isinstance(fingerprint, str)
        or _FINGERPRINT.fullmatch(fingerprint) is None
        or not hmac.compare_digest(plan.fingerprint, fingerprint)
    ):
        raise RemoteRuntimePlanError("remote_runtime_plan_tampered")
    return plan
