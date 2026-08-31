"""HTTP exact-approval boundary tests for Local Inbox."""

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
from src.memory.inbox_migrations import migrate_inbox_v1
from src.memory.project_migrations import migrate_projects_v1
from src.memory.session import SessionMemory
from src.services.inbox import InboxService
from src.services.notes import NotesService
from src.tools.builtin.inbox_tools import (
    ArchiveInboxItemTool,
    CaptureInboxItemTool,
    ConvertInboxToNoteTool,
    ConvertInboxToTodoTool,
    LinkInboxToProjectTool,
    ReviewInboxItemTool,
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
        raise AssertionError("Local Inbox must not call the model.")


class StaticContext:
    async def build_system_prompt(
        self,
        user_input: str,
        *,
        include_local_context: bool = True,
    ) -> str:
        return "system"


def _settings(tmp_path: Path, *, llm_provider: str = "ollama") -> Settings:
    return Settings(
        _env_file=None,
        llm_provider=llm_provider,
        llm_model="never-called",
        data_dir=tmp_path / "data",
        notes_dir=tmp_path / "notes",
        approval_grants_path=tmp_path / "approvals.json",
        scheduler_enabled=False,
        api_key="inbox-key",
        api_auth_required=True,
    )


def _registry(service: InboxService) -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(CaptureInboxItemTool(service))
    registry.register(ReviewInboxItemTool(service))
    registry.register(ArchiveInboxItemTool(service))
    registry.register(ConvertInboxToTodoTool(service))
    registry.register(ConvertInboxToNoteTool(service))
    registry.register(LinkInboxToProjectTool(service))
    return registry


def _client(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[TestClient, NeverCalledLLM]:
    settings = _settings(tmp_path)
    store, profile = create_store(settings)
    migrate_projects_v1(
        store.db_path,
        approved=True,
        verified_backup_snapshot_id="a" * 32,
    )
    migrate_inbox_v1(
        store.db_path,
        approved=True,
        verified_backup_snapshot_id="b" * 32,
    )
    service = InboxService(store, NotesService(store, settings.notes_dir))
    llm = NeverCalledLLM()
    agent = Agent(
        llm=llm,
        tools=_registry(service),
        memory=SessionMemory(),
        context=StaticContext(),  # type: ignore[arg-type]
        settings=settings,
        execution_policy=ToolExecutionPolicy(settings.approval_grants_path),
    )

    async def fake_bootstrap(_: Settings):
        return agent, None

    monkeypatch.setattr(api_module, "bootstrap", fake_bootstrap)
    monkeypatch.setattr(api_module, "create_store", lambda _: (store, profile))
    return TestClient(create_app(settings, inbox_service=service)), llm


def _propose(
    client: TestClient,
    payload: dict[str, Any],
    session_id: str | None = None,
) -> dict[str, Any]:
    headers = {"X-API-Key": "inbox-key"}
    if session_id:
        headers["X-Session-ID"] = session_id
    response = client.post("/inbox/actions", headers=headers, json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def _approve(client: TestClient, proposal: dict[str, Any]) -> dict[str, Any]:
    response = client.post(
        f"/approvals/{proposal['pending_approval']['id']}/approve",
        headers={
            "X-API-Key": "inbox-key",
            "X-Session-ID": proposal["session_id"],
        },
        json={"always_allow": False},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_capture_review_and_todo_conversion_each_require_separate_approval(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, llm = _client(tmp_path, monkeypatch)
    with client:
        capture = _propose(
            client,
            {
                "action": "capture_inbox_item",
                "input_type": "voice_transcript",
                "content": "Cần làm synthetic task",
            },
        )
        fields = {
            item["label"]: item["value"]
            for item in capture["pending_approval"]["presentation"]["fields"]
        }
        assert fields == {
            "Loại input": "Bản ghi giọng nói",
            "Nội dung sẽ lưu": "Cần làm synthetic task",
        }
        assert client.get("/inbox", headers={"X-API-Key": "inbox-key"}).json()["items"] == []
        _approve(client, capture)
        page = client.get("/inbox", headers={"X-API-Key": "inbox-key"}).json()
        item_id = page["items"][0]["id"]
        assert page["items"][0]["suggested_conversion"] == "todo"

        review = _propose(
            client,
            {"action": "review_inbox_item", "item_id": item_id},
            capture["session_id"],
        )
        assert (
            client.get(f"/inbox/{item_id}", headers={"X-API-Key": "inbox-key"}).json()["state"]
            == "new"
        )
        _approve(client, review)

        todo = _propose(
            client,
            {
                "action": "convert_inbox_to_todo",
                "item_id": item_id,
                "title": "Todo synthetic",
                "due_at": "2026-12-31",
            },
            capture["session_id"],
        )
        todo_fields = {
            item["label"]: item["value"]
            for item in todo["pending_approval"]["presentation"]["fields"]
        }
        assert todo_fields["Tiêu đề Todo"] == "Todo synthetic"
        assert "Cần làm synthetic task" in todo_fields["Mô tả Todo"]
        _approve(client, todo)
        converted = client.get(f"/inbox/{item_id}", headers={"X-API-Key": "inbox-key"}).json()
        assert converted["state"] == "converted"
        assert converted["conversion_type"] == "todo"
        assert llm.call_count == 0


def test_deny_archive_does_not_change_state_and_file_input_is_rejected(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, llm = _client(tmp_path, monkeypatch)
    with client:
        capture = _propose(
            client,
            {"action": "capture_inbox_item", "input_type": "text", "content": "Keep me"},
        )
        _approve(client, capture)
        item_id = client.get("/inbox", headers={"X-API-Key": "inbox-key"}).json()["items"][0]["id"]
        archive = _propose(
            client,
            {"action": "archive_inbox_item", "item_id": item_id},
            capture["session_id"],
        )
        rejected = client.post(
            f"/approvals/{archive['pending_approval']['id']}/reject",
            headers={
                "X-API-Key": "inbox-key",
                "X-Session-ID": capture["session_id"],
            },
        )
        assert rejected.status_code == 200
        assert "Local Inbox" in rejected.json()["response"]
        assert (
            client.get(f"/inbox/{item_id}", headers={"X-API-Key": "inbox-key"}).json()["state"]
            == "new"
        )
        invalid = client.post(
            "/inbox/actions",
            headers={"X-API-Key": "inbox-key"},
            json={
                "action": "capture_inbox_item",
                "input_type": "file",
                "content": "forbidden",
                "file_path": "/tmp/data",
            },
        )
        assert invalid.status_code == 422
        assert llm.call_count == 0


def test_inbox_api_fails_closed_before_migration(tmp_path: Path) -> None:
    settings = _settings(tmp_path, llm_provider="disabled")
    with TestClient(create_app(settings)) as client:
        headers = {"X-API-Key": "inbox-key"}
        assert client.get("/inbox/schema-status", headers=headers).json() == {
            "version": 0,
            "target_version": 1,
            "ready": False,
            "migration_required": True,
            "error_code": None,
        }
        assert client.get("/inbox", headers=headers).status_code == 409
        assert (
            client.post(
                "/inbox/actions",
                headers=headers,
                json={"action": "capture_inbox_item", "input_type": "text", "content": "No"},
            ).status_code
            == 409
        )
