"""Versioned Activity History migration and backup tests on temporary SQLite."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from src.memory.activity_migrations import (
    ACTIVITY_SCHEMA_COMPONENT,
    ActivityMigrationError,
    inspect_activity_schema,
    migrate_activity_history_v1,
)
from src.memory.project_migrations import migrate_projects_v1
from src.memory.store import DataStore
from src.services import backup_archive as backup_archive_module
from src.services.activity_history import ActivityHistoryService, ReviewPeriod
from src.services.backup import BackupService

SNAPSHOT_ID = "a" * 32
PASSPHRASE = "phase eight backup passphrase"


def _store(root: Path) -> DataStore:
    store = DataStore(root / "data")
    store.initialize()
    migrate_projects_v1(
        store.db_path,
        approved=True,
        verified_backup_snapshot_id="7" * 32,
    )
    return store


def test_activity_migration_requires_projects_approval_and_backup(tmp_path: Path) -> None:
    legacy = DataStore(tmp_path / "legacy")
    legacy.initialize()
    status = inspect_activity_schema(legacy.db_path)
    assert status.error_code == "projects_schema_required"
    assert not status.migration_required

    store = _store(tmp_path / "ready")
    before = inspect_activity_schema(store.db_path)
    assert before.version == 0
    assert before.migration_required

    with pytest.raises(ActivityMigrationError, match="approval_required"):
        migrate_activity_history_v1(
            store.db_path,
            approved=False,
            verified_backup_snapshot_id=SNAPSHOT_ID,
        )
    with pytest.raises(ActivityMigrationError, match="verified_backup_required"):
        migrate_activity_history_v1(
            store.db_path,
            approved=True,
            verified_backup_snapshot_id="invalid",
        )
    assert inspect_activity_schema(store.db_path) == before


def test_activity_migration_preserves_todos_and_starts_timestamped_completion(
    tmp_path: Path,
) -> None:
    store = _store(tmp_path)
    legacy_completed = store.insert_todo("Legacy complete")
    assert store.complete_todo(legacy_completed)

    result = migrate_activity_history_v1(
        store.db_path,
        approved=True,
        verified_backup_snapshot_id=SNAPSHOT_ID,
    )

    assert result.applied
    assert result.source_version == 0
    assert result.target_version == 1
    assert result.history_started_at
    status = inspect_activity_schema(store.db_path)
    assert status.ready
    assert status.history_started_at == result.history_started_at
    assert store.get_todo(legacy_completed)["completed_at"] is None  # type: ignore[index]

    current = store.insert_todo("Timestamped complete")
    assert store.complete_todo(current)
    assert store.get_todo(current)["completed_at"] is not None  # type: ignore[index]
    with sqlite3.connect(store.db_path) as connection:
        receipt = connection.execute(
            """SELECT version, backup_snapshot_id FROM schema_migrations
               WHERE component = ?""",
            (ACTIVITY_SCHEMA_COMPONENT,),
        ).fetchone()
    assert receipt == (1, SNAPSHOT_ID)

    repeated = migrate_activity_history_v1(
        store.db_path,
        approved=True,
        verified_backup_snapshot_id="b" * 32,
    )
    assert not repeated.applied
    assert repeated.history_started_at == result.history_started_at

    with sqlite3.connect(store.db_path) as connection:
        connection.execute(
            "UPDATE schema_migrations SET applied_at = 'invalid' WHERE component = ?",
            (ACTIVITY_SCHEMA_COMPONENT,),
        )
    assert inspect_activity_schema(store.db_path).error_code == "invalid_start"


def test_activity_migration_rolls_back_todo_alter_and_tables_on_failure(tmp_path: Path) -> None:
    store = _store(tmp_path)
    with sqlite3.connect(store.db_path) as connection:
        connection.execute("CREATE INDEX idx_focus_sessions_local_date ON todos(title)")

    with pytest.raises(sqlite3.OperationalError, match="already exists"):
        migrate_activity_history_v1(
            store.db_path,
            approved=True,
            verified_backup_snapshot_id=SNAPSHOT_ID,
        )

    with sqlite3.connect(store.db_path) as connection:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        columns = tuple(row[1] for row in connection.execute('PRAGMA table_info("todos")'))
        receipt = connection.execute(
            "SELECT 1 FROM schema_migrations WHERE component = ?",
            (ACTIVITY_SCHEMA_COMPONENT,),
        ).fetchone()
    assert "focus_sessions" not in tables
    assert "daily_focus_targets" not in tables
    assert "completed_at" not in columns
    assert receipt is None


def test_encrypted_backup_round_trip_keeps_activity_history(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(backup_archive_module, "_SCRYPT_N", 1 << 10)
    source = _store(tmp_path / "source")
    migrate_activity_history_v1(
        source.db_path,
        approved=True,
        verified_backup_snapshot_id=SNAPSHOT_ID,
    )
    service = ActivityHistoryService(source)
    assert service.record_focus(
        session_id="focus-backup",
        local_date="2026-08-12",
        timezone_name="Asia/Ho_Chi_Minh",
        started_at="2026-08-12T01:00:00+00:00",
        ended_at="2026-08-12T01:25:00+00:00",
        duration_seconds=1500,
        end_status="completed",
        reflection="Synthetic",
    )
    assert service.set_daily_target(
        local_date="2026-08-12",
        timezone_name="Asia/Ho_Chi_Minh",
        target_sessions=2,
    )

    backup = BackupService(
        source.db_path.parent,
        tmp_path / "source" / "notes",
        tmp_path / "source" / "receipts.json",
    )
    archive = tmp_path / "activity-v1.tlbackup"
    metadata = backup.create(
        archive,
        PASSPHRASE,
        confirmed_stopped=True,
        snapshot_id="c" * 32,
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
    restored = ActivityHistoryService(target).review(
        period=ReviewPeriod.DAILY,
        anchor_date="2026-08-12",
        timezone_name="Asia/Ho_Chi_Minh",
    )
    assert restored["focus"]["completed_sessions"] == 1
    assert restored["daily_goals"][0]["target_sessions"] == 2
