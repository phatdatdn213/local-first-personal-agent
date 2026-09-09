from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from src.config.settings import Settings
from src.core.access_profile import AccessProfile
from src.interfaces.api import create_app
from src.memory.inbox_migrations import migrate_inbox_v1
from src.memory.project_migrations import migrate_projects_v1
from src.services.inbox import InboxService
from src.services.notes import NotesService
from src.tools.registry import create_store

KEY = "7" * 32
BACKUP_ID = "8" * 32
HEADERS = {"X-API-Key": KEY}


class FakeBridge:
    def __init__(self) -> None:
        self.result_title = "Synthetic result"
        self.get_count = 0

    async def get_execution(self, execution_id: str) -> dict[str, Any]:
        self.get_count += 1
        return {
            "execution_id": execution_id,
            "state": "completed",
            "workflow": "learning_plan",
            "result": {
                "schema_version": "learning_plan.v1",
                "title": self.result_title,
            },
        }

    async def list_executions(self, **values: Any) -> dict[str, Any]:
        return {"items": [], "has_more": False}

    async def close(self) -> None:
        return None


def _settings(tmp_path: Path) -> Settings:
    return Settings(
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
        access_profile=AccessProfile.LOCAL_FULL,
        remote_write_backup_snapshot_id=BACKUP_ID,
        google_calendar_enabled=False,
    )


