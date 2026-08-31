"""Recomputable Mentor-to-Project execution state without new persistence."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from src.services.mentor_todo_proposals import (
    MentorTodoProposalError,
    MentorTodoSelection,
    build_mentor_todo_proposals,
)
from src.core.mentor_todo_identity import mentor_todo_identity_from_description
from src.services.projects import ProjectService

MENTOR_PROJECT_SCHEMA_VERSION = "mentor_project_execution.v1"
MENTOR_PROJECT_STAGE_PREFIX = "mentor_project_stage.v1."

MilestoneImportState = Literal["ready", "already_imported", "conflict"]
TodoImportState = Literal["ready", "already_imported", "conflict"]
RelationImportState = Literal["blocked", "ready", "already_linked", "conflict"]
MentorProjectActionStatus = Literal[
    "approval_required",
    "already_imported",
    "already_linked",
]


class MentorProjectExecutionError(ValueError):
    """Stable failure that never includes model or local-data content."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class MentorProjectActivity:
    activity_index: int
    title: str
    source_identity: str
    todo_state: TodoImportState
    relation_state: RelationImportState
    todo_id: int | None

    def to_mapping(self) -> dict[str, Any]:
        return {
            "activity_index": self.activity_index,
            "title": self.title,
            "source_identity": self.source_identity,
            "todo_state": self.todo_state,
            "relation_state": self.relation_state,
        }


@dataclass(frozen=True)
class MentorProjectStage:
    stage_id: str
    title: str
    objective: str
    source_identity: str
    milestone_title: str
    milestone_sequence: int | None
    milestone_state: MilestoneImportState
    milestone_id: int | None
    activities: tuple[MentorProjectActivity, ...]

    def to_mapping(self) -> dict[str, Any]:
        return {
            "stage_id": self.stage_id,
            "title": self.title,
            "objective": self.objective,
            "source_identity": self.source_identity,
            "milestone": {
                "title": self.milestone_title,
                "sequence": self.milestone_sequence,
                "state": self.milestone_state,
            },
            "activities": [activity.to_mapping() for activity in self.activities],
        }


@dataclass(frozen=True)
class MentorProjectWorkflow:
    execution_id: str
    project_id: int
    project_title: str
    project_status: str
    stages: tuple[MentorProjectStage, ...]
    milestone_sequences: frozenset[int]

    def to_mapping(self) -> dict[str, Any]:
        return {
            "schema_version": MENTOR_PROJECT_SCHEMA_VERSION,
            "execution_id": self.execution_id,
            "project": {
                "id": self.project_id,
                "title": self.project_title,
                "status": self.project_status,
            },
            "stages": [stage.to_mapping() for stage in self.stages],
        }

    def stage(self, stage_id: str) -> MentorProjectStage:
        value = next((stage for stage in self.stages if stage.stage_id == stage_id), None)
        if value is None:
            raise MentorProjectExecutionError("mentor_project_stage_unknown")
        return value

    def activity(self, stage_id: str, activity_index: int) -> MentorProjectActivity:
        stage = self.stage(stage_id)
        value = next(
            (
                activity
                for activity in stage.activities
                if activity.activity_index == activity_index
            ),
            None,
        )
        if value is None:
            raise MentorProjectExecutionError("mentor_project_activity_unknown")
        return value


def _normalized_text(value: object) -> str:
    if not isinstance(value, str):
        raise MentorProjectExecutionError("mentor_project_result_invalid")
    return " ".join(value.split())


