"""Code-owned boundary for automation/secretary integrations.

This module deliberately contains no transport, database, Markdown, approval,
or model code.  n8n and future MCP clients may only select one of these exact
operations; the Assistant API remains responsible for authentication,
canonical rereads, previews, receipts, and persistence.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import Any, Mapping


class SecretaryToolKind(StrEnum):
    READ = "read"
    PROPOSAL = "proposal"


class SecretaryDataClass(StrEnum):
    PERSONAL = "personal"
    COMPANY = "company"
    PUBLIC = "public"
    LOCAL_ONLY = "local_only"


class SecretaryContractError(ValueError):
    """Safe fail-closed error containing only a stable code."""


@dataclass(frozen=True, slots=True)
class SecretaryToolSpec:
    name: str
    kind: SecretaryToolKind
    method: str
    path_template: str
    allowed_fields: frozenset[str]
    required_fields: frozenset[str]
    allowed_data_classes: frozenset[SecretaryDataClass]
    response_item_limit: int
    response_text_limit: int

    def __post_init__(self) -> None:
        if (
            not re.fullmatch(r"secretary_[a-z0-9_]+", self.name)
            or self.method not in {"GET", "POST"}
            or not self.path_template.startswith("/")
            or "*" in self.path_template
            or not self.required_fields <= self.allowed_fields
            or not 1 <= self.response_item_limit <= 100
            or not 1 <= self.response_text_limit <= 131_072
        ):
            raise ValueError("secretary_tool_spec_invalid")


_ALL_DATA = frozenset(SecretaryDataClass)


def _spec(
    name: str,
    kind: SecretaryToolKind,
    method: str,
    path: str,
    *,
    allowed: tuple[str, ...],
    required: tuple[str, ...] = (),
    data: frozenset[SecretaryDataClass] = _ALL_DATA,
    items: int = 50,
    text: int = 32_000,
) -> SecretaryToolSpec:
    return SecretaryToolSpec(
        name=name,
        kind=kind,
        method=method,
        path_template=path,
        allowed_fields=frozenset(allowed),
        required_fields=frozenset(required),
        allowed_data_classes=data,
        response_item_limit=items,
        response_text_limit=text,
    )


# These are integration-owned API endpoints.  They are intentionally separate
# from approval endpoints: an automation client can stage but can never approve.
SECRETARY_TOOL_SPECS: tuple[SecretaryToolSpec, ...] = (
    _spec(
        "secretary_get_today",
        SecretaryToolKind.READ,
        "GET",
        "/secretary/today",
        allowed=("date", "timezone"),
        items=50,
    ),
    _spec(
        "secretary_search_memory",
        SecretaryToolKind.READ,
        "POST",
        "/secretary/memory/search",
        allowed=("query", "limit"),
        required=("query",),
        items=20,
    ),
    _spec(
        "secretary_get_project_context",
        SecretaryToolKind.READ,
        "GET",
        "/secretary/projects/{project_id}",
        allowed=("project_id", "item_limit"),
        required=("project_id",),
        items=50,
    ),
    _spec(
        "secretary_get_todos",
        SecretaryToolKind.READ,
        "GET",
        "/secretary/todos",
        allowed=("status", "limit", "offset"),
        items=50,
    ),
    _spec(
        "secretary_get_note",
        SecretaryToolKind.READ,
        "GET",
        "/secretary/notes/{slug}",
        allowed=("slug",),
        required=("slug",),
        items=1,
        text=128_000,
    ),
    _spec(
        "secretary_get_recent_work_results",
        SecretaryToolKind.READ,
        "GET",
        "/secretary/work-results",
        allowed=("state", "limit", "offset"),
        items=20,
    ),
    _spec(
        "secretary_stage_capture",
        SecretaryToolKind.PROPOSAL,
        "POST",
        "/secretary/proposals/capture",
        allowed=("client_request_id", "content", "input_type"),
        required=("client_request_id", "content"),
        items=1,
    ),
    _spec(
        "secretary_stage_todo",
        SecretaryToolKind.PROPOSAL,
        "POST",
        "/secretary/proposals/todo",
        allowed=("client_request_id", "title", "description", "due_at"),
        required=("client_request_id", "title"),
        items=1,
    ),
    _spec(
        "secretary_stage_project",
        SecretaryToolKind.PROPOSAL,
        "POST",
        "/secretary/proposals/project",
        allowed=("client_request_id", "title", "goal", "description", "due_at"),
        required=("client_request_id", "title", "goal"),
        items=1,
    ),
    _spec(
        "secretary_stage_note",
        SecretaryToolKind.PROPOSAL,
        "POST",
        "/secretary/proposals/note",
        allowed=("client_request_id", "title", "content", "tags"),
        required=("client_request_id", "title", "content"),
        items=1,
        text=128_000,
    ),
    _spec(
        "secretary_stage_work_result",
        SecretaryToolKind.PROPOSAL,
        "POST",
        "/secretary/proposals/work-result",
        allowed=("client_request_id", "execution_id"),
        required=("client_request_id", "execution_id"),
        items=1,
    ),
)

SECRETARY_TOOLS: Mapping[str, SecretaryToolSpec] = MappingProxyType(
    {spec.name: spec for spec in SECRETARY_TOOL_SPECS}
)

_HEX_32 = re.compile(r"^[0-9a-f]{32}$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TIMEZONE = re.compile(r"^[A-Za-z0-9_+./-]{1,64}$")
_SLUG = re.compile(r"^[\w-]{1,120}$", re.UNICODE)


def _text(value: object, *, code: str, minimum: int, maximum: int) -> str:
    if not isinstance(value, str):
        raise SecretaryContractError(code)
    normalized = value.strip()
    if not minimum <= len(normalized) <= maximum:
        raise SecretaryContractError(code)
    if any(ord(character) < 32 and character not in "\n\t" for character in normalized):
        raise SecretaryContractError(code)
    return normalized


def _optional_text(
    arguments: dict[str, Any],
    field: str,
    *,
    maximum: int,
) -> None:
    if field in arguments and arguments[field] is not None:
        arguments[field] = _text(
            arguments[field],
            code=f"secretary_{field}_invalid",
            minimum=0,
            maximum=maximum,
        )


def _bounded_int(value: object, *, code: str, minimum: int, maximum: int) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        raise SecretaryContractError(code)
    return value


def validate_secretary_call(
    tool_name: object,
    raw_arguments: object,
    data_class: object,
) -> tuple[SecretaryToolSpec, dict[str, Any]]:
    """Validate one exact tool call before any transport or service access."""

    if not isinstance(tool_name, str) or tool_name not in SECRETARY_TOOLS:
        raise SecretaryContractError("secretary_tool_denied")
    spec = SECRETARY_TOOLS[tool_name]
    if not isinstance(data_class, str):
        raise SecretaryContractError("secretary_data_class_invalid")
    try:
        classification = SecretaryDataClass(data_class)
    except (TypeError, ValueError):
        raise SecretaryContractError("secretary_data_class_invalid") from None
    if classification not in spec.allowed_data_classes:
        raise SecretaryContractError("secretary_data_class_denied")
    if not isinstance(raw_arguments, dict) or any(
        not isinstance(key, str) for key in raw_arguments
    ):
        raise SecretaryContractError("secretary_arguments_invalid")
    fields = frozenset(raw_arguments)
    if not spec.required_fields <= fields or not fields <= spec.allowed_fields:
        raise SecretaryContractError("secretary_arguments_invalid")
    arguments = dict(raw_arguments)

    if "client_request_id" in arguments and not (
        isinstance(arguments["client_request_id"], str)
        and _HEX_32.fullmatch(arguments["client_request_id"])
    ):
        raise SecretaryContractError("secretary_request_id_invalid")
    if "execution_id" in arguments and not (
        isinstance(arguments["execution_id"], str) and _HEX_32.fullmatch(arguments["execution_id"])
    ):
        raise SecretaryContractError("secretary_execution_id_invalid")
    if "project_id" in arguments:
        arguments["project_id"] = _bounded_int(
            arguments["project_id"],
            code="secretary_project_id_invalid",
            minimum=1,
            maximum=2**63 - 1,
        )
    for field, maximum in (("limit", spec.response_item_limit), ("item_limit", 50)):
        if field in arguments:
            arguments[field] = _bounded_int(
                arguments[field], code=f"secretary_{field}_invalid", minimum=1, maximum=maximum
            )
    if "offset" in arguments:
        arguments["offset"] = _bounded_int(
            arguments["offset"], code="secretary_offset_invalid", minimum=0, maximum=10_000
        )
    if "date" in arguments and not (
        isinstance(arguments["date"], str) and _DATE.fullmatch(arguments["date"])
    ):
        raise SecretaryContractError("secretary_date_invalid")
    if "timezone" in arguments and not (
        isinstance(arguments["timezone"], str) and _TIMEZONE.fullmatch(arguments["timezone"])
    ):
        raise SecretaryContractError("secretary_timezone_invalid")
    if "slug" in arguments and not (
        isinstance(arguments["slug"], str) and _SLUG.fullmatch(arguments["slug"])
    ):
        raise SecretaryContractError("secretary_slug_invalid")
    if "status" in arguments and arguments["status"] not in {
        "active",
        "completed",
        "archived",
        "all",
    }:
        raise SecretaryContractError("secretary_status_invalid")
    if "state" in arguments and arguments["state"] not in {
        "completed",
        "failed",
        "needs_review",
    }:
        raise SecretaryContractError("secretary_state_invalid")
    if "input_type" in arguments and arguments["input_type"] != "text":
        raise SecretaryContractError("secretary_input_type_invalid")
    arguments.setdefault("input_type", "text") if tool_name == "secretary_stage_capture" else None

    for field, maximum in (
        ("query", 500),
        ("content", 128_000 if tool_name == "secretary_stage_note" else 1_200),
        ("title", 256),
        ("goal", 1_200),
        ("description", 4_000),
        ("due_at", 64),
    ):
        if field in arguments:
            minimum = 1 if field in spec.required_fields else 0
            arguments[field] = _text(
                arguments[field],
                code=f"secretary_{field}_invalid",
                minimum=minimum,
                maximum=maximum,
            )
    if "tags" in arguments:
        tags = arguments["tags"]
        if not isinstance(tags, list) or len(tags) > 20:
            raise SecretaryContractError("secretary_tags_invalid")
        arguments["tags"] = [
            _text(tag, code="secretary_tags_invalid", minimum=1, maximum=80) for tag in tags
        ]
        if len(set(arguments["tags"])) != len(arguments["tags"]):
            raise SecretaryContractError("secretary_tags_invalid")
    _optional_text(arguments, "due_at", maximum=64)
    return spec, arguments


def secretary_can_approve(tool_name: object) -> bool:
    """Automation clients never own an approval capability."""

    return False


__all__ = [
    "SECRETARY_TOOL_SPECS",
    "SECRETARY_TOOLS",
    "SecretaryContractError",
    "SecretaryDataClass",
    "SecretaryToolKind",
    "SecretaryToolSpec",
    "secretary_can_approve",
    "validate_secretary_call",
]
