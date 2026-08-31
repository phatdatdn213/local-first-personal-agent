"""Phase 16.5 deterministic remote Todo-write contract."""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from src.config.settings import Settings
from src.core.access_profile import ACCESS_PROFILE_DENIED, AccessProfile
from src.interfaces.api import create_app
from src.services.remote_todo_write import RemoteTodoWriteError, RemoteTodoWriteService
from src.services.todos import TodoService
from src.tools.registry import create_store


KEY = "a" * 32
BACKUP_ID = "b" * 32
HEADERS = {"X-API-Key": KEY}
SPOOFED_HEADERS = {
    **HEADERS,
    "X-Access-Profile": AccessProfile.LOCAL_FULL.value,
    "Tailscale-User-Login": "attacker@example.invalid",
    "X-Forwarded-For": "100.64.0.99",
}


def _settings(tmp_path: Path, *, api_key: str = KEY) -> Settings:
    return Settings(
        _env_file=None,
        llm_provider="disabled",
        llm_model="",
        data_dir=tmp_path,
        notes_dir=tmp_path / "notes",
        approval_grants_path=tmp_path / "approval-grants.json",
        scheduler_enabled=False,
        api_key=api_key,
        api_auth_required=True,
        access_profile=AccessProfile.TAILNET_TODO_WRITE,
        remote_write_backup_snapshot_id=BACKUP_ID,
    )


def _stage(client: TestClient, *, title: str = "Synthetic reviewed Todo") -> dict:
    response = client.post(
        "/todos/proposals",
        headers=HEADERS,
        json={"title": title, "description": "", "due_at": None},
    )
    assert response.status_code == 200
    return response.json()


def test_write_profile_requires_verified_backup_receipt() -> None:
    with pytest.raises(ValueError, match="verified backup snapshot ID"):
        Settings(
            _env_file=None,
            access_profile=AccessProfile.TAILNET_TODO_WRITE,
            api_auth_required=True,
            api_key=KEY,
        )


def test_capability_is_exact_and_locks_persistent_approval(tmp_path: Path) -> None:
    with TestClient(create_app(_settings(tmp_path))) as client:
        response = client.get("/access-capabilities", headers=HEADERS)

    assert response.status_code == 200
    body = response.json()
    assert body["profile"] == "tailnet_todo_write"
    assert body["read_only"] is False
    assert body["persistent_approval_allowed"] is False
    assert body["remote_write_domain"] == "todo_create"
    allowed = {(item["method"], item["path"]) for item in body["allowed_api_requests"]}
    assert allowed == {
        ("GET", "/health"),
        ("GET", "/dashboard"),
        ("GET", "/access-capabilities"),
        ("GET", "/todos"),
        ("GET", "/calendar"),
        ("GET", "/projects/schema-status"),
        ("GET", "/projects"),
        ("GET", "/projects/{project_id}"),
        ("POST", "/todos/proposals"),
        ("GET", "/approvals"),
        ("POST", "/approvals/{action_id}/approve"),
        ("POST", "/approvals/{action_id}/reject"),
    }


def test_exact_preview_then_once_only_write_without_agent_or_model(tmp_path: Path) -> None:
    app = create_app(_settings(tmp_path))
    with TestClient(app) as client:
        assert client.app.state.agent is None
        staged = _stage(client)
        session_id = staged["session_id"]
        action = staged["pending_approval"]
        approval_headers = {**HEADERS, "X-Session-ID": session_id}

        assert client.get("/todos", headers=HEADERS).json() == []
        assert action["allow_always"] is False
        assert action["presentation"]["can_approve"] is True
        assert action["presentation"]["fields"][0]["label"] == "Tiêu đề"

        persistent = client.post(
            f"/approvals/{action['id']}/approve",
            headers=approval_headers,
            json={"always_allow": True},
        )
        assert persistent.status_code == 403
        assert persistent.json()["detail"]["error_code"] == "remote_always_allow_denied"
        assert client.get("/todos", headers=HEADERS).json() == []

        approved = client.post(
            f"/approvals/{action['id']}/approve",
            headers=approval_headers,
            json={"always_allow": False},
        )
        first_refresh = client.get("/todos", headers=HEADERS)
        second_refresh = client.get("/todos", headers=HEADERS)
        replay = client.post(
            f"/approvals/{action['id']}/approve",
            headers=approval_headers,
            json={"always_allow": False},
        )

        assert approved.status_code == 200
        assert approved.json()["finished"] is True
        assert first_refresh.status_code == second_refresh.status_code == 200
        assert first_refresh.json() == second_refresh.json()
        assert len(first_refresh.json()) == 1
        assert replay.status_code == 409
        assert replay.json()["detail"]["error_code"] == "remote_todo_receipt_consumed"
        assert len(client.get("/todos", headers=HEADERS).json()) == 1
        assert client.app.state.remote_todo_write_service.write_count == 1
        assert client.app.state.agent is None
        assert client.app.state.scheduler is None


