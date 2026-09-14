"""Backend-owned classification and egress contract for context packages."""

from __future__ import annotations

import re
from enum import StrEnum
from types import MappingProxyType
from typing import Literal, Mapping

from pydantic import BaseModel, ConfigDict, Field


class ContextDataClass(StrEnum):
    COMPANY = "company"
    PERSONAL = "personal"
    PUBLIC = "public"
    LOCAL_ONLY = "local_only"


class ContextDestination(StrEnum):
    CHATGPT = "chatgpt"


class ContextEgressDecision(StrEnum):
    APPROVAL_REQUIRED = "approval_required"
    DENIED = "denied"


class ContextContractError(ValueError):
    """Fail-closed contract error containing only a stable code."""


SOURCE_ID = re.compile(r"^(todo|project|note):([\w-]{1,120})$", re.UNICODE)
REQUEST_ID = re.compile(r"^[0-9a-f]{32}$")
FINGERPRINT = re.compile(r"^[0-9a-f]{64}$")

CONTEXT_ALLOWED_FIELDS: Mapping[str, frozenset[str]] = MappingProxyType(
    {
        "todo": frozenset({"title", "description", "due_at", "status"}),
        "project": frozenset({"title", "goal", "description", "status", "due_at"}),
        "note": frozenset({"title", "content", "tags"}),
    }
)

_NOTE_CLASSIFICATION: Mapping[str, ContextDataClass] = MappingProxyType(
    {
        "public_research": ContextDataClass.PUBLIC,
        # Existing manual and Inbox notes do not carry an authoritative per-item
        # classification.  Specialist-result notes also preserve no canonical
        # input class today. Keeping all three local-only is the only safe
        # no-migration interpretation.
        "specialist_result": ContextDataClass.LOCAL_ONLY,
        "manual": ContextDataClass.LOCAL_ONLY,
        "inbox": ContextDataClass.LOCAL_ONLY,
    }
)


def parse_context_source_id(value: object) -> tuple[str, str]:
    if not isinstance(value, str):
        raise ContextContractError("context_source_id_invalid")
    match = SOURCE_ID.fullmatch(value)
    if match is None:
        raise ContextContractError("context_source_id_invalid")
    source_type, identity = match.groups()
    if source_type in {"todo", "project"} and (not identity.isascii() or not identity.isdigit()):
        raise ContextContractError("context_source_id_invalid")
    return source_type, identity


def canonical_context_classification(
    source_type: object,
    *,
    provenance_source: object = None,
    stored_data_class: object = None,
) -> ContextDataClass:
    """Classify canonical source metadata; caller labels never enter this rule."""

    if source_type == "todo":
        return ContextDataClass.PERSONAL
    if source_type == "project":
        if not isinstance(stored_data_class, str):
            return ContextDataClass.LOCAL_ONLY
        try:
            return ContextDataClass(stored_data_class)
        except ValueError:
            return ContextDataClass.LOCAL_ONLY
    if source_type == "note" and isinstance(provenance_source, str):
        return _NOTE_CLASSIFICATION.get(provenance_source, ContextDataClass.LOCAL_ONLY)
    return ContextDataClass.LOCAL_ONLY


def context_egress_decision(classification: object) -> ContextEgressDecision:
    if not isinstance(classification, ContextDataClass):
        raise ContextContractError("context_classification_invalid")
    if classification in {ContextDataClass.LOCAL_ONLY, ContextDataClass.COMPANY}:
        return ContextEgressDecision.DENIED
    return ContextEgressDecision.APPROVAL_REQUIRED


def validate_requested_fields(source_type: str, values: object) -> tuple[str, ...]:
    allowed = CONTEXT_ALLOWED_FIELDS.get(source_type)
    if allowed is None or not isinstance(values, list) or not 1 <= len(values) <= 8:
        raise ContextContractError("context_fields_invalid")
    if any(not isinstance(value, str) or value not in allowed for value in values):
        raise ContextContractError("context_fields_invalid")
    if len(set(values)) != len(values):
        raise ContextContractError("context_fields_invalid")
    return tuple(values)


__all__ = [
    "CONTEXT_ALLOWED_FIELDS",
    "FINGERPRINT",
    "REQUEST_ID",
    "ContextContractError",
    "ContextDataClass",
    "ContextDestination",
    "ContextEgressDecision",
    "canonical_context_classification",
    "context_egress_decision",
    "parse_context_source_id",
    "validate_requested_fields",
]


# Local document exchange, independent of specialist execution.
class PersonalOSModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class PersonalOSSource(PersonalOSModel):
    source_id: str = Field(min_length=1, max_length=240)
    version: str = Field(pattern=r"^[0-9a-f]{64}$")
    read_at: str = Field(min_length=1, max_length=64)


class WorkContextV1(PersonalOSModel):
    schema_version: Literal["personal_os.t08.v1"] = "personal_os.t08.v1"
    source: PersonalOSSource
    source_content: str = Field(max_length=131072)
    outcome: str = Field(min_length=1, max_length=2000)
    use: str = Field(min_length=1, max_length=1000)
    scope: str = Field(min_length=1, max_length=2000)
    acceptance: list[str] = Field(min_length=1, max_length=30)
    latest_boss_input: str = Field(min_length=1, max_length=2000)
    authoritative_inputs: list[PersonalOSSource] = Field(min_length=1, max_length=20)
    confirmed_baseline: str = Field(max_length=4000)
    expected_output: str = Field(min_length=1, max_length=2000)
    assumptions: str = Field(max_length=4000)
    decision_points: str = Field(max_length=2000)
    source_permission: Literal["LOCAL_ONLY_NO_EGRESS"] = "LOCAL_ONLY_NO_EGRESS"
    required_handoff: Literal["T11_OBSIDIAN_PROPOSAL"] = "T11_OBSIDIAN_PROPOSAL"


class WorkResultV1(PersonalOSModel):
    schema_version: Literal["personal_os.t11.v1"]
    request_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    source: PersonalOSSource
    deliverable: str = Field(min_length=1, max_length=4000)
    evidence: list[str] = Field(min_length=1, max_length=30)
    acceptance: list[str] = Field(min_length=1, max_length=30)
    assumptions: str = Field(max_length=4000)
    latest_boss_input_applied: str = Field(max_length=2000)
    outcome: Literal["DELIVERED", "PARTIAL", "BLOCKED"]
    document_state: Literal["WORKING_PROPOSAL"]
    update_state: Literal["PREPARED"]
    target_note: str = Field(min_length=1, max_length=240)
    section: str = Field(min_length=1, max_length=200)
    replacement: str = Field(max_length=32000)
    next_action: str = Field(max_length=2000)
