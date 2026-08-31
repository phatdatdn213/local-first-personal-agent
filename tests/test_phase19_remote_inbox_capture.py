"""Phase 19 offline Local Inbox capture qualification on temporary SQLite."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import pytest

from src.config.settings import Settings
from src.core.access_profile import ACCESS_PROFILE_DENIED, AccessProfile
from src.core.types import ToolCall
from src.interfaces.api import create_app
from src.memory.inbox_migrations import migrate_inbox_v1
from src.services.inbox import InboxService
from src.services.notes import NotesService
from src.services.remote_inbox_capture import (
    RemoteInboxCaptureError,
    RemoteInboxCaptureService,
)
from src.tools.registry import create_store

KEY = "9" * 32
BACKUP_ID = "8" * 32
HEADERS = {"X-API-Key": KEY}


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
        access_profile=AccessProfile.TAILNET_WORK_WRITE,
        remote_write_backup_snapshot_id=BACKUP_ID,
        google_calendar_enabled=False,
    )


def _approval_headers(session_id: object) -> dict[str, str]:
    assert isinstance(session_id, str)
    return {**HEADERS, "X-Session-ID": session_id}


def _stage(client: TestClient, content: str, **extra: Any) -> dict[str, Any]:
    response = client.post(
        "/inbox/actions",
        headers=HEADERS,
        json={
            "action": "capture_inbox_item",
            "input_type": "text",
            "content": content,
            **extra,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_preview_reject_approve_once_replay_and_canonical_refresh(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    store, _profile = create_store(settings)
    migrate_inbox_v1(
        store.db_path,
        approved=True,
        verified_backup_snapshot_id="7" * 32,
    )
    inbox = InboxService(store, NotesService(store, settings.notes_dir))
    app = create_app(settings, inbox_service=inbox)

    with TestClient(app) as client:
        assert client.app.state.agent is None
        assert client.app.state.scheduler is None
        assert inbox.list(limit=25, offset=0)["items"] == []

        rejected = _stage(client, "  Synthetic   rejected capture  ")
        rejected_action = rejected["pending_approval"]
        assert rejected_action["allow_always"] is False
        assert rejected_action["presentation"]["can_approve"] is True
        assert inbox.list(limit=25, offset=0)["items"] == []

        pending_conflict = client.post(
            "/inbox/actions",
            headers=_approval_headers(rejected["session_id"]),
            json={
                "action": "capture_inbox_item",
                "input_type": "text",
                "content": "Second pending item",
            },
        )
        assert pending_conflict.status_code == 409

        reject = client.post(
            f"/approvals/{rejected_action['id']}/reject",
            headers=_approval_headers(rejected["session_id"]),
        )
        assert reject.status_code == 200
        assert inbox.list(limit=25, offset=0)["items"] == []

        staged = _stage(client, "  Synthetic   approved capture  ")
        action = staged["pending_approval"]
        always = client.post(
            f"/approvals/{action['id']}/approve",
            headers=_approval_headers(staged["session_id"]),
            json={"always_allow": True},
        )
        assert always.status_code == 403
        assert always.json()["detail"]["error_code"] == "remote_always_allow_denied"
        assert inbox.list(limit=25, offset=0)["items"] == []

        approved = client.post(
            f"/approvals/{action['id']}/approve",
            headers=_approval_headers(staged["session_id"]),
            json={"always_allow": False},
        )
        replay = client.post(
            f"/approvals/{action['id']}/approve",
            headers=_approval_headers(staged["session_id"]),
            json={"always_allow": False},
        )
        first_refresh = client.get("/inbox?limit=25&offset=0", headers=HEADERS)
        second_refresh = client.get("/inbox?limit=25&offset=0", headers=HEADERS)

        assert approved.status_code == 200
        assert replay.status_code == 409
        assert replay.json()["detail"]["error_code"] == "remote_inbox_receipt_consumed"
        assert first_refresh.status_code == second_refresh.status_code == 200
        assert first_refresh.json() == second_refresh.json()
        assert len(first_refresh.json()["items"]) == 1
        item = first_refresh.json()["items"][0]
        assert item["content"] == "Synthetic approved capture"
        detail = client.get(f"/inbox/{item['id']}", headers=HEADERS)
        assert detail.status_code == 200
        assert detail.json()["id"] == item["id"]
        assert client.app.state.remote_inbox_capture_service.write_count == 1
        assert store.list_todos() == []


@pytest.mark.parametrize(
    "payload",
    [
        {"action": "capture_inbox_item", "input_type": "voice_transcript", "content": "x"},
        {"action": "capture_inbox_item", "input_type": "text", "content": "x", "item_id": 1},
        {"action": "capture_inbox_item", "input_type": "text", "content": "x", "file": "x"},
        {"action": "convert_inbox_to_note", "item_id": 1, "title": "x"},
        {"action": "link_inbox_to_project", "item_id": 1, "project_id": 1},
    ],
)
def test_non_text_extra_and_non_capture_actions_fail_closed(
    tmp_path: Path,
    payload: dict[str, object],
) -> None:
    settings = _settings(tmp_path)
    store, _profile = create_store(settings)
    migrate_inbox_v1(store.db_path, approved=True, verified_backup_snapshot_id="6" * 32)
    inbox = InboxService(store, NotesService(store, settings.notes_dir))
    inbox.capture(input_type="text", content="Synthetic existing item")

    with TestClient(create_app(settings, inbox_service=inbox)) as client:
        before = inbox.list(limit=25, offset=0)
        response = client.post("/inbox/actions", headers=HEADERS, json=payload)
        after = inbox.list(limit=25, offset=0)

        assert response.status_code in {409, 422}
        assert after == before
        assert client.app.state.remote_inbox_capture_service.write_count == 0


def test_exact_profile_auth_and_browser_headers_do_not_expand_authority(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    store, _profile = create_store(settings)
    migrate_inbox_v1(store.db_path, approved=True, verified_backup_snapshot_id="5" * 32)
    app = create_app(settings)
    payload = {"action": "capture_inbox_item", "input_type": "text", "content": "x"}
    spoofed = {
        "X-API-Key": "wrong",
        "X-Access-Profile": "local_full",
        "Tailscale-User-Login": "attacker@example.invalid",
        "X-Forwarded-User": "attacker@example.invalid",
    }

    with TestClient(app) as client:
        missing = client.post("/inbox/actions", json=payload)
        wrong = client.post("/inbox/actions", headers=spoofed, json=payload)
        locked = client.post(
            "/chat",
            headers={**spoofed, "X-API-Key": KEY},
            json={"message": "capture this"},
        )
        notes = client.get("/notes", headers=HEADERS)
        capabilities = client.get("/access-capabilities", headers=HEADERS)

    assert missing.status_code == wrong.status_code == 401
    assert locked.status_code == 403
    assert notes.status_code == 200
    assert "file_path" not in notes.text
    assert locked.json()["error_code"] == ACCESS_PROFILE_DENIED
    projection = capabilities.json()
    assert projection["remote_write_capabilities"]["inbox_read"] is True
    assert projection["remote_write_capabilities"]["inbox_capture"] is True
    exact = {
        (item["method"], item["path"])
        for item in projection["allowed_api_requests"]
        if item["path"].startswith("/inbox")
    }
    assert exact == {
        ("GET", "/inbox/schema-status"),
        ("GET", "/inbox"),
        ("GET", "/inbox/{item_id}"),
        ("POST", "/inbox/actions"),
    }


def test_receipt_is_consumed_before_a_failed_persistence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _settings(tmp_path)
    store, _profile = create_store(settings)
    migrate_inbox_v1(store.db_path, approved=True, verified_backup_snapshot_id="4" * 32)
    inbox = InboxService(store, NotesService(store, settings.notes_dir))
    service = RemoteInboxCaptureService(inbox, backup_snapshot_id=BACKUP_ID)
    session_id, staged = service.stage(
        ToolCall(
            id="browser-advisory-only",
            name="capture_inbox_item",
            arguments={"input_type": "text", "content": "Synthetic uncertain write"},
        )
    )
    action_id = staged.pending_approvals[0]["id"]

    def fail_capture(*, input_type: object, content: object) -> int:
        raise RuntimeError("synthetic persistence failure")

    monkeypatch.setattr(inbox, "capture", fail_capture)
    with pytest.raises(RemoteInboxCaptureError, match="remote_inbox_write_failed"):
        service.approve(session_id=session_id, action_id=action_id, always_allow=False)
    with pytest.raises(RemoteInboxCaptureError, match="remote_inbox_receipt_consumed"):
        service.approve(session_id=session_id, action_id=action_id, always_allow=False)
    assert service.write_count == 0
    assert inbox.list(limit=25, offset=0)["items"] == []
