from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from src.config.settings import Settings
from src.core.access_profile import AccessProfile
from src.interfaces.api import create_app
from src.memory.project_migrations import migrate_projects_v1
from src.services.notes import NotesService
from src.services.projects import ProjectService


class FakeBridge:
    def __init__(self) -> None:
        self.list_count = 0

    async def list_executions(self, **values: Any) -> dict[str, Any]:
        self.list_count += 1
        return {
            "items": [
                {
                    "execution_id": "a" * 32,
                    "state": values.get("state") or "completed",
                    "workflow": "learning_plan",
                    "execution_channel": "local",
                    "provider_id": "ollama_local_mentor",
                    "model_id": "qwen2.5:3b-instruct",
                    "created_at": "2026-09-03T01:00:00+00:00",
                    "updated_at": "2026-09-03T01:01:00+00:00",
                    "error_code": None,
                    "result": {"must_not": "leak"},
                }
            ],
            "has_more": False,
        }

    async def get_execution(self, execution_id: str) -> dict[str, Any]:
        return {
            "execution_id": execution_id,
            "state": "completed",
            "workflow": "learning_plan",
            "result": {
                "schema_version": "learning_plan_result.v1",
                "summary": "Kế hoạch synthetic đã chuẩn hóa.",
                "stages": [{"activities": ["Thực hiện bước synthetic"]}],
            },
        }

    async def close(self) -> None:
        return None


class DailyBriefingBridge(FakeBridge):
    async def list_executions(self, **values: Any) -> dict[str, Any]:
        items = [
            {
                "execution_id": "1" * 32,
                "state": "completed",
                "workflow": "learning_plan",
                "execution_channel": "local",
                "created_at": "2026-09-08T01:00:00+00:00",
                "updated_at": "2026-09-08T01:01:00+00:00",
            },
            {
                "execution_id": "2" * 32,
                "state": "needs_review",
                "workflow": "public_research",
                "execution_channel": "cloud",
                "created_at": "2026-09-08T01:02:00+00:00",
                "updated_at": "2026-09-08T01:03:00+00:00",
                "error_code": "provider_timeout",
            },
        ]
        state = values.get("state")
        return {
            "items": [item for item in items if state is None or item["state"] == state],
            "has_more": False,
        }

    async def get_execution(self, execution_id: str) -> dict[str, Any]:
        return {
            "execution_id": execution_id,
            "state": "completed",
            "workflow": "learning_plan",
            "result": {
                "schema_version": "learning_plan_result.v1",
                "summary": "Kết quả mới synthetic.",
                "stages": [{"activities": ["Bước synthetic"]}],
            },
        }


class PersonalResearchBridge(FakeBridge):
    async def list_executions(self, **values: Any) -> dict[str, Any]:
        item = {
            "execution_id": "d" * 32,
            "state": "completed",
            "workflow": "personal_research",
            "execution_channel": "local",
            "created_at": "2026-09-08T02:00:00+00:00",
            "updated_at": "2026-09-08T02:01:00+00:00",
        }
        return {"items": [item], "has_more": False}

    async def get_execution(self, execution_id: str) -> dict[str, Any]:
        assert execution_id == "d" * 32
        return {
            "execution_id": execution_id,
            "state": "completed",
            "workflow": "personal_research",
            "result": {
                "schema_version": "personal_research_result.v1",
                "summary": "Kết quả nghiên cứu synthetic.",
                "claims": ["Không gọi provider thật."],
                "sources": [],
                "provenance": {
                    "request_id": execution_id,
                    "specialist_id": "local_private_research",
                    "channel": "local",
                    "result_sha256": "e" * 64,
                },
            },
        }


def _settings(tmp_path: Path, *, profile: AccessProfile = AccessProfile.LOCAL_FULL) -> Settings:
    return Settings(
        _env_file=None,
        llm_provider="disabled",
        data_dir=tmp_path / "data",
        notes_dir=tmp_path / "notes",
        approval_grants_path=tmp_path / "approvals.json",
        scheduler_receipts_path=tmp_path / "scheduler.json",
        scheduler_enabled=False,
        api_key="secretary-test-key",
        api_auth_required=True,
        access_profile=profile,
        remote_write_backup_snapshot_id=(
            "b" * 32 if profile is AccessProfile.TAILNET_WORK_WRITE else ""
        ),
    )


def _headers() -> dict[str, str]:
    return {"X-API-Key": "secretary-test-key"}


