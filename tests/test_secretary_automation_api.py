from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from src.config.settings import Settings
from src.interfaces.api import create_app


class FakeBridge:
    async def list_executions(self, **_values: Any) -> dict[str, Any]:
        return {"items": [], "has_more": False}

    async def close(self) -> None:
        return None


class FakeAutomation:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def run(self, value: object) -> dict[str, Any]:
        assert isinstance(value, dict)
        self.calls.append(value)
        return {
            "schema_version": "secretary_automation_result.v1",
            "state": "completed",
            "retry_allowed": False,
        }

    def status(self, *, limit: int) -> dict[str, Any]:
        return {
            "schema_version": "secretary_automation_status.v1",
            "checked_at": "2026-09-08T00:00:00+00:00",
            "limit": limit,
            "workflows": [],
        }


def settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        llm_provider="disabled",
        data_dir=tmp_path / "data",
        notes_dir=tmp_path / "notes",
        approval_grants_path=tmp_path / "approvals.json",
        scheduler_receipts_path=tmp_path / "scheduler.json",
        scheduler_enabled=False,
        api_key="phase33-test-key",
        api_auth_required=True,
    )


def test_automation_routes_require_auth_and_keep_direct_read_path(tmp_path: Path) -> None:
    automation = FakeAutomation()
    app = create_app(
        settings(tmp_path),
        orchestrator_cloud_bridge=FakeBridge(),  # type: ignore[arg-type]
        secretary_automation_service=automation,  # type: ignore[arg-type]
    )
    headers = {"X-API-Key": "phase33-test-key"}
    body = {
        "schema_version": "secretary_automation_trigger.v1",
        "workflow": "daily_review",
        "trigger_kind": "schedule",
        "occurred_at": "2026-09-08T18:00:00+07:00",
        "timezone": "Asia/Ho_Chi_Minh",
        "data_class": "local_only",
    }
    with TestClient(app) as client:
        assert client.get("/secretary/automation/status").status_code == 401
        status = client.get("/secretary/automation/status?limit=5", headers=headers)
        result = client.post("/secretary/automation/triggers", headers=headers, json=body)
        briefing = client.get(
            "/secretary/automation/daily-briefing?date=2026-09-08&timezone=Asia%2FHo_Chi_Minh",
            headers=headers,
        )

    assert status.status_code == 200
    assert status.json()["limit"] == 5
    assert result.status_code == 200
    assert automation.calls == [body]
    assert briefing.status_code == 200
    assert briefing.json()["schema_version"] == "assistant_daily_briefing.v1"
    assert briefing.json()["canonical_fingerprint"]


def test_automation_request_rejects_unknown_fields_before_service(tmp_path: Path) -> None:
    automation = FakeAutomation()
    app = create_app(
        settings(tmp_path),
        orchestrator_cloud_bridge=FakeBridge(),  # type: ignore[arg-type]
        secretary_automation_service=automation,  # type: ignore[arg-type]
    )
    with TestClient(app) as client:
        response = client.post(
            "/secretary/automation/triggers",
            headers={"X-API-Key": "phase33-test-key"},
            json={
                "schema_version": "secretary_automation_trigger.v1",
                "workflow": "daily_review",
                "trigger_kind": "schedule",
                "occurred_at": "2026-09-08T18:00:00+07:00",
                "timezone": "Asia/Ho_Chi_Minh",
                "data_class": "local_only",
                "retry": True,
            },
        )
    assert response.status_code == 422
    assert automation.calls == []
