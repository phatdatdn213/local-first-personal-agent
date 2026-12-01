"""Scoped deletion is preview-only until a verified backup and exact approval."""

import sqlite3
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from pytest import fixture

from src.config.settings import Settings
from src.core.access_profile import AccessProfile
from src.interfaces.api import create_app
from src.memory.inbox_migrations import migrate_inbox_v1
from src.memory.project_migrations import migrate_projects_v2
from src.memory.store import DataStore
from src.services.backup import BackupService
from src.services.notes import NotesService

HEADERS = {"X-API-Key": "synthetic-deletion-test"}
ALL = {"confirmation": "XÓA TOÀN BỘ"}


@fixture
def database(tmp_path: Path) -> tuple[Settings, DataStore]:
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        notes_dir=tmp_path / "notes",
        approval_grants_path=tmp_path / "approvals.json",
        scheduler_enabled=False,
        llm_provider="disabled",
        api_auth_required=True,
        api_key=HEADERS["X-API-Key"],
        access_profile=AccessProfile.TAILNET_WORK_WRITE,
        remote_write_backup_snapshot_id="a" * 32,
    )
    store = DataStore(settings.data_dir)
    store.initialize()
    migrate_projects_v2(store.db_path, approved=True, verified_backup_snapshot_id="a" * 32)
    migrate_inbox_v1(store.db_path, approved=True, verified_backup_snapshot_id="a" * 32)
    return settings, store


def _stage(client: TestClient, group: str, **scope: Any) -> dict[str, Any]:
    response = client.post("/data-deletion", headers=HEADERS, json={"group": group, **scope})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["pending_approval"]["presentation"]["destructive"] is True
    return data


def _decide(
    client: TestClient,
    proposal: dict[str, Any],
    decision: str = "approve",
    *,
    always_allow: bool = False,
    session: str | None = None,
):
    action_id = proposal["pending_approval"]["id"]
    return client.post(
        f"/approvals/{action_id}/{decision}",
        headers={**HEADERS, "X-Session-ID": session or proposal["session_id"]},
        json={"always_allow": always_allow},
    )


def test_delete_one_and_all_are_approval_bound_and_leave_obsidian_untouched(
    database: tuple[Settings, DataStore], tmp_path: Path
) -> None:
    settings, store = database
    notes = NotesService(store, settings.notes_dir)
    note = notes.create("Synthetic managed note", content="Original")
    path = Path(note["file_path"])
    original = path.read_bytes()
    unmanaged = settings.notes_dir / "user-owned.md"
    unmanaged.write_text("Keep me", encoding="utf-8")
    project = store.insert_project(
        title="Synthetic project", goal="Goal", description="", due_at=None
    )
    inbox = store.capture_inbox_item(input_type="text", content="Synthetic capture")
    first, second = store.insert_todo("First"), store.insert_todo("Second")
    assert store.link_todo_to_project(project, first, None)
    assert store.set_todo_reminder(first, "2027-01-01T09:00:00+07:00")
    assert store.complete_todo(second)
    assert store.archive_todo(second)

    archives: list[Path] = []
    service = BackupService(
        settings.data_dir, settings.notes_dir, settings.effective_scheduler_receipts_path
    )

    def backup() -> str:
        archive = tmp_path / f"synthetic-deletion-{len(archives)}.tlbackup"
        created = service.create_online_consistent(archive, "synthetic-only-passphrase")
        assert service.verify(archive, "synthetic-only-passphrase") == created
        archives.append(archive)
        return created.snapshot_id

    with TestClient(create_app(settings, data_deletion_backup=backup)) as client:
        assert client.get("/data-deletion?group=todos").status_code == 401
        page = client.get("/data-deletion?group=todos", headers=HEADERS).json()
        assert [row["id"] for row in page["items"]] == [first, second]
        preview = _stage(client, "todos", item_id=first)
        assert not archives
        assert client.get("/data-deletion/history", headers=HEADERS).json() == {"items": []}
        assert not store.db_path.with_name("data-deletion-receipts.db").exists()
        assert store.get_todo(first) is not None
        assert preview["pending_approval"]["allow_always"] is False
        fields = preview["pending_approval"]["presentation"]["fields"]
        assert {"label": "Liên kết sẽ gỡ", "value": "1"} in fields
        assert _decide(client, preview, always_allow=True).status_code == 403
        assert _decide(client, preview, session="not-the-owner").status_code == 409
        assert _decide(client, preview).status_code == 200
        assert _decide(client, preview).status_code == 409
        assert store.get_todo(first) is None
        assert store.get_todo(second) is not None

        assert (
            client.post("/data-deletion", headers=HEADERS, json={"group": "todos"}).status_code
            == 422
        )
        assert (
            client.post(
                "/data-deletion", headers=HEADERS, json={"group": "notes", **ALL}
            ).status_code
            == 422
        )
        bulk = _stage(client, "todos", **ALL)
        assert _decide(client, bulk, "reject").status_code == 200
        assert store.get_todo(second) is not None
        assert _decide(client, _stage(client, "todos", **ALL)).status_code == 200
        assert client.get("/data-deletion?group=todos", headers=HEADERS).json()["items"] == []

    assert len(archives) == 2
    with TestClient(create_app(settings, data_deletion_backup=backup)) as restarted:
        data = restarted.get("/data-deletion/history", headers=HEADERS).json()
        assert [item["state"] for item in data["items"]] == ["completed", "completed"]
        assert all(item["backup_id"] for item in data["items"])
        assert data["items"][1]["action_id"] == preview["pending_approval"]["id"]
        assert restarted.get("/data-deletion/history").status_code == 401
    assert store.get_project(project) is not None
    assert store.get_inbox_item(inbox) is not None
    assert store.get_note_by_id(note["id"]) is not None
    assert path.read_bytes() == original
    assert unmanaged.read_text(encoding="utf-8") == "Keep me"
    with store.connect() as conn:
        assert conn.execute("SELECT count(*) FROM todo_metadata").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM todo_project_relations").fetchone()[0] == 0


