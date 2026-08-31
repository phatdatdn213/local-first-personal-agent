from __future__ import annotations

from copy import deepcopy

import pytest

from src.services.mentor_project_execution import (
    MentorProjectExecutionError,
    build_mentor_project_workflow,
    milestone_action_arguments,
    relation_action_arguments,
)


def execution() -> dict[str, object]:
    return {
        "execution_id": "a" * 32,
        "execution_mode": "api",
        "execution_channel": "local",
        "state": "completed",
        "workflow": "learning_plan",
        "result": {
            "schema_version": "learning_plan_result.v1",
            "stages": [
                {
                    "stage_id": "p1",
                    "title": "Nền tảng",
                    "objective": "Hiểu cú pháp",
                    "activities": ["Đọc cú pháp", "Viết script"],
                },
                {
                    "stage_id": "p2",
                    "title": "Thực hành",
                    "objective": "Hoàn thành bài nhỏ",
                    "activities": ["Làm bài tập"],
                },
            ],
        },
    }


def project() -> dict[str, object]:
    return {
        "id": 7,
        "title": "Học Python",
        "status": "active",
        "milestones": [],
        "todos": [],
    }


def test_recomputes_stable_code_owned_milestones_and_hides_ids() -> None:
    first = build_mentor_project_workflow(execution(), project(), [])
    second = build_mentor_project_workflow(execution(), project(), [])

    assert first == second
    rendered = first.to_mapping()
    assert rendered["schema_version"] == "mentor_project_execution.v1"
    assert rendered["project"] == {"id": 7, "title": "Học Python", "status": "active"}
    assert [stage["milestone"]["sequence"] for stage in rendered["stages"]] == [1, 2]
    assert rendered["stages"][0]["milestone"]["title"].startswith(
        "Nền tảng · mentor_project_stage.v1."
    )
    assert rendered["stages"][0]["source_identity"].startswith("mentor_project_stage.v1.")
    assert "milestone_id" not in rendered["stages"][0]
    assert "todo_id" not in rendered["stages"][0]["activities"][0]

    status, arguments = milestone_action_arguments(
        first,
        "p1",
        sequence=10_000,
        due_at="2026-09-30T23:59:00+07:00",
    )
    assert status == "approval_required"
    assert arguments == {
        "project_id": 7,
        "title": rendered["stages"][0]["milestone"]["title"],
        "sequence": 10_000,
        "due_at": "2026-09-30T23:59:00+07:00",
    }


def test_resume_uses_milestone_title_todo_identity_and_relation() -> None:
    initial = build_mentor_project_workflow(execution(), project(), [])
    stage = initial.stages[0]
    activity = stage.activities[0]
    resumed_project = project()
    resumed_project["milestones"] = [{"id": 11, "title": stage.milestone_title, "sequence": 4}]
    resumed_project["todos"] = [{"id": 21, "milestone_id": 11}]
    todos = [
        {
            "id": 21,
            "description": f"Nguồn Mentor: {activity.source_identity}\nExecution: {'a' * 32}",
        }
    ]

    resumed = build_mentor_project_workflow(execution(), resumed_project, todos)
    resumed_stage = resumed.stages[0]
    resumed_activity = resumed_stage.activities[0]

    assert resumed_stage.milestone_state == "already_imported"
    assert resumed_stage.milestone_sequence == 4
    assert resumed_activity.todo_state == "already_imported"
    assert resumed_activity.relation_state == "already_linked"
    assert milestone_action_arguments(resumed, "p1", sequence=1) == (
        "already_imported",
        None,
    )
    assert relation_action_arguments(resumed, "p1", 0) == ("already_linked", None)


def test_user_selected_milestone_options_are_strict_and_fail_closed() -> None:
    current = build_mentor_project_workflow(execution(), project(), [])

    _, first = milestone_action_arguments(current, "p1", sequence=1)
    assert first is not None
    assert first["sequence"] == 1
    assert "due_at" not in first

    _, last = milestone_action_arguments(
        current,
        "p1",
        sequence=10_000,
        due_at="2026-09-30",
    )
    assert last is not None
    assert last["sequence"] == 10_000
    assert last["due_at"] == "2026-09-30T00:00:00"

    for invalid_sequence in (0, 10_001, True, "1"):
        with pytest.raises(MentorProjectExecutionError, match="options_invalid"):
            milestone_action_arguments(
                current,
                "p1",
                sequence=invalid_sequence,
            )
    with pytest.raises(MentorProjectExecutionError, match="options_invalid"):
        milestone_action_arguments(
            current,
            "p1",
            sequence=1,
            due_at="not-a-date",
        )


def test_user_selected_sequence_conflict_never_auto_repairs() -> None:
    occupied = project()
    occupied["milestones"] = [
        {"id": 12, "title": "Milestone khác", "sequence": 7},
    ]
    current = build_mentor_project_workflow(execution(), occupied, [])

    with pytest.raises(MentorProjectExecutionError, match="sequence_conflict"):
        milestone_action_arguments(current, "p1", sequence=7)

    _, arguments = milestone_action_arguments(current, "p1", sequence=8)
    assert arguments is not None
    assert arguments["sequence"] == 8


def test_conflicts_and_ineligible_inputs_fail_closed() -> None:
    current = build_mentor_project_workflow(execution(), project(), [])
    source = current.stages[0].activities[0].source_identity
    duplicate_todos = [
        {"id": 1, "description": f"Nguồn Mentor: {source}\nA"},
        {"id": 2, "description": f"Nguồn Mentor: {source}\nB"},
    ]
    conflict = build_mentor_project_workflow(execution(), project(), duplicate_todos)
    assert conflict.stages[0].activities[0].todo_state == "conflict"
    with pytest.raises(MentorProjectExecutionError, match="relation_not_ready"):
        relation_action_arguments(conflict, "p1", 0)

    inactive = project()
    inactive["status"] = "completed"
    with pytest.raises(MentorProjectExecutionError, match="not_eligible"):
        build_mentor_project_workflow(execution(), inactive, [])

    drifted = deepcopy(execution())
    drifted["execution_channel"] = "cloud"
    with pytest.raises(MentorProjectExecutionError, match="execution_not_eligible"):
        build_mentor_project_workflow(drifted, project(), [])
