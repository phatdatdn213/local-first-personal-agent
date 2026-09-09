from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from src.config.settings import Settings
from src.interfaces.api import create_app


class FakeBridge:
    def __init__(self) -> None:
        self.get_count = 0

    async def get_execution(self, execution_id: str) -> dict[str, Any]:
        self.get_count += 1
        return {
            "execution_id": execution_id,
            "state": "completed",
            "workflow": "learning_plan",
            "result": {
                "schema_version": "learning_plan.v1",
                "title": f"Synthetic {execution_id[:4]}",
            },
        }

    async def list_executions(self, **_values: Any) -> dict[str, Any]:
        return {"items": [], "has_more": False}

    async def close(self) -> None:
        return None


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        llm_provider="disabled",
        data_dir=tmp_path / "data",
        notes_dir=tmp_path / "notes",
        approval_grants_path=tmp_path / "approvals.json",
        scheduler_receipts_path=tmp_path / "scheduler.json",
        scheduler_enabled=False,
        api_key="phase33-capture-key",
        api_auth_required=True,
        remote_write_backup_snapshot_id="f" * 32,
    )


def _trigger(event_id: str, execution_id: str) -> dict[str, Any]:
    return {
        "schema_version": "secretary_automation_trigger.v1",
        "workflow": "work_result_capture",
        "trigger_kind": "event",
        "occurred_at": "2026-09-08T09:00:00+07:00",
        "timezone": "Asia/Ho_Chi_Minh",
        "data_class": "local_only",
        "event_id": event_id,
        "execution_id": execution_id,
    }


def _approval_headers(session_id: str) -> dict[str, str]:
    return {"X-API-Key": "phase33-capture-key", "X-Session-ID": session_id}


def test_phase33_capture_rejects_without_write_and_approve_once_saves_one_item(
    tmp_path: Path,
) -> None:
    bridge = FakeBridge()
    settings = _settings(tmp_path)
    app = create_app(settings, orchestrator_cloud_bridge=bridge)  # type: ignore[arg-type]
    headers = {"X-API-Key": "phase33-capture-key"}
    with TestClient(app) as client:
        rejected = client.post(
            "/secretary/automation/triggers",
            headers=headers,
            json=_trigger("1" * 32, "a" * 32),
        ).json()["output"]
        assert list(settings.notes_dir.glob("*.md")) == []
        reject = client.post(
            f"/approvals/{rejected['pending_approval']['id']}/reject",
            headers=_approval_headers(rejected["session_id"]),
        )
        assert reject.status_code == 200
        assert list(settings.notes_dir.glob("*.md")) == []

        approved_trigger = _trigger("2" * 32, "b" * 32)
        approved = client.post(
            "/secretary/automation/triggers",
            headers=headers,
            json=approved_trigger,
        ).json()["output"]
        approval = client.post(
            f"/approvals/{approved['pending_approval']['id']}/approve",
            headers=_approval_headers(approved["session_id"]),
            json={"always_allow": False},
        )
        replay_approval = client.post(
            f"/approvals/{approved['pending_approval']['id']}/approve",
            headers=_approval_headers(approved["session_id"]),
            json={"always_allow": False},
        )
        duplicate = client.post(
            "/secretary/automation/triggers",
            headers=headers,
            json=approved_trigger,
        )

    assert approval.status_code == 200
    assert replay_approval.status_code == 409
    assert duplicate.status_code == 200
    assert duplicate.json()["duplicate"] is True
    assert duplicate.json()["output"] is None
    files = list(settings.notes_dir.glob("*.md"))
    assert len(files) == 1
    assert files[0].name == f"specialist-{'b' * 32}.md"
    assert bridge.get_count == 3
