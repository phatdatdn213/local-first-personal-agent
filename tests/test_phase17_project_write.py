"""Phase 17.1 offline Project-write qualification on temporary SQLite."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from src.config.settings import Settings
from src.core.access_profile import AccessProfile
from src.interfaces.api import create_app
from src.memory.project_migrations import migrate_projects_v1
from src.services.projects import ProjectService, ProjectStatus
from src.tools.registry import create_store


KEY = "1" * 32
BACKUP_ID = "2" * 32
HEADERS = {"X-API-Key": KEY}


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        llm_provider="disabled",
        llm_model="",
        data_dir=tmp_path / "data",
        notes_dir=tmp_path / "notes",
        approval_grants_path=tmp_path / "approvals.json",
        scheduler_enabled=False,
        api_key=KEY,
        api_auth_required=True,
        access_profile=AccessProfile.TAILNET_WORK_WRITE,
        remote_write_backup_snapshot_id=BACKUP_ID,
    )


def _prepare(tmp_path: Path) -> tuple[Settings, ProjectService]:
    settings = _settings(tmp_path)
    store, _profile = create_store(settings)
    migrate_projects_v1(
        store.db_path,
        approved=True,
        verified_backup_snapshot_id=BACKUP_ID,
    )
    return settings, ProjectService(store)


def _stage(
    client: TestClient,
    payload: dict[str, object],
    session_id: str | None = None,
) -> dict[str, object]:
    headers = dict(HEADERS)
    if session_id is not None:
        headers["X-Session-ID"] = session_id
    response = client.post("/projects/actions", headers=headers, json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def _approval_headers(session_id: object) -> dict[str, str]:
    assert isinstance(session_id, str)
    return {**HEADERS, "X-Session-ID": session_id}


def test_stage_reject_approve_once_replay_and_canonical_refresh(tmp_path: Path) -> None:
    settings, _projects = _prepare(tmp_path)
    app = create_app(settings)
    with TestClient(app) as client:
        assert client.app.state.agent is None
        assert client.app.state.scheduler is None

        first = _stage(
            client,
            {
                "action": "create_project",
                "title": "Synthetic rejected Project",
                "goal": "Prove preview and reject",
                "description": "Temporary data only",
            },
        )
        first_session = first["session_id"]
        first_action = first["pending_approval"]
        assert isinstance(first_action, dict)
        assert first_action["allow_always"] is False
        assert first_action["presentation"]["can_approve"] is True
        assert client.get("/projects", headers=HEADERS).json()["items"] == []

        rejected = client.post(
            f"/approvals/{first_action['id']}/reject",
            headers=_approval_headers(first_session),
        )
        rejected_replay = client.post(
            f"/approvals/{first_action['id']}/reject",
            headers=_approval_headers(first_session),
        )
        assert rejected.status_code == 200
        assert rejected_replay.status_code == 409
        assert rejected_replay.json()["detail"]["error_code"] == ("remote_project_receipt_consumed")
        assert client.get("/projects", headers=HEADERS).json()["items"] == []

        second = _stage(
            client,
            {
                "action": "create_project",
                "title": "Synthetic approved Project",
                "goal": "Prove one canonical write",
                "description": "Temporary data only",
            },
            str(first_session),
        )
        second_action = second["pending_approval"]
        assert isinstance(second_action, dict)
        persistent = client.post(
            f"/approvals/{second_action['id']}/approve",
            headers=_approval_headers(second["session_id"]),
            json={"always_allow": True},
        )
        assert persistent.status_code == 403
        assert persistent.json()["detail"]["error_code"] == "remote_always_allow_denied"
        assert client.get("/projects", headers=HEADERS).json()["items"] == []

        approved = client.post(
            f"/approvals/{second_action['id']}/approve",
            headers=_approval_headers(second["session_id"]),
            json={"always_allow": False},
        )
        first_refresh = client.get("/projects", headers=HEADERS)
        second_refresh = client.get("/projects", headers=HEADERS)
        replay = client.post(
            f"/approvals/{second_action['id']}/approve",
            headers=_approval_headers(second["session_id"]),
            json={"always_allow": False},
        )

        assert approved.status_code == 200
        assert approved.json()["finished"] is True
        assert replay.status_code == 409
        assert replay.json()["detail"]["error_code"] == "remote_project_receipt_consumed"
        assert first_refresh.status_code == second_refresh.status_code == 200
        assert first_refresh.json() == second_refresh.json()
        assert len(first_refresh.json()["items"]) == 1
        assert client.app.state.remote_project_write_service.write_count == 1
        assert client.app.state.agent is None


def test_illegal_lifecycle_and_stale_revision_fail_closed(tmp_path: Path) -> None:
    settings, projects = _prepare(tmp_path)
    project_id = projects.create(
        title="Synthetic baseline",
        goal="Exercise stale revision",
        description="Temporary data only",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        illegal = client.post(
            "/projects/actions",
            headers=HEADERS,
            json={
                "action": "change_project_status",
                "project_id": project_id,
                "target_status": "active",
            },
        )
        assert illegal.status_code == 409
        assert client.app.state.remote_project_write_service.write_count == 0

        staged = _stage(
            client,
            {
                "action": "update_project",
                "project_id": project_id,
                "title": "Stale title must not be written",
                "goal": "Stale goal",
                "description": "Stale proposal",
            },
        )
        action = staged["pending_approval"]
        assert isinstance(action, dict)

        assert projects.change_status(project_id, ProjectStatus.PAUSED) is True
        stale = client.post(
            f"/approvals/{action['id']}/approve",
            headers=_approval_headers(staged["session_id"]),
            json={"always_allow": False},
        )
        stale_replay = client.post(
            f"/approvals/{action['id']}/approve",
            headers=_approval_headers(staged["session_id"]),
            json={"always_allow": False},
        )
        current = client.get(f"/projects/{project_id}", headers=HEADERS)

        assert stale.status_code == 409
        assert stale.json()["detail"]["error_code"] == "remote_project_revision_stale"
        assert stale_replay.status_code == 409
        assert stale_replay.json()["detail"]["error_code"] == ("remote_project_receipt_consumed")
        assert current.status_code == 200
        assert current.json()["title"] == "Synthetic baseline"
        assert current.json()["status"] == "paused"
        assert client.app.state.remote_project_write_service.write_count == 0