def test_secretary_reads_are_authenticated_bounded_and_path_free(tmp_path: Path) -> None:
    bridge = FakeBridge()
    app = create_app(_settings(tmp_path), orchestrator_cloud_bridge=bridge)  # type: ignore[arg-type]
    with TestClient(app) as client:
        store = app.state.store
        migrate_projects_v1(
            store.db_path,
            approved=True,
            verified_backup_snapshot_id="c" * 32,
        )
        project_id = ProjectService(store).create(
            title="Dự án synthetic",
            goal="Kiểm tra Secretary",
        )
        store.insert_todo("Việc hôm nay", due_at="2026-09-03T09:00:00+07:00")
        store.insert_todo("Việc ngày khác", due_at="2026-09-04T09:00:00+07:00")
        store.insert_calendar_event(
            "Lịch synthetic",
            "2026-09-03T10:00:00+07:00",
            "2026-09-03T10:30:00+07:00",
        )
        store.insert_memory("Kế hoạch synthetic cho tuần", "planning")
        note = NotesService(store, tmp_path / "notes").create(
            "Ghi chú synthetic",
            "Nội dung synthetic",
        )

        self_missing = client.get("/secretary/todos")
        wrong = client.get("/secretary/todos", headers={"X-API-Key": "wrong"})
        todos = client.get("/secretary/todos?limit=1", headers=_headers())
        today = client.get(
            "/secretary/today?date=2026-09-03&timezone=Asia%2FHo_Chi_Minh",
            headers=_headers(),
        )
        memory = client.post(
            "/secretary/memory/search",
            headers=_headers(),
            json={"query": "synthetic", "limit": 5},
        )
        project = client.get(
            f"/secretary/projects/{project_id}?item_limit=5",
            headers=_headers(),
        )
        note_result = client.get(f"/secretary/notes/{note['slug']}", headers=_headers())
        work = client.get(
            "/secretary/work-results?state=completed&limit=5",
            headers=_headers(),
        )

    assert self_missing.status_code == 401
    assert wrong.status_code == 401
    assert todos.status_code == 200
    assert todos.json()["limit"] == 1
    assert len(todos.json()["items"]) == 1
    assert today.status_code == 200
    assert [item["title"] for item in today.json()["todos"]] == ["Việc hôm nay"]
    assert [item["title"] for item in today.json()["calendar"]] == ["Lịch synthetic"]
    assert memory.status_code == 200
    assert memory.json()["items"][0]["excerpt"] == "Kế hoạch synthetic cho tuần"
    assert "embedding" not in memory.text
    assert project.status_code == 200
    assert project.json()["id"] == project_id
    assert note_result.status_code == 200
    assert note_result.json()["content"] == "Nội dung synthetic"
    assert "file_path" not in note_result.text
    assert str(tmp_path) not in note_result.text
    assert work.status_code == 200
    assert work.json()["items"][0]["relations"]["execution_id"] == "a" * 32
    assert work.json()["items"][0]["title"] == "Kế hoạch từ cố vấn"
    assert work.json()["items"][0]["summary"] == "Kế hoạch synthetic đã chuẩn hóa."
    assert work.json()["items"][0]["action_items"] == ["Thực hiện bước synthetic"]
    assert "result" not in work.json()["items"][0]
    assert bridge.list_count == 1


def test_secretary_exact_routes_open_on_work_profile_but_unknowns_default_deny(
    tmp_path: Path,
) -> None:
    app = create_app(
        _settings(tmp_path, profile=AccessProfile.TAILNET_WORK_WRITE),
        orchestrator_cloud_bridge=FakeBridge(),  # type: ignore[arg-type]
    )
    with TestClient(app) as client:
        allowed = client.get("/secretary/todos", headers=_headers())
        unknown = client.get("/secretary/everything", headers=_headers())
        wrong_method = client.delete("/secretary/todos", headers=_headers())

    assert allowed.status_code == 200
    assert unknown.status_code == 403
    assert wrong_method.status_code == 403


def test_secretary_validation_is_fail_closed(tmp_path: Path) -> None:
    app = create_app(_settings(tmp_path), orchestrator_cloud_bridge=FakeBridge())  # type: ignore[arg-type]
    with TestClient(app) as client:
        extra = client.post(
            "/secretary/memory/search",
            headers=_headers(),
            json={"query": "x", "limit": 1, "path": "/tmp/private"},
        )
        oversized = client.post(
            "/secretary/memory/search",
            headers=_headers(),
            json={"query": "x", "limit": 21},
        )
        bad_timezone = client.get(
            "/secretary/today?timezone=Invalid%2FTimezone",
            headers=_headers(),
        )

    assert extra.status_code == 422
    assert oversized.status_code == 422
    assert bad_timezone.status_code == 422


