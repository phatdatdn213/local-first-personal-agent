"""Phase 20 offline Inbox triage-to-Todo qualification on temporary SQLite."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import pytest

from src.config.settings import Settings
from src.core.access_profile import APPLICATION_ROUTE_MATRIX, AccessProfile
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

KEY = "2" * 32
BACKUP_ID = "3" * 32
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


def _ready(tmp_path: Path) -> tuple[Settings, InboxService, Any]:
    settings = _settings(tmp_path)
    store, _profile = create_store(settings)
    migrate_inbox_v1(store.db_path, approved=True, verified_backup_snapshot_id="4" * 32)
    return settings, InboxService(store, NotesService(store, settings.notes_dir)), store


def _stage(
    client: TestClient,
    payload: dict[str, object],
    session_id: str | None = None,
) -> dict[str, Any]:
    headers = dict(HEADERS)
    if session_id is not None:
        headers["X-Session-ID"] = session_id
    response = client.post("/inbox/actions", headers=headers, json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def _decision(
    client: TestClient,
    proposal: dict[str, Any],
    decision: str,
    *,
    always_allow: bool = False,
):
    action_id = proposal["pending_approval"]["id"]
    return client.post(
        f"/approvals/{action_id}/{decision}",
        headers={**HEADERS, "X-Session-ID": proposal["session_id"]},
        **({"json": {"always_allow": always_allow}} if decision == "approve" else {}),
    )


def test_review_then_todo_conversion_are_separate_exact_one_time_writes(
    tmp_path: Path,
) -> None:
    settings, inbox, store = _ready(tmp_path)
    item_id = inbox.capture(input_type="text", content="Synthetic triage source")

    with TestClient(create_app(settings, inbox_service=inbox)) as client:
        assert client.app.state.agent is None
        assert client.app.state.scheduler is None
        assert len(APPLICATION_ROUTE_MATRIX) == 54

        rejected_review = _stage(client, {"action": "review_inbox_item", "item_id": item_id})
        assert inbox.get(item_id)["state"] == "new"  # type: ignore[index]
        assert _decision(client, rejected_review, "reject").status_code == 200
        assert inbox.get(item_id)["state"] == "new"  # type: ignore[index]

        review = _stage(client, {"action": "review_inbox_item", "item_id": item_id})
        assert review["pending_approval"]["allow_always"] is False
        assert inbox.get(item_id)["state"] == "new"  # type: ignore[index]
        approved_review = _decision(client, review, "approve")
        replay_review = _decision(client, review, "approve")
        assert approved_review.status_code == 200
        assert replay_review.status_code == 409
        assert inbox.get(item_id)["state"] == "reviewed"  # type: ignore[index]

        todo_before = len(store.list_todos())
        conversion = _stage(
            client,
            {
                "action": "convert_inbox_to_todo",
                "item_id": item_id,
                "title": "Synthetic Todo from Inbox",
                "due_at": "2026-09-30",
            },
        )
        presentation = conversion["pending_approval"]["presentation"]
        fields = {field["label"]: field["value"] for field in presentation["fields"]}
        assert fields["Tiêu đề Todo"] == "Synthetic Todo from Inbox"
        assert len(store.list_todos()) == todo_before
        assert inbox.get(item_id)["state"] == "reviewed"  # type: ignore[index]

        always = _decision(client, conversion, "approve", always_allow=True)
        assert always.status_code == 403
        assert len(store.list_todos()) == todo_before
        approved = _decision(client, conversion, "approve")
        replay = _decision(client, conversion, "approve")
        assert approved.status_code == 200
        assert replay.status_code == 409

        item = inbox.get(item_id)
        todos = store.list_todos()
        assert item is not None and item["state"] == "converted"
        assert item["conversion_type"] == "todo"
        assert len(todos) == todo_before + 1
        todo = todos[0]
        assert todo["title"] == "Synthetic Todo from Inbox"
        assert todo["due_at"] == "2026-09-30T00:00:00"
        assert todo["description"] == inbox.todo_description(item_id, "Synthetic triage source")
        with sqlite3.connect(store.db_path) as connection:
            assert connection.execute(
                "SELECT COUNT(*) FROM inbox_conversions WHERE inbox_item_id = ?",
                (item_id,),
            ).fetchone() == (1,)
        first = client.get("/inbox?state=converted&limit=25&offset=0", headers=HEADERS)
        second = client.get("/inbox?state=converted&limit=25&offset=0", headers=HEADERS)
        assert first.status_code == second.status_code == 200
        assert first.json() == second.json()
        assert client.app.state.remote_inbox_capture_service.write_count == 2


@pytest.mark.parametrize("initial_state", ["new", "reviewed"])
def test_archive_reject_then_approve_from_each_legal_state(
    tmp_path: Path,
    initial_state: str,
) -> None:
    settings, inbox, _store = _ready(tmp_path)
    item_id = inbox.capture(input_type="text", content=f"Synthetic archive {initial_state}")
    if initial_state == "reviewed":
        assert inbox.review(item_id, content=f"Synthetic archive {initial_state}")
    with TestClient(create_app(settings, inbox_service=inbox)) as client:
        rejected = _stage(client, {"action": "archive_inbox_item", "item_id": item_id})
        assert _decision(client, rejected, "reject").status_code == 200
        assert inbox.get(item_id)["state"] == initial_state  # type: ignore[index]
        proposal = _stage(client, {"action": "archive_inbox_item", "item_id": item_id})
        assert _decision(client, proposal, "approve").status_code == 200
        assert inbox.get(item_id)["state"] == "archived"  # type: ignore[index]
        assert _decision(client, proposal, "approve").status_code == 409


def test_stale_state_and_content_consume_receipt_before_write(tmp_path: Path) -> None:
    settings, inbox, store = _ready(tmp_path)
    first_id = inbox.capture(input_type="text", content="Synthetic stale state")
    second_id = inbox.capture(input_type="text", content="Synthetic stale content")
    with TestClient(create_app(settings, inbox_service=inbox)) as client:
        state_proposal = _stage(client, {"action": "review_inbox_item", "item_id": first_id})
        assert inbox.review(first_id, content="Synthetic stale state")
        stale_state = _decision(client, state_proposal, "approve")
        replay_state = _decision(client, state_proposal, "approve")
        assert stale_state.status_code == replay_state.status_code == 409
        assert stale_state.json()["detail"]["error_code"] == "remote_inbox_item_stale"
        assert replay_state.json()["detail"]["error_code"] == "remote_inbox_receipt_consumed"

        content_proposal = _stage(client, {"action": "review_inbox_item", "item_id": second_id})
        with sqlite3.connect(store.db_path) as connection:
            connection.execute(
                "UPDATE inbox_items SET content = ? WHERE id = ?",
                ("Synthetic changed content", second_id),
            )
        stale_content = _decision(client, content_proposal, "approve")
        replay_content = _decision(client, content_proposal, "approve")
        assert stale_content.status_code == replay_content.status_code == 409
        assert stale_content.json()["detail"]["error_code"] == "remote_inbox_item_stale"
        assert replay_content.json()["detail"]["error_code"] == ("remote_inbox_receipt_consumed")


@pytest.mark.parametrize(
    "payload",
    [
        {"action": "review_inbox_item", "item_id": 1, "content": "browser authority"},
        {"action": "archive_inbox_item", "item_id": 1, "extra": True},
        {
            "action": "convert_inbox_to_todo",
            "item_id": 1,
            "title": "No",
            "description": "browser authority",
        },
    ],
)
def test_locked_discriminators_and_browser_authority_fail_closed(
    tmp_path: Path,
    payload: dict[str, object],
) -> None:
    settings, inbox, store = _ready(tmp_path)
    item_id = inbox.capture(input_type="text", content="Synthetic locked action")
    assert item_id == 1
    assert inbox.review(item_id, content="Synthetic locked action")
    before_todos = store.list_todos()
    with TestClient(create_app(settings, inbox_service=inbox)) as client:
        response = client.post("/inbox/actions", headers=HEADERS, json=payload)
        assert response.status_code in {409, 422}
        assert store.list_todos() == before_todos
        assert inbox.get(item_id)["state"] == "reviewed"  # type: ignore[index]
        assert client.app.state.remote_inbox_capture_service.write_count == 0


def test_illegal_lifecycle_and_transaction_failure_leave_no_orphan_todo(
    tmp_path: Path,
) -> None:
    settings, inbox, store = _ready(tmp_path)
    converted_id = inbox.capture(input_type="text", content="Synthetic converted")
    assert inbox.review(converted_id, content="Synthetic converted")
    description = inbox.todo_description(converted_id, "Synthetic converted")
    assert inbox.convert_to_todo(
        converted_id,
        content="Synthetic converted",
        title="Existing converted Todo",
        description=description,
    )
    service = RemoteInboxCaptureService(inbox, backup_snapshot_id=BACKUP_ID)
    for action in ("review_inbox_item", "archive_inbox_item"):
        with pytest.raises(RemoteInboxCaptureError, match="remote_inbox_transition_invalid"):
            service.stage(
                ToolCall(
                    id=f"illegal-{action}",
                    name=action,
                    arguments={"item_id": converted_id, "content": "Synthetic converted"},
                )
            )

    failure_id = inbox.capture(input_type="text", content="Synthetic rollback")
    assert inbox.review(failure_id, content="Synthetic rollback")
    before = len(store.list_todos())
    with sqlite3.connect(store.db_path) as connection:
        connection.execute(
            """CREATE TRIGGER phase20_fail_conversion
               BEFORE UPDATE OF state ON inbox_items
               WHEN NEW.id = ? AND NEW.state = 'converted'
               BEGIN SELECT RAISE(ABORT, 'synthetic conversion failure'); END""".replace(
                "?", str(failure_id)
            )
        )
    arguments = {
        "item_id": failure_id,
        "content": "Synthetic rollback",
        "title": "Must roll back",
        "description": inbox.todo_description(failure_id, "Synthetic rollback"),
    }
    session_id, staged = service.stage(
        ToolCall(id="transaction-failure", name="convert_inbox_to_todo", arguments=arguments)
    )
    with pytest.raises(RemoteInboxCaptureError, match="remote_inbox_write_failed"):
        service.approve(
            session_id=session_id,
            action_id=staged.pending_approvals[0]["id"],
            always_allow=False,
        )
    assert len(store.list_todos()) == before
    assert inbox.get(failure_id)["state"] == "reviewed"  # type: ignore[index]


def test_capability_projection_includes_phase22_note_and_project_conversion(
    tmp_path: Path,
) -> None:
    settings, inbox, _store = _ready(tmp_path)
    with TestClient(create_app(settings, inbox_service=inbox)) as client:
        response = client.get("/access-capabilities", headers=HEADERS)
        assert response.status_code == 200
        capabilities = response.json()["remote_write_capabilities"]
        assert capabilities["inbox_triage"] is True
        assert capabilities["inbox_to_todo"] is True
        assert capabilities["inbox_to_note"] is True
        assert capabilities["inbox_to_project"] is True
        assert capabilities["notes_read"] is True
