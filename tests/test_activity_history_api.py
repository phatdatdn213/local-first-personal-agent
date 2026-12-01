"""HTTP approval and deterministic review tests for Activity History."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import pytest

from src.config.settings import Settings
from src.core.agent import Agent
from src.core.approval import ToolExecutionPolicy
from src.core.types import Message, ToolCall
from src.interfaces import api as api_module
from src.interfaces.api import create_app
from src.llm.provider import LLMProvider
from src.memory.activity_migrations import migrate_activity_history_v1
from src.memory.project_migrations import migrate_projects_v1
from src.memory.session import SessionMemory
from src.services.activity_history import ActivityHistoryService
from src.tools.builtin.activity_tools import (
    ClearDailyFocusTargetTool,
    RecordFocusSessionTool,
    SetDailyFocusTargetTool,
)
from src.tools.registry import ToolRegistry, create_store


class NeverCalledLLM(LLMProvider):
    def __init__(self) -> None:
        self.call_count = 0

    async def chat(
        self,
        messages: list[Message],
        tools: list[dict[str, Any]] | None = None,
    ) -> tuple[str | None, list[ToolCall]]:
        self.call_count += 1
        raise AssertionError("Activity actions and reviews must not call a model.")


class StaticContext:
    async def build_system_prompt(
        self,
        user_input: str,
        *,
        include_local_context: bool = True,
    ) -> str:
        return "system"


def _settings(tmp_path: Path, *, provider: str = "ollama") -> Settings:
    return Settings(
        _env_file=None,
        llm_provider=provider,
        llm_model="never-called",
        data_dir=tmp_path / "data",
        notes_dir=tmp_path / "notes",
        approval_grants_path=tmp_path / "approvals.json",
        scheduler_enabled=False,
        api_key="activity-key",
        api_auth_required=True,
    )


def _client(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[TestClient, NeverCalledLLM]:
    settings = _settings(tmp_path)
    store, profile = create_store(settings)
    migrate_projects_v1(
        store.db_path,
        approved=True,
        verified_backup_snapshot_id="5" * 32,
    )
    migrate_activity_history_v1(
        store.db_path,
        approved=True,
        verified_backup_snapshot_id="6" * 32,
    )
    service = ActivityHistoryService(store)
    registry = ToolRegistry()
    registry.register(RecordFocusSessionTool(service))
    registry.register(SetDailyFocusTargetTool(service))
    registry.register(ClearDailyFocusTargetTool(service))
    llm = NeverCalledLLM()
    agent = Agent(
        llm=llm,
        tools=registry,
        memory=SessionMemory(),
        context=StaticContext(),  # type: ignore[arg-type]
        settings=settings,
        execution_policy=ToolExecutionPolicy(settings.approval_grants_path),
    )

    async def fake_bootstrap(_: Settings):
        return agent, None

    monkeypatch.setattr(api_module, "bootstrap", fake_bootstrap)
    monkeypatch.setattr(api_module, "create_store", lambda _: (store, profile))
    return TestClient(create_app(settings)), llm


def _headers(session_id: str | None = None) -> dict[str, str]:
    values = {"X-API-Key": "activity-key"}
    if session_id is not None:
        values["X-Session-ID"] = session_id
    return values


def _approve(client: TestClient, proposal: dict[str, Any]) -> None:
    response = client.post(
        f"/approvals/{proposal['pending_approval']['id']}/approve",
        headers=_headers(proposal["session_id"]),
        json={"always_allow": False},
    )
    assert response.status_code == 200, response.text


def test_focus_and_daily_target_write_only_after_exact_approval(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, llm = _client(tmp_path, monkeypatch)
    focus_payload = {
        "action": "record_focus_session",
        "session_id": "phase-api-1",
        "local_date": "2026-08-12",
        "timezone": "Asia/Ho_Chi_Minh",
        "started_at": "2026-08-12T01:00:00Z",
        "ended_at": "2026-08-12T01:25:00Z",
        "duration_seconds": 1500,
        "end_status": "completed",
        "reflection": "Một kết quả synthetic",
    }
    with client:
        schema = client.get("/activity-history/schema-status", headers=_headers())
        assert schema.status_code == 200
        assert schema.json()["ready"] is True
        assert schema.json()["legacy_browser_history_imported"] is False

        proposed = client.post(
            "/activity-history/actions",
            headers=_headers(),
            json=focus_payload,
        )
        assert proposed.status_code == 200, proposed.text
        proposal = proposed.json()
        fields = {
            item["label"]: item["value"]
            for item in proposal["pending_approval"]["presentation"]["fields"]
        }
        assert fields["Ngày"] == "2026-08-12"
        assert fields["Todo"] == "Không gắn"
        assert fields["Project"] == "Không gắn"
        assert fields["Reflection"] == "Một kết quả synthetic"

        before = client.get(
            "/activity-history/review",
            headers=_headers(),
            params={
                "period": "daily",
                "anchor_date": "2026-08-12",
                "timezone": "Asia/Ho_Chi_Minh",
                "focus_session_id": "phase-api-1",
            },
        ).json()
        assert before["focus"]["completed_sessions"] == 0
        assert before["focus_session_recorded"] is False
        _approve(client, proposal)

        target = client.post(
            "/activity-history/actions",
            headers=_headers(proposal["session_id"]),
            json={
                "action": "set_daily_focus_target",
                "local_date": "2026-08-12",
                "timezone": "Asia/Ho_Chi_Minh",
                "target_sessions": 1,
            },
        )
        assert target.status_code == 200
        target_proposal = target.json()
        _approve(client, target_proposal)

        review = client.get(
            "/activity-history/review",
            headers=_headers(),
            params={
                "period": "daily",
                "anchor_date": "2026-08-12",
                "timezone": "Asia/Ho_Chi_Minh",
                "focus_session_id": "phase-api-1",
            },
        )
        assert review.status_code == 200
        assert review.json()["focus"]["completed_sessions"] == 1
        assert review.json()["focus_session_recorded"] is True
        assert review.json()["daily_goals"][0]["status"] == "met"
        assert review.json()["narrative"] is None

        duplicate = client.post(
            "/activity-history/actions",
            headers=_headers(proposal["session_id"]),
            json=focus_payload,
        )
        assert duplicate.status_code == 409
        clear = client.post(
            "/activity-history/actions",
            headers=_headers(),
            json={
                "action": "clear_daily_focus_target",
                "local_date": "2026-08-12",
                "timezone": "Asia/Ho_Chi_Minh",
            },
        )
        assert clear.status_code == 200, clear.text
        assert (
            client.get(review.request.url, headers=_headers()).json()["daily_goals"][0][
                "target_sessions"
            ]
            == 1
        )
        _approve(client, clear.json())
        after = client.get(review.request.url, headers=_headers()).json()
        assert after["daily_goals"][0]["status"] == "not_recorded"
        assert after["focus"]["completed_sessions"] == 1
    assert llm.call_count == 0


def test_target_rejection_and_invalid_activity_do_not_write(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, llm = _client(tmp_path, monkeypatch)
    with client:
        proposed = client.post(
            "/activity-history/actions",
            headers=_headers(),
            json={
                "action": "set_daily_focus_target",
                "local_date": "2026-08-12",
                "timezone": "Asia/Ho_Chi_Minh",
                "target_sessions": 3,
            },
        ).json()
        rejected = client.post(
            f"/approvals/{proposed['pending_approval']['id']}/reject",
            headers=_headers(proposed["session_id"]),
        )
        assert rejected.status_code == 200
        review = client.get(
            "/activity-history/review",
            headers=_headers(),
            params={
                "period": "daily",
                "anchor_date": "2026-08-12",
                "timezone": "Asia/Ho_Chi_Minh",
            },
        ).json()
        assert review["daily_goals"][0]["status"] == "not_recorded"

        invalid = client.post(
            "/activity-history/actions",
            headers=_headers(proposed["session_id"]),
            json={
                "action": "record_focus_session",
                "session_id": "bad id",
                "local_date": "2026-08-12",
                "timezone": "Asia/Ho_Chi_Minh",
                "started_at": "2026-08-12T01:00:00Z",
                "ended_at": "2026-08-12T01:25:00Z",
                "duration_seconds": 1500,
                "end_status": "completed",
            },
        )
        assert invalid.status_code == 409
    assert llm.call_count == 0


def test_activity_api_fails_closed_before_explicit_migration(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _settings(tmp_path, provider="disabled")
    store, profile = create_store(settings)
    monkeypatch.setattr(api_module, "create_store", lambda _: (store, profile))
    with TestClient(create_app(settings)) as client:
        status = client.get("/activity-history/schema-status", headers=_headers())
        assert status.status_code == 200
        assert status.json()["ready"] is False
        response = client.post(
            "/activity-history/actions",
            headers=_headers(),
            json={
                "action": "set_daily_focus_target",
                "local_date": "2026-08-12",
                "timezone": "Asia/Ho_Chi_Minh",
                "target_sessions": 1,
            },
        )
        assert response.status_code == 409