def test_secretary_suggestions_are_deterministic_and_only_stage_proposals(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path).model_copy(update={"remote_write_backup_snapshot_id": "d" * 32})
    bridge = FakeBridge()
    app = create_app(settings, orchestrator_cloud_bridge=bridge)  # type: ignore[arg-type]
    with TestClient(app) as client:
        store = app.state.store
        migrate_projects_v1(
            store.db_path,
            approved=True,
            verified_backup_snapshot_id="e" * 32,
        )
        ProjectService(store).create(
            title="Project chưa có bước",
            goal="Synthetic",
        )
        store.insert_todo("Việc quá hạn", due_at="2026-09-02T09:00:00+07:00")
        store.insert_todo("Việc sắp đến hạn", due_at="2026-09-05T09:00:00+07:00")
        path = "/secretary/suggestions?date=2026-09-03&timezone=Asia%2FHo_Chi_Minh"
        first = client.get(path, headers=_headers())
        second = client.get(path, headers=_headers())

        assert first.status_code == second.status_code == 200
        assert first.json() == second.json()
        items = first.json()["items"]
        assert {item["kind"] for item in items} >= {
            "overdue_todo",
            "upcoming_todo",
            "project_missing_next_step",
            "work_result_action_item",
        }
        proposed = next(item for item in items if item["kind"] == "project_missing_next_step")
        before = len(store.list_todos())
        staged = client.post(
            "/secretary/proposals/todo",
            headers=_headers(),
            json=proposed["proposal"]["payload"],
        )
        duplicate = client.post(
            "/secretary/proposals/todo",
            headers=_headers(),
            json=proposed["proposal"]["payload"],
        )

        assert staged.status_code == 200
        assert duplicate.status_code == 409
        assert len(store.list_todos()) == before
        pending = client.get(path, headers=_headers())
        assert any(item["kind"] == "pending_decision" for item in pending.json()["items"])


def test_daily_briefing_contains_all_five_bounded_categories(tmp_path: Path) -> None:
    configured = _settings(tmp_path).model_copy(
        update={"remote_write_backup_snapshot_id": "f" * 32}
    )
    app = create_app(
        configured,
        orchestrator_cloud_bridge=DailyBriefingBridge(),  # type: ignore[arg-type]
    )
    with TestClient(app) as client:
        store = app.state.store
        migrate_projects_v1(
            store.db_path,
            approved=True,
            verified_backup_snapshot_id="e" * 32,
        )
        ProjectService(store).create(title="Project thiếu bước", goal="Synthetic")
        store.insert_todo("Todo quá hạn", due_at="2026-09-07T09:00:00+07:00")
        staged = client.post(
            "/secretary/proposals/todo",
            headers=_headers(),
            json={
                "client_request_id": "9" * 32,
                "data_class": "local_only",
                "title": "Proposal synthetic",
            },
        )
        assert staged.status_code == 200
        first = client.get(
            "/secretary/automation/daily-briefing?date=2026-09-08&timezone=Asia%2FHo_Chi_Minh",
            headers=_headers(),
        )
        second = client.get(
            "/secretary/automation/daily-briefing?date=2026-09-08&timezone=Asia%2FHo_Chi_Minh",
            headers=_headers(),
        )

    assert first.status_code == second.status_code == 200
    categories = first.json()["categories"]
    assert categories["due_or_overdue"]
    assert categories["projects_missing_next_action"]
    assert categories["new_work_results"]
    assert categories["research_needs_review"]
    assert categories["pending_proposals"]
    assert first.json()["canonical_fingerprint"] == second.json()["canonical_fingerprint"]


def test_daily_briefing_normalizes_personal_research_result(tmp_path: Path) -> None:
    app = create_app(
        _settings(tmp_path),
        orchestrator_cloud_bridge=PersonalResearchBridge(),  # type: ignore[arg-type]
    )
    with TestClient(app) as client:
        response = client.get(
            "/secretary/automation/daily-briefing?date=2026-09-08&timezone=Asia%2FHo_Chi_Minh",
            headers=_headers(),
        )

    assert response.status_code == 200
    [result] = response.json()["work_results"]
    assert result["title"] == "Kết quả nghiên cứu cá nhân"
    assert result["provenance"] == {
        "workflow": "personal_research",
        "execution_channel": "local",
        "provider_id": "orchestrator_personal_research",
        "model_id": "provider_neutral",
    }
