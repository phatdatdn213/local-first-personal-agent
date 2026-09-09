from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path

from scripts.phase34_n8n_driver import build_driver
from fastapi.testclient import TestClient

from scripts.phase34_synthetic_assistant import (
    SyntheticBridge,
    SyntheticNotificationSink,
    build_synthetic_app,
)
from src.core.daily_secretary_automation import parse_automation_trigger


def test_phase34_driver_is_inactive_bounded_transport_only() -> None:
    driver = build_driver(event_id="1" * 32, execution_id="2" * 32)
    assert driver["active"] is False
    assert len(driver["nodes"]) == 3
    encoded = str(driver).lower()
    for forbidden in ("approve", "sqlite", "obsidian", "email", "calendar", "retryonfail"):
        assert forbidden not in encoded
    assert "phase33-work_result_capture" in encoded


def test_synthetic_runtime_ports_do_not_use_real_services(tmp_path: Path) -> None:
    bridge = SyntheticBridge()
    status = asyncio.run(bridge.status())
    assert status == {
        "available": True,
        "manual_available": True,
        "local_available": True,
        "local_workflows": ["language_practice", "email_draft", "learning_plan"],
        "api_available": False,
        "message": "Synthetic Phase 34 boundary; external API disabled.",
    }
    result = asyncio.run(bridge.get_execution("2" * 32))
    assert result["provider_id"] == "synthetic_local"
    assert result["result"]["schema_version"] == "learning_plan_result.v1"

    path = tmp_path / "notifications.json"
    sink = SyntheticNotificationSink(path)
    asyncio.run(sink({"due_or_overdue": 0}))
    assert path.read_text(encoding="utf-8") == '[{"due_or_overdue": 0}]'


def test_synthetic_runtime_executes_morning_briefing() -> None:
    with tempfile.TemporaryDirectory(prefix="phase34-test-", dir="/private/tmp") as directory:
        app = build_synthetic_app(Path(directory), port=18765, key="d" * 32)
        payload = {
            "schema_version": "secretary_automation_trigger.v1",
            "workflow": "morning_briefing",
            "trigger_kind": "schedule",
            "occurred_at": "2026-09-08T07:00:00+07:00",
            "timezone": "Asia/Ho_Chi_Minh",
            "data_class": "local_only",
        }
        with TestClient(app) as client:
            direct = asyncio.run(
                app.state.secretary_automation_service._execute(parse_automation_trigger(payload))
            )
            response = client.post(
                "/secretary/automation/triggers",
                headers={"X-API-Key": "d" * 32},
                json=payload,
            )
        assert direct["schema_version"] == "assistant_daily_briefing.v1"
        assert response.status_code == 200
        assert response.json()["state"] == "completed"
