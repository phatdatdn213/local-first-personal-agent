"""Deterministic Mentor-result projection into reviewable Todo proposals."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from src.core.mentor_todo_identity import MENTOR_TODO_SOURCE_PREFIX
from src.core.todo_request import MAX_TODO_TITLE_CHARS
from src.services.todos import normalize_todo_timestamp

MAX_MENTOR_TODO_PROPOSALS = 8
_EXECUTION_ID = re.compile(r"^[0-9a-f]{32}$")
_STAGE_ID = re.compile(r"^p[1-8]$")


class MentorTodoProposalError(ValueError):
    """Stable failure that never includes Mentor result text."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class MentorTodoSelection:
    stage_id: str
    activity_index: int
    due_at: str | None = None


@dataclass(frozen=True)
class MentorTodoProposal:
    title: str
    description: str
    due_at: str | None
    source_identity: str
    execution_id: str
    stage_id: str
    activity_index: int

    def to_mapping(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "description": self.description,
            "due_at": self.due_at,
            "source_identity": self.source_identity,
            "source": {
                "execution_id": self.execution_id,
                "stage_id": self.stage_id,
                "activity_index": self.activity_index,
            },
        }


def _bounded_text(value: object, *, maximum_bytes: int) -> str:
    if not isinstance(value, str):
        raise MentorTodoProposalError("mentor_result_invalid")
    normalized = " ".join(value.split())
    if (
        not normalized
        or len(normalized.encode("utf-8")) > maximum_bytes
        or any(unicodedata.category(character) in {"Cc", "Cf", "Cs"} for character in normalized)
    ):
        raise MentorTodoProposalError("mentor_result_invalid")
    return normalized


def _validated_stages(result: object) -> dict[str, Mapping[str, Any]]:
    if not isinstance(result, Mapping) or result.get("schema_version") != (
        "learning_plan_result.v1"
    ):
        raise MentorTodoProposalError("mentor_result_not_eligible")
    stages = result.get("stages")
    if not isinstance(stages, list) or not 1 <= len(stages) <= 8:
        raise MentorTodoProposalError("mentor_result_invalid")
    indexed: dict[str, Mapping[str, Any]] = {}
    for expected_index, stage in enumerate(stages, start=1):
        if not isinstance(stage, Mapping):
            raise MentorTodoProposalError("mentor_result_invalid")
        stage_id = stage.get("stage_id")
        activities = stage.get("activities")
        if (
            not isinstance(stage_id, str)
            or not _STAGE_ID.fullmatch(stage_id)
            or stage_id != f"p{expected_index}"
            or stage_id in indexed
            or not isinstance(activities, list)
            or not 1 <= len(activities) <= 8
        ):
            raise MentorTodoProposalError("mentor_result_invalid")
        _bounded_text(stage.get("title"), maximum_bytes=300)
        _bounded_text(stage.get("objective"), maximum_bytes=2_000)
        for activity in activities:
            _bounded_text(activity, maximum_bytes=800)
        indexed[stage_id] = stage
    return indexed


def _source_identity(
    *,
    execution_id: str,
    stage_id: str,
    activity_index: int,
    activity: str,
) -> str:
    canonical = json.dumps(
        {
            "activity": activity,
            "activity_index": activity_index,
            "execution_id": execution_id,
            "schema_version": "learning_plan_result.v1",
            "stage_id": stage_id,
        },
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return MENTOR_TODO_SOURCE_PREFIX + hashlib.sha256(canonical).hexdigest()


def build_mentor_todo_proposals(
    execution: object,
    selections: Sequence[MentorTodoSelection],
) -> tuple[MentorTodoProposal, ...]:
    """Resolve user selections against one canonical, completed local result."""

    if not isinstance(execution, Mapping):
        raise MentorTodoProposalError("mentor_execution_invalid")
    execution_id = execution.get("execution_id")
    if (
        not isinstance(execution_id, str)
        or not _EXECUTION_ID.fullmatch(execution_id)
        or execution.get("workflow") != "learning_plan"
        or execution.get("state") != "completed"
        or execution.get("execution_channel") != "local"
    ):
        raise MentorTodoProposalError("mentor_execution_not_eligible")
    if not isinstance(selections, Sequence) or isinstance(selections, (str, bytes)):
        raise MentorTodoProposalError("mentor_selection_invalid")
    if not 1 <= len(selections) <= MAX_MENTOR_TODO_PROPOSALS:
        raise MentorTodoProposalError("mentor_selection_limit")

    stages = _validated_stages(execution.get("result"))
    seen: set[tuple[str, int]] = set()
    proposals: list[MentorTodoProposal] = []
    for selection in selections:
        if not isinstance(selection, MentorTodoSelection):
            raise MentorTodoProposalError("mentor_selection_invalid")
        key = (selection.stage_id, selection.activity_index)
        if key in seen:
            raise MentorTodoProposalError("mentor_selection_duplicate")
        seen.add(key)
        stage = stages.get(selection.stage_id)
        if stage is None or type(selection.activity_index) is not int:
            raise MentorTodoProposalError("mentor_selection_invalid")
        activities = stage["activities"]
        assert isinstance(activities, list)
        if not 0 <= selection.activity_index < len(activities):
            raise MentorTodoProposalError("mentor_selection_invalid")

        activity = _bounded_text(activities[selection.activity_index], maximum_bytes=800)
        stage_title = _bounded_text(stage.get("title"), maximum_bytes=300)
        _bounded_text(stage.get("objective"), maximum_bytes=2_000)
        due_at = normalize_todo_timestamp(selection.due_at, field_name="due_at")
        source_identity = _source_identity(
            execution_id=execution_id,
            stage_id=selection.stage_id,
            activity_index=selection.activity_index,
            activity=activity,
        )
        description = (
            f"Nguồn Mentor: {source_identity}\n"
            f"Execution: {execution_id}\n"
            f"Giai đoạn: {selection.stage_id} · {stage_title[:160]}\n"
            f"Hoạt động: {activity[:256]}"
        )
        proposals.append(
            MentorTodoProposal(
                title=activity[:MAX_TODO_TITLE_CHARS],
                description=description,
                due_at=due_at,
                source_identity=source_identity,
                execution_id=execution_id,
                stage_id=selection.stage_id,
                activity_index=selection.activity_index,
            )
        )
    return tuple(proposals)