def _stage(
    client: TestClient,
    kind: str,
    request_id: str,
    **values: Any,
) -> dict[str, Any]:
    response = client.post(
        f"/secretary/proposals/{kind}",
        headers=HEADERS,
        json={
            "client_request_id": request_id,
            "data_class": "local_only",
            **values,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def _approval_headers(session_id: str) -> dict[str, str]:
    return {**HEADERS, "X-Session-ID": session_id}


def _approve(client: TestClient, proposal: dict[str, Any], *, always: bool = False):
    return client.post(
        f"/approvals/{proposal['pending_approval']['id']}/approve",
        headers=_approval_headers(proposal["session_id"]),
        json={"always_allow": always},
    )


def test_exact_proposals_require_separate_human_approval_and_are_idempotent(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    store, _profile = create_store(settings)
    migrate_inbox_v1(store.db_path, approved=True, verified_backup_snapshot_id="a" * 32)
    migrate_projects_v1(store.db_path, approved=True, verified_backup_snapshot_id="b" * 32)
    inbox = InboxService(store, NotesService(store, settings.notes_dir))
    bridge = FakeBridge()
    app = create_app(settings, inbox_service=inbox, orchestrator_cloud_bridge=bridge)  # type: ignore[arg-type]

    with TestClient(app) as client:
        rejected = _stage(
            client,
            "capture",
            "1" * 32,
            input_type="text",
            content="Synthetic rejected capture",
        )
        assert inbox.list(limit=25, offset=0)["items"] == []
        reject = client.post(
            f"/approvals/{rejected['pending_approval']['id']}/reject",
            headers=_approval_headers(rejected["session_id"]),
        )
        assert reject.status_code == 200
        assert inbox.list(limit=25, offset=0)["items"] == []

        capture = _stage(
            client,
            "capture",
            "2" * 32,
            input_type="text",
            content="Synthetic approved capture",
        )
        assert _approve(client, capture).status_code == 200
        assert len(inbox.list(limit=25, offset=0)["items"]) == 1
        replay_approval = _approve(client, capture)
        assert replay_approval.status_code == 409
        duplicate_delivery = client.post(
            "/secretary/proposals/capture",
            headers=HEADERS,
            json={
                "client_request_id": "2" * 32,
                "data_class": "local_only",
                "input_type": "text",
                "content": "Synthetic approved capture",
            },
        )
        assert duplicate_delivery.status_code == 409
        assert len(inbox.list(limit=25, offset=0)["items"]) == 1

        todo = _stage(client, "todo", "3" * 32, title="Synthetic Todo")
        assert len(store.list_todos()) == 0
        assert _approve(client, todo, always=True).status_code == 403
        assert len(store.list_todos()) == 0
        assert _approve(client, todo).status_code == 200
        assert len(store.list_todos()) == 1

        project = _stage(
            client,
            "project",
            "4" * 32,
            title="Synthetic Project",
            goal="Qualify deterministic proposal",
        )
        assert store.list_projects(status=None, limit=20, offset=0)["items"] == []
        assert _approve(client, project).status_code == 200
        assert len(store.list_projects(status=None, limit=20, offset=0)["items"]) == 1

        note = _stage(
            client,
            "note",
            "5" * 32,
            title="Synthetic Note",
            content="Synthetic body",
            tags=["synthetic"],
        )
        assert store.list_notes() == []
        assert list(settings.notes_dir.glob("*.md")) == []
        assert _approve(client, note).status_code == 200
        assert len(store.list_notes()) == 1
        assert len(list(settings.notes_dir.glob("*.md"))) == 1

    assert app.state.agent is None
    assert app.state.scheduler is None


def test_unknown_public_extra_and_stale_work_result_fail_closed(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    store, _profile = create_store(settings)
    migrate_inbox_v1(store.db_path, approved=True, verified_backup_snapshot_id="c" * 32)
    migrate_projects_v1(store.db_path, approved=True, verified_backup_snapshot_id="d" * 32)
    bridge = FakeBridge()
    app = create_app(settings, orchestrator_cloud_bridge=bridge)  # type: ignore[arg-type]

    with TestClient(app) as client:
        unknown = client.post(
            "/secretary/proposals/delete-everything",
            headers=HEADERS,
            json={},
        )
        invalid_class = client.post(
            "/secretary/proposals/todo",
            headers=HEADERS,
            json={
                "client_request_id": "6" * 32,
                "data_class": "secret",
                "title": "Denied",
            },
        )
        extra = client.post(
            "/secretary/proposals/todo",
            headers=HEADERS,
            json={
                "client_request_id": "7" * 32,
                "data_class": "local_only",
                "title": "Denied",
                "authority": "approve",
            },
        )
        work = _stage(
            client,
            "work-result",
            "8" * 32,
            execution_id="9" * 32,
        )
        assert store.list_notes() == []
        bridge.result_title = "Changed after preview"
        stale = _approve(client, work)
        replay = _approve(client, work)

    assert unknown.status_code == 403
    assert invalid_class.status_code == 422
    assert extra.status_code == 422
    assert stale.status_code == 409
    assert stale.json()["detail"]["error_code"] == "specialist_result_stale"
    assert replay.status_code == 409
    assert store.list_notes() == []
    assert list(settings.notes_dir.glob("*.md")) == []
    assert bridge.get_count == 2


def test_company_work_result_stages_preview_then_approves_exactly_once(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    bridge = FakeBridge()
    app = create_app(settings, orchestrator_cloud_bridge=bridge)  # type: ignore[arg-type]

    with TestClient(app) as client:
        staged = client.post(
            "/secretary/proposals/work-result",
            headers=HEADERS,
            json={
                "client_request_id": "b" * 32,
                "data_class": "company",
                "execution_id": "c" * 32,
            },
        )
        assert staged.status_code == 200
        proposal = staged.json()
        assert proposal["pending_approval"]["presentation"]["can_approve"] is True
        assert proposal["pending_approval"]["allow_always"] is False
        assert list(settings.notes_dir.glob("*.md")) == []
        pending = client.get("/secretary/proposals", headers=HEADERS)
        assert pending.status_code == 200
        assert pending.json() == [proposal]

        approved = _approve(client, proposal)
        no_longer_pending = client.get("/secretary/proposals", headers=HEADERS)
        replay = _approve(client, proposal)
        duplicate_delivery = client.post(
            "/secretary/proposals/work-result",
            headers=HEADERS,
            json={
                "client_request_id": "b" * 32,
                "data_class": "company",
                "execution_id": "c" * 32,
            },
        )

    assert approved.status_code == 200
    assert no_longer_pending.status_code == 200
    assert no_longer_pending.json() == []
    assert replay.status_code == 409
    assert duplicate_delivery.status_code == 409
    files = list(settings.notes_dir.glob("*.md"))
    assert len(files) == 1
    assert files[0].name == f"specialist-{'c' * 32}.md"
    assert "Synthetic result" in files[0].read_text(encoding="utf-8")
    assert bridge.get_count == 2


def test_saved_work_result_redelivery_after_service_restart_returns_safe_conflict(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    bridge = FakeBridge()
    app = create_app(settings, orchestrator_cloud_bridge=bridge)  # type: ignore[arg-type]
    body = {
        "client_request_id": "d" * 32,
        "data_class": "company",
        "execution_id": "e" * 32,
    }
    with TestClient(app) as client:
        staged = client.post("/secretary/proposals/work-result", headers=HEADERS, json=body)
        assert staged.status_code == 200
        assert _approve(client, staged.json()).status_code == 200

    restarted = create_app(settings, orchestrator_cloud_bridge=bridge)  # type: ignore[arg-type]
    with TestClient(restarted) as client:
        duplicate = client.post(
            "/secretary/proposals/work-result",
            headers=HEADERS,
            json=body,
        )

    assert duplicate.status_code == 409
    assert duplicate.json()["detail"]["error_code"] == "specialist_result_already_saved"
    assert len(list(settings.notes_dir.glob("*.md"))) == 1


def test_proposals_are_inactive_without_verified_backup_binding(tmp_path: Path) -> None:
    settings = _settings(tmp_path).model_copy(update={"remote_write_backup_snapshot_id": ""})
    with TestClient(create_app(settings, orchestrator_cloud_bridge=FakeBridge())) as client:  # type: ignore[arg-type]
        result = client.post(
            "/secretary/proposals/todo",
            headers=HEADERS,
            json={
                "client_request_id": "a" * 32,
                "data_class": "local_only",
                "title": "Must stay inactive",
            },
        )
        pending = client.get("/secretary/proposals", headers=HEADERS)

    assert result.status_code == 503
    assert result.json()["detail"] == "Secretary proposal chưa có verified backup binding."
    assert pending.status_code == 200
    assert pending.json() == []
