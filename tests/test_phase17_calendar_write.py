"""Phase 17.2 offline local-Calendar write qualification on temporary SQLite."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from src.config.settings import Settings
from src.core.access_profile import ACCESS_PROFILE_DENIED, AccessProfile
from src.interfaces.api import create_app
from src.services.calendar import CalendarService
from src.tools.registry import create_store


KEY = "3" * 32
BACKUP_ID = "4" * 32
HEADERS = {"X-API-Key": KEY}
VALID_EVENT: dict[str, object] = {
    "action": "create_local_calendar_event",
    "title": "Synthetic local event",
    "start_at": "2026-08-27T09:00:00+07:00",
    "end_at": "2026-08-27T10:00:00+07:00",
    "description": "Temporary data only",
    "location": "Synthetic room",
}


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
        google_calendar_enabled=True,
        google_calendar_token_path=tmp_path / "synthetic-google-token.json",
        google_calendar_credentials_path=tmp_path / "synthetic-google-creds.json",
    )


def _stage(client: TestClient, payload: dict[str, object]) -> dict[str, object]:
    response = client.post("/calendar/actions", headers=HEADERS, json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def _approval_headers(session_id: object) -> dict[str, str]:
    assert isinstance(session_id, str)
    return {**HEADERS, "X-Session-ID": session_id}


def test_preview_reject_approve_once_replay_and_no_external_call(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _settings(tmp_path)
    store, _profile = create_store(settings)
    external_calls = 0

    def forbidden_google_call(_service: CalendarService) -> object:
        nonlocal external_calls
        external_calls += 1
        raise AssertionError("Google Calendar must not be initialized")

    monkeypatch.setattr(CalendarService, "_get_google", forbidden_google_call)
    app = create_app(settings)
    with TestClient(app) as client:
        assert client.app.state.agent is None
        assert client.app.state.scheduler is None

        rejected_stage = _stage(
            client,
            {**VALID_EVENT, "title": "Synthetic rejected event"},
        )
        rejected_action = rejected_stage["pending_approval"]
        assert isinstance(rejected_action, dict)
        assert rejected_action["allow_always"] is False
        assert rejected_action["presentation"]["can_approve"] is True
        fields = {
            field["label"]: field["value"] for field in rejected_action["presentation"]["fields"]
        }
        assert fields["Nơi lưu"] == "Lịch trên máy"
        assert store.list_calendar_events() == []

        rejected = client.post(
            f"/approvals/{rejected_action['id']}/reject",
            headers=_approval_headers(rejected_stage["session_id"]),
        )
        rejected_replay = client.post(
            f"/approvals/{rejected_action['id']}/reject",
            headers=_approval_headers(rejected_stage["session_id"]),
        )
        assert rejected.status_code == 200
        assert rejected_replay.status_code == 409
        assert rejected_replay.json()["detail"]["error_code"] == (
            "remote_calendar_receipt_consumed"
        )
        assert store.list_calendar_events() == []

        approved_stage = _stage(client, VALID_EVENT)
        approved_action = approved_stage["pending_approval"]
        assert isinstance(approved_action, dict)
        persistent = client.post(
            f"/approvals/{approved_action['id']}/approve",
            headers=_approval_headers(approved_stage["session_id"]),
            json={"always_allow": True},
        )
        assert persistent.status_code == 403
        assert store.list_calendar_events() == []

        approved = client.post(
            f"/approvals/{approved_action['id']}/approve",
            headers=_approval_headers(approved_stage["session_id"]),
            json={"always_allow": False},
        )
        replay = client.post(
            f"/approvals/{approved_action['id']}/approve",
            headers=_approval_headers(approved_stage["session_id"]),
            json={"always_allow": False},
        )
        events = store.list_calendar_events()

        assert approved.status_code == 200
        assert replay.status_code == 409
        assert replay.json()["detail"]["error_code"] == "remote_calendar_receipt_consumed"
        assert len(events) == 1
        assert events[0]["source"] == "local"
        assert events[0]["external_id"] is None
        assert client.app.state.remote_calendar_write_service.write_count == 1
        assert external_calls == 0


@pytest.mark.parametrize(
    ("changes", "expected_code"),
    [
        ({"start_at": "2026-08-27T09:00:00"}, "remote_calendar_start_at_invalid"),
        (
            {"end_at": "2026-08-27T08:59:59+07:00"},
            "remote_calendar_end_before_start",
        ),
    ],
)
def test_invalid_timezone_and_end_before_start_fail_closed(
    tmp_path: Path,
    changes: dict[str, object],
    expected_code: str,
) -> None:
    settings = _settings(tmp_path)
    store, _profile = create_store(settings)
    with TestClient(create_app(settings)) as client:
        response = client.post(
            "/calendar/actions",
            headers=HEADERS,
            json={**VALID_EVENT, **changes},
        )

        assert response.status_code == 422
        assert response.json()["detail"]["error_code"] == expected_code
        assert store.list_calendar_events() == []
        assert client.app.state.remote_calendar_write_service.write_count == 0


@pytest.mark.parametrize(
    "authority",
    [
        {"source": "google"},
        {"source": "local"},
        {"sync_google": True},
        {"sync_google": False},
        {"model_output": {"tool": "create_calendar_event"}},
    ],
)
def test_browser_cannot_supply_destination_or_model_authority(
    tmp_path: Path,
    authority: dict[str, object],
) -> None:
    settings = _settings(tmp_path)
    store, _profile = create_store(settings)
    with TestClient(create_app(settings)) as client:
        response = client.post(
            "/calendar/actions",
            headers=HEADERS,
            json={**VALID_EVENT, **authority},
        )

        assert response.status_code == 422
        assert response.json() == {"detail": "Dữ liệu gửi lên không đúng định dạng."}
        assert store.list_calendar_events() == []


def test_auth_profile_and_spoofed_headers_remain_independent(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    app = create_app(settings)
    spoofed = {
        "X-API-Key": "wrong-key",
        "X-Access-Profile": AccessProfile.LOCAL_FULL.value,
        "Tailscale-User-Login": "attacker@example.invalid",
        "X-Forwarded-User": "attacker@example.invalid",
    }
    with TestClient(app) as client:
        missing = client.post("/calendar/actions", json=VALID_EVENT)
        wrong = client.post("/calendar/actions", headers=spoofed, json=VALID_EVENT)
        chat = client.post(
            "/chat",
            headers={**spoofed, "X-API-Key": KEY},
            json={"message": "create an event"},
        )

    assert missing.status_code == wrong.status_code == 401
    assert chat.status_code == 403
    assert chat.json()["error_code"] == ACCESS_PROFILE_DENIED


def test_delete_preview_shows_canonical_identity_and_conflict(tmp_path):
    settings = _settings(tmp_path)
    store, _ = create_store(settings)
    event_id = store.insert_calendar_event(
        title="Canonical event",
        start_at=str(VALID_EVENT["start_at"]),
        end_at=str(VALID_EVENT["end_at"]),
        location="Canonical room",
    )
    with TestClient(create_app(settings)) as client:
        staged = _stage(
            client,
            {
                "action": "delete_local_calendar_event",
                "event_id": event_id,
                "title": "Untrusted title",
            },
        )
        action = staged["pending_approval"]
        presentation = action["presentation"]
        fields = {f["label"]: f["value"] for f in presentation["fields"]}
        assert fields["Tiêu đề"] == "Canonical event"
        assert fields["Địa điểm"] == "Canonical room"
        assert fields["Bắt đầu"] and fields["Kết thúc"]
        assert presentation["destructive"] is True
        assert presentation["approve_label"] == "Xóa sự kiện này"
        assert store.get_calendar_event(event_id) is not None
        response = client.post(
            f"/approvals/{action['id']}/approve",
            headers=_approval_headers(staged["session_id"]),
            json={"always_allow": False},
        )
        assert response.status_code == 200
        assert "Đã xóa" in response.json()["response"]
        assert store.get_calendar_event(event_id) is None