def test_reject_consumes_receipt_without_write(tmp_path: Path) -> None:
    with TestClient(create_app(_settings(tmp_path))) as client:
        staged = _stage(client)
        action_id = staged["pending_approval"]["id"]
        headers = {**HEADERS, "X-Session-ID": staged["session_id"]}
        rejected = client.post(
            f"/approvals/{action_id}/reject",
            headers=headers,
        )
        replay = client.post(
            f"/approvals/{action_id}/reject",
            headers=headers,
        )

        assert rejected.status_code == 200
        assert replay.status_code == 409
        assert client.get("/todos", headers=HEADERS).json() == []


def test_concurrent_approval_consumes_one_receipt_before_one_write(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    store, _profile = create_store(settings)
    service = RemoteTodoWriteService(TodoService(store), backup_snapshot_id=BACKUP_ID)
    session_id, staged = service.stage(title="Concurrent reviewed Todo")
    action_id = staged.pending_approvals[0]["id"]

    def approve() -> str:
        try:
            service.approve(
                session_id=session_id,
                action_id=action_id,
                always_allow=False,
            )
        except RemoteTodoWriteError as error:
            return error.code
        return "ok"

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _index: approve(), range(2)))

    assert sorted(results) == ["ok", "remote_todo_receipt_consumed"]
    assert len(TodoService(store).list()) == 1
    assert service.write_count == 1


def test_auth_profile_and_spoofed_headers_fail_closed(tmp_path: Path) -> None:
    with TestClient(create_app(_settings(tmp_path))) as client:
        missing = client.post("/todos/proposals", json={"title": "Synthetic"})
        wrong = client.post(
            "/todos/proposals",
            headers={"X-API-Key": "wrong"},
            json={"title": "Synthetic"},
        )
        blocked_chat = client.post(
            "/chat",
            headers=SPOOFED_HEADERS,
            json={"message": "RAW-TODO-CANARY"},
        )
        blocked_project = client.post(
            "/projects/actions",
            headers=SPOOFED_HEADERS,
            json={"action": "create_project"},
        )
        blocked_delete = client.delete(
            "/approval-grants/add_todo?scope=default",
            headers=SPOOFED_HEADERS,
        )
        blocked_get = client.get("/notes", headers=SPOOFED_HEADERS)

    assert missing.status_code == wrong.status_code == 401
    for response in (blocked_chat, blocked_project, blocked_delete, blocked_get):
        assert response.status_code == 403
        assert response.json()["error_code"] == ACCESS_PROFILE_DENIED


def test_missing_server_key_returns_503(tmp_path: Path) -> None:
    with TestClient(create_app(_settings(tmp_path, api_key=""))) as client:
        response = client.post("/todos/proposals", json={"title": "Synthetic"})

    assert response.status_code == 503


def test_logs_do_not_contain_key_raw_todo_or_session(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="src.observability")
    raw_title = "RAW-REMOTE-TODO-CANARY"
    with TestClient(create_app(_settings(tmp_path))) as client:
        staged = _stage(client, title=raw_title)
        session_id = staged["session_id"]
        client.get(
            "/approvals",
            headers={**HEADERS, "X-Session-ID": session_id},
        )

    evidence = caplog.text
    assert KEY not in evidence
    assert raw_title not in evidence
    assert session_id not in evidence
