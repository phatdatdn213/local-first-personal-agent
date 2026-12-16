"""Phase 17.0 exact remote Projects/Calendar write contract."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from pydantic import TypeAdapter, ValidationError
import pytest

from src.config.settings import Settings
from src.core.access_profile import (
    ACCESS_PROFILE_DENIED,
    REMOTE_ALWAYS_ALLOW_DENIED,
    APPLICATION_ROUTE_MATRIX,
    WORK_WRITE_DOMAIN_INVENTORY,
    AccessProfile,
    build_route_matrix,
    capability_projection,
    decide_access,
)
from src.core.approval_presentation import build_approval_presentation
from src.core.calendar_request import (
    MAX_LOCAL_CALENDAR_DESCRIPTION_CHARS,
    MAX_LOCAL_CALENDAR_LOCATION_CHARS,
    MAX_LOCAL_CALENDAR_TIMESTAMP_CHARS,
    MAX_LOCAL_CALENDAR_TITLE_CHARS,
    REMOTE_CALENDAR_ACTION_PATH,
    REMOTE_CALENDAR_CREATE_FIELDS,
    REMOTE_CALENDAR_DELETE_FIELDS,
    REMOTE_CALENDAR_SYNC_GOOGLE,
    extract_local_calendar_event_arguments,
)
from src.interfaces.api import STATIC_DIR, create_app
from src.interfaces.projects_api import ProjectActionRequest
from src.services.projects import (
    MAX_MILESTONE_TITLE_CHARS,
    MAX_PROJECT_DESCRIPTION_CHARS,
    MAX_PROJECT_GOAL_CHARS,
    MAX_PROJECT_TITLE_CHARS,
    PROJECT_STATUS_TRANSITIONS,
    ProjectStatus,
)


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        llm_provider="disabled",
        data_dir=tmp_path / "data",
        notes_dir=tmp_path / "notes",
        approval_grants_path=tmp_path / "approvals.json",
        scheduler_enabled=False,
        api_key="phase17-key",
        api_auth_required=True,
        access_profile=AccessProfile.TAILNET_WORK_WRITE,
        remote_write_backup_snapshot_id="d" * 32,
    )


def test_domain_inventory_is_exact_and_calendar_has_direct_local_route() -> None:
    projects, calendar = WORK_WRITE_DOMAIN_INVENTORY

    assert projects.domain == "projects"
    assert projects.direct_routes == (("POST", "/projects/actions"),)
    assert projects.chat_dependent_routes == ()
    assert projects.planned_direct_routes == ()
    assert calendar.domain == "calendar_local"
    assert calendar.direct_routes == (("POST", "/calendar/actions"),)
    assert calendar.chat_dependent_routes == (("POST", "/chat"),)
    assert calendar.planned_direct_routes == ()
    assert all(
        "*" not in path
        for domain in WORK_WRITE_DOMAIN_INVENTORY
        for _, path in (
            domain.direct_routes + domain.chat_dependent_routes + domain.planned_direct_routes
        )
    )
    coded = {(route.method, route.path_template) for route in APPLICATION_ROUTE_MATRIX}
    assert ("POST", "/projects/actions") in coded
    assert ("POST", "/chat") in coded
    assert ("POST", "/calendar/actions") in coded


def test_work_profile_matrix_and_capabilities_are_independent() -> None:
    matrix = build_route_matrix(STATIC_DIR)
    projection = capability_projection(AccessProfile.TAILNET_WORK_WRITE, matrix)
    allowed = {
        (item["method"], item["path"])
        for item in projection["allowed_api_requests"]  # type: ignore[index]
    }

    assert projection["profile"] == "tailnet_work_write"
    assert projection["read_only"] is False
    assert projection["persistent_approval_allowed"] is False
    assert projection["remote_write_capabilities"] == {
        "todo_create": True,
        "todo_edit": True,
        "todo_complete": True,
        "todo_archive": True,
        "todo_restore": True,
        "projects": True,
        "calendar_local": True,
        "inbox_read": True,
        "inbox_capture": True,
        "inbox_triage": True,
        "inbox_to_todo": True,
        "inbox_to_note": True,
        "inbox_to_project": True,
        "notes_read": True,
        "knowledge_save": True,
        "notes_metadata_review": True,
        "activity_write": True,
        "morning_briefing_read": True,
        "scheduled_read": True,
        "local_ai_status_read": True,
        "research_read": True,
        "secretary_read": True,
        "secretary_proposal": True,
        "context_exchange": True,
    }
    assert ("POST", "/projects/actions") in allowed
    assert ("GET", "/activity-history/schema-status") in allowed
    assert ("GET", "/activity-history/review") in allowed
    assert ("POST", "/activity-history/actions") in allowed
    assert ("POST", "/research-notes/search") in allowed
    assert ("GET", "/research-notes/{note_id}") in allowed
    assert ("POST", "/chat") not in allowed
    assert ("POST", "/calendar/actions") in allowed
    assert ("GET", "/inbox/schema-status") in allowed
    assert ("GET", "/inbox") in allowed
    assert ("GET", "/inbox/{item_id}") in allowed
    assert ("POST", "/inbox/actions") in allowed
    assert ("GET", "/notes") in allowed
    assert ("GET", "/orchestrator/cloud/status") in allowed
    assert ("GET", "/ask-my-knowledge/status") in allowed
    assert ("POST", "/orchestrator/cloud/handoffs") not in allowed
    assert ("POST", "/ask-my-knowledge/answers") not in allowed
    assert ("GET", "/notes/{slug}") in allowed
    assert ("POST", "/todos/proposals") in allowed
    assert (
        decide_access(
            AccessProfile.TAILNET_WORK_WRITE,
            matrix,
            method="PATCH",
            path="/projects/1",
        ).error_code
        == ACCESS_PROFILE_DENIED
    )
    assert not decide_access(
        AccessProfile.TAILNET_WORK_WRITE,
        matrix,
        method="POST",
        path="/unknown",
    ).allowed


def test_work_profile_requires_backup_and_rejects_browser_authority(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="verified backup snapshot ID"):
        Settings(
            _env_file=None,
            access_profile=AccessProfile.TAILNET_WORK_WRITE,
            api_auth_required=True,
            remote_write_backup_snapshot_id="",
        )

    spoofed = {
        "X-API-Key": "phase17-key",
        "X-Session-ID": "synthetic-session",
        "X-Access-Profile": AccessProfile.LOCAL_FULL.value,
        "Tailscale-User-Login": "attacker@example.invalid",
        "X-Forwarded-User": "attacker@example.invalid",
    }
    with TestClient(create_app(_settings(tmp_path))) as client:
        chat = client.post("/chat", headers=spoofed, json={"message": "calendar write"})
        calendar = client.post(
            REMOTE_CALENDAR_ACTION_PATH,
            headers=spoofed,
            json={
                "action": "create_local_calendar_event",
                "title": "Synthetic",
                "start_at": "2026-08-27T09:00:00+07:00",
                "source": "google",
            },
        )
        persistent = client.post(
            "/approvals/synthetic/approve",
            headers=spoofed,
            json={"always_allow": True},
        )

    assert chat.status_code == 403
    assert chat.json()["error_code"] == ACCESS_PROFILE_DENIED
    assert calendar.status_code == 422
    assert calendar.json() == {"detail": "Dữ liệu gửi lên không đúng định dạng."}
    assert persistent.status_code == 403
    assert persistent.json()["detail"]["error_code"] == REMOTE_ALWAYS_ALLOW_DENIED


def test_project_payload_bounds_actions_and_transitions_are_code_owned() -> None:
    adapter = TypeAdapter(ProjectActionRequest)
    create = adapter.validate_python(
        {
            "action": "create_project",
            "title": "P" * MAX_PROJECT_TITLE_CHARS,
            "goal": "G" * MAX_PROJECT_GOAL_CHARS,
            "description": "D" * MAX_PROJECT_DESCRIPTION_CHARS,
            "due_at": None,
        }
    )
    assert set(create.__class__.model_fields) == {
        "action",
        "title",
        "goal",
        "description",
        "due_at",
        "data_class",
    }
    with pytest.raises(ValidationError):
        adapter.validate_python(
            {
                "action": "create_project",
                "title": "P" * (MAX_PROJECT_TITLE_CHARS + 1),
                "goal": "Goal",
                "model_output": {"tool": "create_project"},
            }
        )
    with pytest.raises(ValidationError):
        adapter.validate_python(
            {
                "action": "create_project_milestone",
                "project_id": 1,
                "title": "M" * (MAX_MILESTONE_TITLE_CHARS + 1),
                "sequence": 10_001,
            }
        )

    assert PROJECT_STATUS_TRANSITIONS == {
        ProjectStatus.ACTIVE: frozenset(
            {
                ProjectStatus.PAUSED,
                ProjectStatus.COMPLETED,
                ProjectStatus.ARCHIVED,
            }
        ),
        ProjectStatus.PAUSED: frozenset(
            {
                ProjectStatus.ACTIVE,
                ProjectStatus.COMPLETED,
                ProjectStatus.ARCHIVED,
            }
        ),
        ProjectStatus.COMPLETED: frozenset({ProjectStatus.ARCHIVED}),
        ProjectStatus.ARCHIVED: frozenset(),
    }


def test_calendar_contract_is_local_only_bounded_and_routable() -> None:
    assert REMOTE_CALENDAR_ACTION_PATH == "/calendar/actions"
    assert REMOTE_CALENDAR_CREATE_FIELDS == {
        "action",
        "title",
        "start_at",
        "end_at",
        "description",
        "location",
    }
    assert REMOTE_CALENDAR_DELETE_FIELDS == {"action", "event_id"}
    assert "sync_google" not in REMOTE_CALENDAR_CREATE_FIELDS
    assert REMOTE_CALENDAR_SYNC_GOOGLE is False
    assert MAX_LOCAL_CALENDAR_TITLE_CHARS == 256
    assert MAX_LOCAL_CALENDAR_TIMESTAMP_CHARS == 64
    assert MAX_LOCAL_CALENDAR_DESCRIPTION_CHARS == 2_000
    assert MAX_LOCAL_CALENDAR_LOCATION_CHARS == 500
    arguments = extract_local_calendar_event_arguments(
        'Tạo sự kiện "Synthetic" bắt đầu lúc 2026-08-27T09:00:00+07:00, chỉ lưu trên máy'
    )
    assert arguments is not None
    assert arguments["sync_google"] is False


def test_safe_previews_are_bounded_and_calendar_destination_is_local() -> None:
    project = build_approval_presentation(
        "create_project",
        {
            "title": "Synthetic",
            "goal": "Goal",
            "description": "Description",
            "due_at": None,
        },
        risk="local_write",
        scope="project:create",
    ).to_public_dict()
    calendar = build_approval_presentation(
        "create_calendar_event",
        {
            "title": "Synthetic",
            "start_at": "2026-08-27T09:00:00+07:00",
            "end_at": None,
            "description": "",
            "location": "",
            "sync_google": REMOTE_CALENDAR_SYNC_GOOGLE,
        },
        risk="local_write",
        scope="local",
    ).to_public_dict()

    assert project["can_approve"] is True
    assert calendar["can_approve"] is True
    assert {field["label"]: field["value"] for field in calendar["fields"]}[
        "Nơi lưu"
    ] == "Lịch trên máy"
    assert "tool" not in project and "arguments" not in project
