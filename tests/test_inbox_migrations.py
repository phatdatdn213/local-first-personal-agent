"""Versioned Local Inbox migration acceptance on temporary SQLite."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from src.memory.inbox_migrations import (
    INBOX_SCHEMA_COMPONENT,
    InboxMigrationError,
    inspect_inbox_schema,
    migrate_inbox_v1,
)
from src.memory.store import DataStore
from src.services import backup_archive as backup_archive_module
from src.services.backup import BackupService
from src.services.inbox import InboxService
from src.services.notes import NotesService

SNAPSHOT_ID = "d" * 32
PASSPHRASE = "phase ten local inbox passphrase"


def _store(root: Path) -> DataStore:
    store = DataStore(root / "data")
    store.initialize()
    return store


def test_inbox_migration_requires_approval_and_verified_backup(tmp_path: Path) -> None:
    store = _store(tmp_path)
    before = inspect_inbox_schema(store.db_path)
    assert before.migration_required and not before.ready
    with pytest.raises(InboxMigrationError, match="approval_required"):
        migrate_inbox_v1(
            store.db_path,
            approved=False,
            verified_backup_snapshot_id=SNAPSHOT_ID,
        )
    with pytest.raises(InboxMigrationError, match="verified_backup_required"):
        migrate_inbox_v1(
            store.db_path,
            approved=True,
            verified_backup_snapshot_id="bad",
        )
    assert inspect_inbox_schema(store.db_path) == before


def test_inbox_migration_preserves_data_records_receipt_and_is_repeatable(
    tmp_path: Path,
) -> None:
    store = _store(tmp_path)
    todo_id = store.insert_todo("Trước Inbox migration")
    result = migrate_inbox_v1(
        store.db_path,
        approved=True,
        verified_backup_snapshot_id=SNAPSHOT_ID,
    )
    assert result.applied and inspect_inbox_schema(store.db_path).ready
    assert store.get_todo(todo_id)["title"] == "Trước Inbox migration"  # type: ignore[index]
    repeated = migrate_inbox_v1(
        store.db_path,
        approved=True,
        verified_backup_snapshot_id="e" * 32,
    )
    assert not repeated.applied
    with sqlite3.connect(store.db_path) as connection:
        assert connection.execute(
            "SELECT version, backup_snapshot_id FROM schema_migrations WHERE component = ?",
            (INBOX_SCHEMA_COMPONENT,),
        ).fetchone() == (1, SNAPSHOT_ID)


def test_inbox_migration_rolls_back_all_ddl_on_failure(tmp_path: Path) -> None:
    store = _store(tmp_path)
    with sqlite3.connect(store.db_path) as connection:
        connection.execute("CREATE INDEX idx_inbox_items_state ON todos(title)")
    with pytest.raises(sqlite3.OperationalError, match="already exists"):
        migrate_inbox_v1(
            store.db_path,
            approved=True,
            verified_backup_snapshot_id=SNAPSHOT_ID,
        )
    with sqlite3.connect(store.db_path) as connection:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
    assert "inbox_items" not in tables
    assert "inbox_conversions" not in tables
    assert "schema_migrations" not in tables


def test_encrypted_backup_round_trip_keeps_inbox_data(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(backup_archive_module, "_SCRYPT_N", 1 << 10)
    source = _store(tmp_path / "source")
    migrate_inbox_v1(
        source.db_path,
        approved=True,
        verified_backup_snapshot_id=SNAPSHOT_ID,
    )
    service = InboxService(source, NotesService(source, tmp_path / "source" / "notes"))
    item_id = service.capture(input_type="text", content="Synthetic backup capture")
    backup = BackupService(
        source.db_path.parent,
        tmp_path / "source" / "notes",
        tmp_path / "source" / "receipts.json",
    )
    archive = tmp_path / "inbox-v1.tlbackup"
    metadata = backup.create(
        archive,
        PASSPHRASE,
        confirmed_stopped=True,
        snapshot_id="f" * 32,
    )
    assert backup.verify(archive, PASSPHRASE) == metadata

    target = _store(tmp_path / "target")
    target_backup = BackupService(
        target.db_path.parent,
        tmp_path / "target" / "notes",
        tmp_path / "target" / "receipts.json",
    )
    target_backup.restore(
        archive,
        PASSPHRASE,
        confirmed_stopped=True,
        confirmation_snapshot_id=metadata.snapshot_id,
        rollback_output=tmp_path / "target-rollback.tlbackup",
    )
    restored = InboxService(target, NotesService(target, tmp_path / "target" / "notes"))
    assert restored.get(item_id)["content"] == "Synthetic backup capture"  # type: ignore[index]
