"""Phase 23 offline qualification on temporary SQLite only."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from src.config.settings import Settings
from src.core.access_profile import AccessProfile, build_route_matrix, capability_projection
from src.interfaces.api import STATIC_DIR, create_app
from src.memory.activity_migrations import migrate_activity_history_v1
from src.memory.project_migrations import migrate_projects_v1
from src.services.backup import _validate_schema
from src.services.todos import TodoService
from src.tools.registry import create_store

KEY = "9" * 32
BACKUP = "a" * 32
HEADERS = {"X-API-Key": KEY}


def test_daily_todo_one_approval_then_fresh_occurrences_without_backlog(tmp_path, monkeypatch):
    settings, store = _ready(tmp_path)
    monkeypatch.setattr(TodoService, "daily_day", staticmethod(lambda: "2026-12-18"))
    with TestClient(create_app(settings), headers=HEADERS) as client:
        preview = _stage(client, "/todos/proposals", {"title": "Tập thể dục", "daily": "start"})
        assert store.list_todos(status="all") == []
        assert store.daily_todo_rule_ids() == set()
        assert _approve(client, preview).status_code == 200
        (first,) = client.get("/todos").json()
        assert first["title"] == "Tập thể dục"
        assert first["daily_repeat"] is True
        assert first["remind_at"] is None
        assert first["due_at"] == "2026-12-18T23:59:59+07:00"
        assert _approve(client, preview).status_code == 409
        store.refresh_daily_todos("2026-12-18")
        store.refresh_daily_todos("2026-12-21")
        store.refresh_daily_todos("2026-12-21")
        (next_day,) = client.get("/todos").json()
        assert next_day["id"] != first["id"]
        assert store.get_todo(first["id"])["status"] == "archived"
        assert len(store.list_todos(status="all")) == 2
        assert next_day["due_at"] == "2026-12-21T23:59:59+07:00"
        with store.connect() as connection:
            _validate_schema(connection)
        stop = _stage(
            client,
            "/todos/proposals",
            {"action": "update_todo", "todo_id": next_day["id"], "daily": "stop"},
        )
        assert _approve(client, stop).status_code == 200
        store.refresh_daily_todos("2026-12-22")
        assert len(store.list_todos(status="all")) == 2
        assert store.daily_todo_rule_ids() == set()


def test_weekly_and_monthly_rules_keep_first_date_and_skip_missed_occurrences(
    tmp_path, monkeypatch
):
    settings, store = _ready(tmp_path)
    monkeypatch.setattr(TodoService, "daily_day", staticmethod(lambda: "2026-01-31"))
    with TestClient(create_app(settings), headers=HEADERS) as client:
        for title, interval, repeat_on in [
            ("Việc theo tuần", "weekly", 6),
            ("Việc theo tháng", "monthly", 31),
        ]:
            preview = _stage(
                client,
                "/todos/proposals",
                {
                    "title": title,
                    "daily": "start",
                    "repeat_interval": interval,
                    "repeat_on": repeat_on,
                },
            )
            assert _approve(client, preview).status_code == 200
        assert len(store.list_todos(status="all")) == 2
        for day in ("2026-02-01", "2026-02-07", "2026-02-08", "2026-02-28", "2026-02-28"):
            store.refresh_daily_todos(day)
        active = client.get("/todos").json()
        assert {row["repeat_interval"] for row in active} == {"weekly", "monthly"}
        assert {row["due_at"] for row in active} == {"2026-02-28T23:59:59+07:00"}
        store.refresh_daily_todos("2026-03-30")
        assert client.get("/todos").json() == []
        store.refresh_daily_todos("2026-03-31")
        (monthly,) = client.get("/todos").json()
        assert monthly["repeat_interval"] == "monthly"
        assert monthly["due_at"] == "2026-03-31T23:59:59+07:00"
        assert len(store.list_todos(status="all")) == 6
        with store.connect() as connection:
            _validate_schema(connection)


def test_selected_day_controls_first_occurrence_and_can_be_stopped_in_advance(
    tmp_path, monkeypatch
):
    settings, store = _ready(tmp_path)
    monkeypatch.setattr(TodoService, "daily_day", staticmethod(lambda: "2026-01-31"))
    with TestClient(create_app(settings), headers=HEADERS) as client:
        invalid = client.post(
            "/todos/proposals",
            json={
                "title": "Thiếu ngày",
                "daily": "start",
                "repeat_interval": "monthly",
            },
        )
        assert invalid.status_code == 422
        for title, interval in [("Việc ngày một", "monthly"), ("Việc thứ Hai", "weekly")]:
            preview = _stage(
                client,
                "/todos/proposals",
                {
                    "title": title,
                    "daily": "start",
                    "repeat_interval": interval,
                    "repeat_on": 1,
                },
            )
            assert _approve(client, preview).status_code == 200
        assert client.get("/todos").json() == []
        monthly, weekly = client.get("/todos/repeat-rules").json()
        assert monthly["repeat_on"] == weekly["repeat_on"] == 1
        stop = _stage(
            client,
            "/todos/proposals",
            {
                "action": "update_todo",
                "daily": "stop",
                "repeat_rule_id": weekly["id"],
            },
        )
        assert _approve(client, stop).status_code == 200
        store.refresh_daily_todos("2026-02-01")
        store.refresh_daily_todos("2026-02-02")
        (occurrence,) = store.list_todos(status="all")
        assert occurrence["title"] == "Việc ngày một"
        assert occurrence["due_at"] == "2026-02-01T23:59:59+07:00"


def _ready(tmp_path: Path) -> tuple[Settings, Any]:
    settings = Settings(
        _env_file=None,
        llm_provider="disabled",
        llm_model="",
        data_dir=tmp_path / "data",
        notes_dir=tmp_path / "notes",
        approval_grants_path=tmp_path / "approvals.json",
        scheduler_receipts_path=tmp_path / "scheduler.json",
        scheduler_enabled=False,
        api_key=KEY,
        api_auth_required=True,
        access_profile=AccessProfile.TAILNET_WORK_WRITE,
        remote_write_backup_snapshot_id=BACKUP,
        google_calendar_enabled=False,
    )
    store, _ = create_store(settings)
    migrate_projects_v1(store.db_path, approved=True, verified_backup_snapshot_id="b" * 32)
    migrate_activity_history_v1(
        store.db_path,
        approved=True,
        verified_backup_snapshot_id="c" * 32,
    )
    return settings, store


def _stage(client: TestClient, path: str, payload: dict[str, object]) -> dict[str, Any]:
    response = client.post(path, headers=HEADERS, json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def _approve(client: TestClient, proposal: dict[str, Any]):
    return client.post(
        f"/approvals/{proposal['pending_approval']['id']}/approve",
        headers={**HEADERS, "X-Session-ID": proposal["session_id"]},
        json={"always_allow": False},
    )


def test_exact_capabilities_reads_and_privacy_locks(tmp_path: Path) -> None:
    settings, store = _ready(tmp_path)
    store.insert_scheduled_task(
        "Synthetic schedule",
        "SECRET_PROMPT_CANARY",
        run_at="2026-08-30T09:00:00+07:00",
    )
    projection = capability_projection(
        AccessProfile.TAILNET_WORK_WRITE,
        build_route_matrix(STATIC_DIR),
    )
    capabilities = projection["remote_write_capabilities"]
    assert isinstance(capabilities, dict)
    for name in (
        "todo_create",
        "todo_edit",
        "todo_complete",
        "todo_archive",
        "todo_restore",
        "calendar_local",
        "activity_write",
        "morning_briefing_read",
        "scheduled_read",
        "projects",
        "notes_read",
        "inbox_read",
        "local_ai_status_read",
    ):
        assert capabilities[name] is True

    with TestClient(create_app(settings)) as client:
        scheduled = client.get("/scheduled", headers=HEADERS)
        briefing = client.get("/morning-briefings", headers=HEADERS)
        profile = client.get("/profile", headers=HEADERS)
        memory = client.get("/memories", headers=HEADERS)
        chat = client.post("/chat", headers=HEADERS, json={"message": "mutate"})
        unknown = client.get("/unknown", headers=HEADERS)
    assert scheduled.status_code == briefing.status_code == 200
    assert "SECRET_PROMPT_CANARY" not in scheduled.text
    assert (
        profile.status_code == memory.status_code == chat.status_code == unknown.status_code == 403
    )


def test_todo_full_lifecycle_preview_once_replay_and_stale_guard(tmp_path: Path) -> None:
    settings, store = _ready(tmp_path)
    with TestClient(create_app(settings)) as client:
        create = _stage(
            client,
            "/todos/proposals",
            {"action": "create_todo", "title": "Synthetic daily work"},
        )
        assert store.list_todos(status="all") == []
        assert _approve(client, create).status_code == 200
        todo = store.list_todos(status="all")[0]
        todo_id = todo["id"]

        update = _stage(
            client,
            "/todos/proposals",
            {
                "action": "update_todo",
                "todo_id": todo_id,
                "title": "Synthetic daily work updated",
                "description": "bounded",
            },
        )
        assert store.get_todo(todo_id)["title"] == "Synthetic daily work"
        assert _approve(client, update).status_code == 200
        assert store.get_todo(todo_id)["title"] == "Synthetic daily work updated"

        for action, expected_before, expected_after in (
            ("complete_todo", "active", "completed"),
            ("archive_todo", "completed", "archived"),
            ("restore_todo", "archived", "completed"),
        ):
            assert store.get_todo(todo_id)["status"] == expected_before
            proposal = _stage(
                client,
                "/todos/proposals",
                {"action": action, "todo_id": todo_id},
            )
            assert store.get_todo(todo_id)["status"] == expected_before
            assert _approve(client, proposal).status_code == 200
            assert _approve(client, proposal).status_code == 409
            assert store.get_todo(todo_id)["status"] == expected_after

        stale_id = store.insert_todo("Stale Todo")
        stale = _stage(
            client,
            "/todos/proposals",
            {
                "action": "update_todo",
                "todo_id": stale_id,
                "title": "Should not win",
            },
        )
        with sqlite3.connect(store.db_path) as connection:
            connection.execute(
                "UPDATE todos SET title = 'Canonical changed' WHERE id = ?", (stale_id,)
            )
        stale_result = _approve(client, stale)
        denied = client.post(
            "/todos/proposals",
            headers=HEADERS,
            json={"action": "delete_todo", "todo_id": todo_id},
        )
        assert stale_result.status_code == 409
        assert denied.status_code == 422
        assert client.app.state.remote_todo_write_service.write_count == 5


def test_calendar_create_update_delete_and_external_fail_closed(tmp_path: Path) -> None:
    settings, store = _ready(tmp_path)
    base = {
        "title": "Synthetic local event",
        "start_at": "2026-08-30T09:00:00+07:00",
        "end_at": "2026-08-30T10:00:00+07:00",
        "description": "kept canonical",
        "location": "local room",
    }
    with TestClient(create_app(settings)) as client:
        create = _stage(
            client,
            "/calendar/actions",
            {"action": "create_local_calendar_event", **base},
        )
        assert store.list_calendar_events() == []
        assert _approve(client, create).status_code == 200
        event = store.list_calendar_events()[0]

        update = _stage(
            client,
            "/calendar/actions",
            {
                "action": "update_local_calendar_event",
                "event_id": event["id"],
                "title": "Synthetic event updated",
                "start_at": "2026-08-30T09:30:00+07:00",
            },
        )
        assert store.get_calendar_event(event["id"])["title"] == base["title"]
        assert _approve(client, update).status_code == 200
        updated = store.get_calendar_event(event["id"])
        assert updated["title"] == "Synthetic event updated"
        assert updated["description"] == "kept canonical"

        delete = _stage(
            client,
            "/calendar/actions",
            {"action": "delete_local_calendar_event", "event_id": event["id"]},
        )
        assert store.get_calendar_event(event["id"]) is not None
        assert _approve(client, delete).status_code == 200
        assert _approve(client, delete).status_code == 409
        assert store.get_calendar_event(event["id"]) is None

        external_id = store.insert_calendar_event(
            title="External",
            start_at="2026-08-30T11:00:00+07:00",
            source="google",
            external_id="synthetic-external",
        )
        external = client.post(
            "/calendar/actions",
            headers=HEADERS,
            json={"action": "delete_local_calendar_event", "event_id": external_id},
        )
        assert external.status_code == 403
        assert client.app.state.remote_calendar_write_service.write_count == 3


def test_activity_target_focus_approval_and_zero_agent_external(tmp_path: Path) -> None:
    settings, store = _ready(tmp_path)
    target = {
        "action": "set_daily_focus_target",
        "local_date": "2026-08-29",
        "timezone": "Asia/Ho_Chi_Minh",
        "target_sessions": 2,
    }
    focus = {
        "action": "record_focus_session",
        "session_id": "phase23-synthetic-focus",
        "local_date": "2026-08-29",
        "timezone": "Asia/Ho_Chi_Minh",
        "started_at": "2026-08-29T09:00:00+07:00",
        "ended_at": "2026-08-29T09:25:00+07:00",
        "duration_seconds": 1500,
        "end_status": "completed",
        "reflection": "Synthetic only",
    }
    with TestClient(create_app(settings)) as client:
        target_proposal = _stage(client, "/activity-history/actions", target)
        assert _approve(client, target_proposal).status_code == 200
        focus_proposal = _stage(client, "/activity-history/actions", focus)
        assert store.activity_focus_exists("phase23-synthetic-focus") is False
        assert _approve(client, focus_proposal).status_code == 200
        assert _approve(client, focus_proposal).status_code == 409
        assert store.activity_focus_exists("phase23-synthetic-focus") is True
        assert client.app.state.agent is None
        assert client.app.state.scheduler is None
        service = client.app.state.remote_activity_write_service
        assert service.write_count == 2
        assert dict(service.action_counts) == {
            "record_focus_session": 1,
            "set_daily_focus_target": 1,
        }


def test_clear_activity_target_rejects_stale_preview_and_replay(tmp_path: Path) -> None:
    settings, store = _ready(tmp_path)
    day, zone = "2026-08-29", "Asia/Ho_Chi_Minh"
    other_zone = "UTC"
    assert store.set_daily_focus_target(day, zone, 1)
    assert store.set_daily_focus_target(day, other_zone, 3)
    payload = {"action": "clear_daily_focus_target", "local_date": day, "timezone": zone}
    with TestClient(create_app(settings)) as client:
        stale = _stage(client, "/activity-history/actions", payload)
        assert store.set_daily_focus_target(day, zone, 2)
        assert _approve(client, stale).status_code == 409
        current = store.get_daily_focus_target(day, zone)
        assert current is not None and current[0] == 2
        pending = _stage(client, "/activity-history/actions", payload)
        rejected = client.post(
            f"/approvals/{pending['pending_approval']['id']}/reject",
            headers={**HEADERS, "X-Session-ID": pending["session_id"]},
        )
        assert rejected.status_code == 200
        assert store.get_daily_focus_target(day, zone) == current
        accepted = _stage(client, "/activity-history/actions", payload)
        assert store.get_daily_focus_target(day, zone) == current
        assert _approve(client, accepted).status_code == 200
        assert _approve(client, accepted).status_code == 409
        assert store.get_daily_focus_target(day, zone) is None
        assert store.get_daily_focus_target(day, other_zone) is not None
        assert client.app.state.remote_activity_write_service.write_count == 1