def _stage_source_identity(
    *,
    execution_id: str,
    project_id: int,
    stage_id: str,
    title: str,
    objective: str,
    activity_identities: Sequence[str],
) -> str:
    canonical = json.dumps(
        {
            "activities": list(activity_identities),
            "execution_id": execution_id,
            "objective": objective,
            "project_id": project_id,
            "schema_version": MENTOR_PROJECT_SCHEMA_VERSION,
            "stage_id": stage_id,
            "title": title,
        },
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return MENTOR_PROJECT_STAGE_PREFIX + hashlib.sha256(canonical).hexdigest()


def _milestone_title(title: str, source_identity: str) -> str:
    suffix = f" · {source_identity}"
    return f"{title[: 180 - len(suffix)].rstrip()}{suffix}"


def _canonical_stages(execution: Mapping[str, Any]) -> list[dict[str, Any]]:
    result = execution.get("result")
    stages = result.get("stages") if isinstance(result, Mapping) else None
    if not isinstance(stages, list) or not stages:
        raise MentorProjectExecutionError("mentor_project_result_invalid")
    try:
        build_mentor_todo_proposals(
            execution,
            (MentorTodoSelection("p1", 0),),
        )
    except MentorTodoProposalError as error:
        raise MentorProjectExecutionError(error.code) from None

    rendered: list[dict[str, Any]] = []
    for stage in stages:
        assert isinstance(stage, Mapping)
        stage_id = str(stage["stage_id"])
        activities = stage["activities"]
        assert isinstance(activities, list)
        proposals = []
        for activity_index in range(len(activities)):
            proposals.append(
                build_mentor_todo_proposals(
                    execution,
                    (MentorTodoSelection(stage_id, activity_index),),
                )[0]
            )
        rendered.append(
            {
                "stage_id": stage_id,
                "title": _normalized_text(stage["title"]),
                "objective": _normalized_text(stage["objective"]),
                "proposals": proposals,
            }
        )
    return rendered


def build_mentor_project_workflow(
    execution: object,
    project: object,
    todos: object,
) -> MentorProjectWorkflow:
    """Recompute Phase 11 solely from canonical read models."""

    if not isinstance(execution, Mapping) or not isinstance(project, Mapping):
        raise MentorProjectExecutionError("mentor_project_input_invalid")
    execution_id = execution.get("execution_id")
    project_id = project.get("id")
    project_status = project.get("status")
    if (
        not isinstance(execution_id, str)
        or type(project_id) is not int
        or project_id <= 0
        or project_status not in {"active", "paused"}
    ):
        raise MentorProjectExecutionError("mentor_project_not_eligible")
    if not isinstance(todos, Sequence) or isinstance(todos, (str, bytes)):
        raise MentorProjectExecutionError("mentor_project_todos_invalid")
    milestones = project.get("milestones")
    relations = project.get("todos")
    if not isinstance(milestones, list) or not isinstance(relations, list):
        raise MentorProjectExecutionError("mentor_project_project_invalid")

    canonical_stages = _canonical_stages(execution)
    todo_by_identity: dict[str, list[int]] = {}
    for todo in todos:
        if not isinstance(todo, Mapping) or type(todo.get("id")) is not int:
            raise MentorProjectExecutionError("mentor_project_todos_invalid")
        identity = mentor_todo_identity_from_description(todo.get("description"))
        if identity is not None:
            todo_by_identity.setdefault(identity, []).append(todo["id"])

    relation_by_todo: dict[int, int | None] = {}
    for relation in relations:
        if not isinstance(relation, Mapping) or type(relation.get("id")) is not int:
            raise MentorProjectExecutionError("mentor_project_relations_invalid")
        milestone_id = relation.get("milestone_id")
        if milestone_id is not None and type(milestone_id) is not int:
            raise MentorProjectExecutionError("mentor_project_relations_invalid")
        relation_by_todo[relation["id"]] = milestone_id

    maximum_sequence = 0
    milestone_rows: list[Mapping[str, Any]] = []
    for milestone in milestones:
        if (
            not isinstance(milestone, Mapping)
            or type(milestone.get("id")) is not int
            or type(milestone.get("sequence")) is not int
            or not isinstance(milestone.get("title"), str)
        ):
            raise MentorProjectExecutionError("mentor_project_milestones_invalid")
        maximum_sequence = max(maximum_sequence, milestone["sequence"])
        milestone_rows.append(milestone)

    staged: list[dict[str, Any]] = []
    missing_count = 0
    for stage in canonical_stages:
        proposals = stage["proposals"]
        source_identity = _stage_source_identity(
            execution_id=execution_id,
            project_id=project_id,
            stage_id=stage["stage_id"],
            title=stage["title"],
            objective=stage["objective"],
            activity_identities=[proposal.source_identity for proposal in proposals],
        )
        milestone_title = _milestone_title(
            stage["title"],
            source_identity,
        )
        milestone_matches = [row for row in milestone_rows if row["title"] == milestone_title]
        if len(milestone_matches) > 1:
            milestone_state: MilestoneImportState = "conflict"
            milestone_id = None
            milestone_sequence = None
        elif len(milestone_matches) == 1:
            milestone_state = "already_imported"
            milestone_id = milestone_matches[0]["id"]
            milestone_sequence = milestone_matches[0]["sequence"]
        else:
            missing_count += 1
            proposed_sequence = maximum_sequence + missing_count
            milestone_state = "ready" if proposed_sequence <= 10_000 else "conflict"
            milestone_id = None
            milestone_sequence = proposed_sequence if proposed_sequence <= 10_000 else None
        staged.append(
            {
                **stage,
                "source_identity": source_identity,
                "milestone_title": milestone_title,
                "milestone_state": milestone_state,
                "milestone_id": milestone_id,
                "milestone_sequence": milestone_sequence,
            }
        )

    rendered_stages: list[MentorProjectStage] = []
    for stage in staged:
        activities: list[MentorProjectActivity] = []
        for activity_index, proposal in enumerate(stage["proposals"]):
            todo_matches = todo_by_identity.get(proposal.source_identity, [])
            if len(todo_matches) > 1:
                todo_state: TodoImportState = "conflict"
                todo_id = None
            elif len(todo_matches) == 1:
                todo_state = "already_imported"
                todo_id = todo_matches[0]
            else:
                todo_state = "ready"
                todo_id = None

            if todo_state == "conflict" or stage["milestone_state"] == "conflict":
                relation_state: RelationImportState = "conflict"
            elif todo_id is None or stage["milestone_id"] is None:
                relation_state = "blocked"
            elif todo_id not in relation_by_todo:
                relation_state = "ready"
            elif relation_by_todo[todo_id] == stage["milestone_id"]:
                relation_state = "already_linked"
            else:
                relation_state = "conflict"
            activities.append(
                MentorProjectActivity(
                    activity_index=activity_index,
                    title=proposal.title,
                    source_identity=proposal.source_identity,
                    todo_state=todo_state,
                    relation_state=relation_state,
                    todo_id=todo_id,
                )
            )
        rendered_stages.append(
            MentorProjectStage(
                stage_id=stage["stage_id"],
                title=stage["title"],
                objective=stage["objective"],
                source_identity=stage["source_identity"],
                milestone_title=stage["milestone_title"],
                milestone_sequence=stage["milestone_sequence"],
                milestone_state=stage["milestone_state"],
                milestone_id=stage["milestone_id"],
                activities=tuple(activities),
            )
        )
    return MentorProjectWorkflow(
        execution_id=execution_id,
        project_id=project_id,
        project_title=_normalized_text(project.get("title")),
        project_status=project_status,
        stages=tuple(rendered_stages),
        milestone_sequences=frozenset(row["sequence"] for row in milestone_rows),
    )


def milestone_action_arguments(
    workflow: MentorProjectWorkflow,
    stage_id: str,
    *,
    sequence: object,
    due_at: object = None,
) -> tuple[MentorProjectActionStatus, dict[str, Any] | None]:
    stage = workflow.stage(stage_id)
    if stage.milestone_state == "already_imported":
        return "already_imported", None
    if stage.milestone_state != "ready":
        raise MentorProjectExecutionError("mentor_project_milestone_conflict")
    try:
        values = ProjectService.normalize_milestone_values(
            title=stage.milestone_title,
            sequence=sequence,
            due_at=due_at,
        )
    except ValueError:
        raise MentorProjectExecutionError("mentor_project_milestone_options_invalid") from None
    if values["sequence"] in workflow.milestone_sequences:
        raise MentorProjectExecutionError("mentor_project_milestone_sequence_conflict")
    arguments = {
        "project_id": workflow.project_id,
        **{key: value for key, value in values.items() if value is not None},
    }
    return (
        "approval_required",
        arguments,
    )


def relation_action_arguments(
    workflow: MentorProjectWorkflow,
    stage_id: str,
    activity_index: int,
) -> tuple[MentorProjectActionStatus, dict[str, Any] | None]:
    stage = workflow.stage(stage_id)
    activity = workflow.activity(stage_id, activity_index)
    if activity.relation_state == "already_linked":
        return "already_linked", None
    if activity.relation_state != "ready" or activity.todo_id is None or stage.milestone_id is None:
        raise MentorProjectExecutionError("mentor_project_relation_not_ready")
    return (
        "approval_required",
        {
            "project_id": workflow.project_id,
            "todo_id": activity.todo_id,
            "milestone_id": stage.milestone_id,
        },
    )


__all__ = [
    "MENTOR_PROJECT_SCHEMA_VERSION",
    "MentorProjectExecutionError",
    "MentorProjectWorkflow",
    "build_mentor_project_workflow",
    "milestone_action_arguments",
    "relation_action_arguments",
]