def test_project_and_inbox_deletion_does_not_delete_conversion_targets_or_todos(
    database: tuple[Settings, DataStore],
) -> None:
    settings, store = database
    todo = store.insert_todo("Keep this todo")
    project = store.insert_project(
        title="Synthetic project", goal="Goal", description="", due_at=None
    )
    milestone = store.insert_project_milestone(project, title="Milestone", sequence=1, due_at=None)
    assert store.link_todo_to_project(project, todo, milestone)
    inbox = store.capture_inbox_item(input_type="text", content="Original inbox message")
    with store.connect() as conn:
        conn.execute("UPDATE inbox_items SET state='converted' WHERE id=?", (inbox,))
        conn.execute(
            "INSERT INTO inbox_conversions VALUES (?, 'todo', ?, '2026-11-01')", (inbox, todo)
        )
    with TestClient(create_app(settings, data_deletion_backup=lambda: "a" * 32)) as client:
        assert _decide(client, _stage(client, "projects", **ALL)).status_code == 200
        assert store.get_todo(todo) is not None
        assert _decide(client, _stage(client, "inbox", item_id=inbox)).status_code == 200
        assert store.get_todo(todo) is not None
    with store.connect() as conn:
        assert conn.execute("SELECT count(*) FROM project_milestones").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM inbox_conversions").fetchone()[0] == 0


def test_bulk_drift_during_backup_aborts_without_deleting_anything(
    database: tuple[Settings, DataStore],
) -> None:
    settings, store = database
    first = store.insert_todo("First")

    def backup() -> str:
        store.insert_todo("Added after preview")
        return "a" * 32

    with TestClient(create_app(settings, data_deletion_backup=backup)) as client:
        proposal = _stage(client, "todos", **ALL)
        assert _decide(client, proposal).status_code == 409
        assert _decide(client, proposal).status_code == 409
        assert len(client.get("/data-deletion?group=todos", headers=HEADERS).json()["items"]) == 2
    assert store.get_todo(first) is not None


def test_delete_fails_closed_without_backup_or_on_backup_failure(
    database: tuple[Settings, DataStore],
) -> None:
    settings, store = database
    todo = store.insert_todo("Keep me")
    with TestClient(create_app(settings)) as client:
        assert client.get("/data-deletion?group=todos", headers=HEADERS).status_code == 403

    def backup() -> str:
        raise OSError("internal diagnostic")

    with TestClient(create_app(settings, data_deletion_backup=backup)) as client:
        proposal = _stage(client, "todos", item_id=todo)
        result = _decide(client, proposal)
        assert result.status_code == 503
        receipts = client.get("/data-deletion/history", headers=HEADERS).json()["items"]
        assert receipts[0]["state"] == "not_applied" and receipts[0]["backup_id"] is None
        assert "internal diagnostic" not in result.text
        assert _decide(client, proposal).status_code == 409
    assert store.get_todo(todo) is not None


def test_failed_receipt_commit_does_not_delete_the_item(
    database: tuple[Settings, DataStore],
) -> None:
    settings, store = database
    todo = store.insert_todo("Keep this if recording the result fails")

    def backup() -> str:
        with sqlite3.connect(store.db_path.with_name("data-deletion-receipts.db")) as conn:
            conn.execute(
                """CREATE TRIGGER synthetic_receipt_write_failure
                   BEFORE UPDATE OF state ON receipts
                   WHEN NEW.state = 'completed'
                   BEGIN SELECT RAISE(ABORT, 'synthetic receipt failure'); END"""
            )
        return "a" * 32

    with TestClient(create_app(settings, data_deletion_backup=backup)) as client:
        assert _decide(client, _stage(client, "todos", item_id=todo)).status_code == 409
        receipts = client.get("/data-deletion/history", headers=HEADERS).json()["items"]
        assert receipts[0]["state"] == "unconfirmed"
        assert receipts[0]["backup_id"] is None
        assert store.get_todo(todo) is not None
