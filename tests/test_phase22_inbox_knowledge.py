"""Phase 22 offline qualification for Inbox-to-knowledge on temporary data."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from src.config.settings import Settings
from src.core.access_profile import APPLICATION_ROUTE_MATRIX, AccessProfile
from src.interfaces.api import create_app
from src.memory.inbox_migrations import migrate_inbox_v1
from src.memory.project_migrations import migrate_projects_v1
from src.services.inbox import InboxService
from src.services.notes import MAX_MANAGED_NOTE_READ_BYTES, NotesService
from src.services.projects import ProjectService
from src.tools.registry import create_store

KEY = "5" * 32
BACKUP_ID = "6" * 32
HEADERS = {"X-API-Key": KEY}


def _ready(tmp_path: Path) -> tuple[Settings, InboxService, Any]:
    settings = Settings(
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
    store, _profile = create_store(settings)
    migrate_projects_v1(store.db_path, approved=True, verified_backup_snapshot_id="7" * 32)
    migrate_inbox_v1(store.db_path, approved=True, verified_backup_snapshot_id="8" * 32)
    return settings, InboxService(store, NotesService(store, settings.notes_dir)), store


def _reviewed(inbox: InboxService, content: str) -> int:
    item_id = inbox.capture(input_type="text", content=content)
    assert inbox.review(item_id, content=content)
    return item_id


def _stage(client: TestClient, payload: dict[str, object]) -> dict[str, Any]:
    response = client.post("/inbox/actions", headers=HEADERS, json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def _decision(
    client: TestClient,
    proposal: dict[str, Any],
    decision: str,
    *,
    always_allow: bool = False,
):
    return client.post(
        f"/approvals/{proposal['pending_approval']['id']}/{decision}",
        headers={**HEADERS, "X-Session-ID": proposal["session_id"]},
        **({"json": {"always_allow": always_allow}} if decision == "approve" else {}),
    )


def test_note_conversion_preview_reject_approve_replay_and_canonical_reads(
    tmp_path: Path,
) -> None:
    settings, inbox, store = _ready(tmp_path)
    rejected_id = _reviewed(inbox, "Synthetic rejected knowledge")
    item_id = _reviewed(inbox, "Synthetic canonical knowledge")

    with TestClient(create_app(settings, inbox_service=inbox)) as client:
        rejected = _stage(
            client,
            {"action": "convert_inbox_to_note", "item_id": rejected_id, "title": "Reject"},
        )
        assert _decision(client, rejected, "reject").status_code == 200
        assert inbox.get(rejected_id)["state"] == "reviewed"  # type: ignore[index]
        assert store.list_notes() == []

        proposal = _stage(
            client,
            {
                "action": "convert_inbox_to_note",
                "item_id": item_id,
                "title": "Synthetic Knowledge Note",
            },
        )
        fields = {
            field["label"]: field["value"]
            for field in proposal["pending_approval"]["presentation"]["fields"]
        }
        assert fields == {
            "Inbox item": f"Số {item_id}",
            "Tiêu đề Note": "Synthetic Knowledge Note",
            "Nội dung Note": "Synthetic canonical knowledge",
        }
        assert store.list_notes() == []
        assert _decision(client, proposal, "approve", always_allow=True).status_code == 403
        assert store.list_notes() == []
        assert _decision(client, proposal, "approve").status_code == 200
        assert _decision(client, proposal, "approve").status_code == 409

        notes = store.list_notes()
        assert len(notes) == 1
        item = inbox.get(item_id)
        assert item is not None and item["state"] == "converted"
        assert item["conversion_type"] == "note"
        assert item["target_id"] == notes[0]["id"]
        first = client.get("/notes?limit=25&offset=0", headers=HEADERS)
        second = client.get("/notes?limit=25&offset=0", headers=HEADERS)
        detail = client.get(f"/notes/{notes[0]['slug']}", headers=HEADERS)
        assert first.status_code == second.status_code == detail.status_code == 200
        assert first.json() == second.json()
        assert detail.json()["content"] == "Synthetic canonical knowledge"
        assert "file_path" not in first.text
        assert "file_path" not in detail.text
        assert client.app.state.agent is None
        assert client.app.state.scheduler is None


def test_note_conversion_database_failure_rolls_back_file_rows_and_conversion(
    tmp_path: Path,
) -> None:
    _settings, inbox, store = _ready(tmp_path)
    item_id = _reviewed(inbox, "Synthetic rollback knowledge")
    with sqlite3.connect(store.db_path) as connection:
        connection.execute(
            f"""CREATE TRIGGER phase22_fail_note_conversion
                BEFORE UPDATE OF state ON inbox_items
                WHEN NEW.id = {item_id} AND NEW.state = 'converted'
                BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END"""
        )

    try:
        inbox.convert_to_note(
            item_id,
            content="Synthetic rollback knowledge",
            title="Must Roll Back",
        )
    except sqlite3.Error:
        pass
    else:
        raise AssertionError("synthetic database failure was not raised")

    assert store.list_notes() == []
    assert list(_settings.notes_dir.iterdir()) == []
    assert inbox.get(item_id)["state"] == "reviewed"  # type: ignore[index]
    with sqlite3.connect(store.db_path) as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM inbox_conversions WHERE inbox_item_id = ?", (item_id,)
        ).fetchone() == (0,)


def test_project_link_binds_title_status_and_only_writes_relation(tmp_path: Path) -> None:
    settings, inbox, store = _ready(tmp_path)
    project_id = ProjectService(store).create(title="Canonical Project", goal="Synthetic")
    item_id = _reviewed(inbox, "Synthetic project knowledge")

    with TestClient(create_app(settings, inbox_service=inbox)) as client:
        proposal = _stage(
            client,
            {"action": "link_inbox_to_project", "item_id": item_id, "project_id": project_id},
        )
        before = store.get_project(project_id)
        with sqlite3.connect(store.db_path) as connection:
            connection.execute(
                "UPDATE projects SET title = ? WHERE id = ?",
                ("Changed Project", project_id),
            )
        stale = _decision(client, proposal, "approve")
        assert stale.status_code == 409
        assert stale.json()["detail"]["error_code"] == "remote_inbox_write_failed"
        assert inbox.get(item_id)["state"] == "reviewed"  # type: ignore[index]

        with sqlite3.connect(store.db_path) as connection:
            connection.execute(
                "UPDATE projects SET title = ? WHERE id = ?",
                ("Canonical Project", project_id),
            )
        stale_status_proposal = _stage(
            client,
            {"action": "link_inbox_to_project", "item_id": item_id, "project_id": project_id},
        )
        with sqlite3.connect(store.db_path) as connection:
            connection.execute(
                "UPDATE projects SET status = 'completed' WHERE id = ?", (project_id,)
            )
        assert _decision(client, stale_status_proposal, "approve").status_code == 409
        assert inbox.get(item_id)["state"] == "reviewed"  # type: ignore[index]
        with sqlite3.connect(store.db_path) as connection:
            connection.execute("UPDATE projects SET status = 'active' WHERE id = ?", (project_id,))
        fresh = _stage(
            client,
            {"action": "link_inbox_to_project", "item_id": item_id, "project_id": project_id},
        )
        assert _decision(client, fresh, "approve").status_code == 200
        assert _decision(client, fresh, "approve").status_code == 409

    after = store.get_project(project_id)
    assert before == after
    linked = inbox.get(item_id)
    assert linked is not None and linked["conversion_type"] == "project_link"
    assert linked["target_id"] == project_id


def test_note_reads_are_bounded_and_never_follow_links(tmp_path: Path) -> None:
    settings, _inbox, store = _ready(tmp_path)
    notes = NotesService(store, settings.notes_dir)
    created = notes.create("Safe note", "safe")
    outside = tmp_path / "outside.md"
    outside.write_text("private outside", encoding="utf-8")
    Path(created["file_path"]).unlink()
    Path(created["file_path"]).symlink_to(outside)

    oversized = notes.create("Oversized", "x")
    Path(oversized["file_path"]).write_bytes(b"x" * (MAX_MANAGED_NOTE_READ_BYTES + 1))

    with TestClient(create_app(settings)) as client:
        assert client.get("/notes?limit=0", headers=HEADERS).status_code == 422
        assert client.get("/notes?limit=51", headers=HEADERS).status_code == 422
        assert client.get("/notes?offset=10001", headers=HEADERS).status_code == 422
        assert client.get(f"/notes/{created['slug']}", headers=HEADERS).status_code == 404
        assert client.get(f"/notes/{oversized['slug']}", headers=HEADERS).status_code == 404
        assert client.get("/notes/..", headers=HEADERS).status_code in {403, 404}
    assert outside.read_text(encoding="utf-8") == "private outside"


def test_phase22_exact_matrix_capabilities_and_locked_mutations(tmp_path: Path) -> None:
    settings, inbox, _store = _ready(tmp_path)
    item_id = _reviewed(inbox, "Synthetic locked authority")
    with TestClient(create_app(settings, inbox_service=inbox)) as client:
        capabilities = client.get("/access-capabilities", headers=HEADERS).json()
        remote = capabilities["remote_write_capabilities"]
        assert remote["inbox_to_note"] is True
        assert remote["inbox_to_project"] is True
        assert remote["notes_read"] is True
        allowed = {
            (request["method"], request["path"]) for request in capabilities["allowed_api_requests"]
        }
        assert ("GET", "/notes") in allowed
        assert ("GET", "/notes/{slug}") in allowed
        assert ("POST", "/chat") not in allowed
        assert ("GET", "/workspace-vaults") not in allowed
        assert ("POST", "/workspace-vaults/reminders") not in allowed
        assert ("GET", "/life-journey/work") in allowed
        assert ("POST", "/life-journey/work") not in allowed
        assert len(APPLICATION_ROUTE_MATRIX) == 78
        for payload in (
            {"action": "convert_inbox_to_note", "item_id": item_id, "title": "N", "extra": 1},
            {
                "action": "link_inbox_to_project",
                "item_id": item_id,
                "project_id": 1,
                "project_title": "browser",
            },
        ):
            assert client.post("/inbox/actions", headers=HEADERS, json=payload).status_code == 422
        for method, path in (("POST", "/notes"), ("DELETE", "/notes/1"), ("POST", "/chat")):
            assert client.request(method, path, headers=HEADERS, json={}).status_code == 403
