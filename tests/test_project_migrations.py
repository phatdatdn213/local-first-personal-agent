"""Versioned Project migration and backup acceptance on temporary SQLite."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from src.memory.project_migrations import (
    PROJECT_SCHEMA_COMPONENT,
    ProjectMigrationError,
    inspect_project_schema,
    migrate_projects_v1,
)
from src.memory.store import DataStore
from src.services import backup_archive as backup_archive_module
from src.services.backup import BackupService
from src.services.projects import ProjectService

SNAPSHOT_ID = "7" * 32
PASSPHRASE = "phase seven backup passphrase"


def _store(root: Path) -> DataStore:
    store = DataStore(root / "data")
    store.initialize()
    return store


def test_migration_requires_exact_approval_and_verified_backup(tmp_path: Path) -> None:
    store = _store(tmp_path)
    before = inspect_project_schema(store.db_path)
    assert before.version == 0
    assert before.migration_required
    assert not before.ready

    with pytest.raises(ProjectMigrationError, match="approval_required"):
        migrate_projects_v1(
            store.db_path,
            approved=False,
            verified_backup_snapshot_id=SNAPSHOT_ID,
        )
    with pytest.raises(ProjectMigrationError, match="verified_backup_required"):
        migrate_projects_v1(
            store.db_path,
            approved=True,
            verified_backup_snapshot_id="not-a-receipt",
        )
    assert inspect_project_schema(store.db_path) == before


def test_migration_v1_preserves_legacy_data_and_records_receipt(tmp_path: Path) -> None:
    store = _store(tmp_path)
    todo_id = store.insert_todo("Todo trước migration")

    result = migrate_projects_v1(
        store.db_path,
        approved=True,
        verified_backup_snapshot_id=SNAPSHOT_ID,
    )

    assert result.applied
    assert result.source_version == 0
    assert result.target_version == 1
    assert inspect_project_schema(store.db_path).ready
    assert store.get_todo(todo_id)["title"] == "Todo trước migration"  # type: ignore[index]
    with sqlite3.connect(store.db_path) as connection:
        receipt = connection.execute(
            """SELECT version, backup_snapshot_id FROM schema_migrations
               WHERE component = ?""",
            (PROJECT_SCHEMA_COMPONENT,),
        ).fetchone()
    assert receipt == (1, SNAPSHOT_ID)

    repeated = migrate_projects_v1(
        store.db_path,
        approved=True,
        verified_backup_snapshot_id="8" * 32,
    )
    assert not repeated.applied
    assert repeated.source_version == 1
    with sqlite3.connect(store.db_path) as connection:
        assert connection.execute(
            "SELECT backup_snapshot_id FROM schema_migrations WHERE component = ?",
            (PROJECT_SCHEMA_COMPONENT,),
        ).fetchone() == (SNAPSHOT_ID,)


def test_migration_rolls_back_all_project_ddl_on_failure(tmp_path: Path) -> None:
    store = _store(tmp_path)
    with sqlite3.connect(store.db_path) as connection:
        connection.execute("CREATE INDEX idx_projects_status ON todos(title)")

    with pytest.raises(sqlite3.OperationalError, match="already exists"):
        migrate_projects_v1(
            store.db_path,
            approved=True,
            verified_backup_snapshot_id=SNAPSHOT_ID,
        )

    with sqlite3.connect(store.db_path) as connection:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
    assert "projects" not in tables
    assert "project_milestones" not in tables
    assert "todo_project_relations" not in tables
    assert "schema_migrations" not in tables


def test_encrypted_backup_round_trip_keeps_migrated_project_data(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(backup_archive_module, "_SCRYPT_N", 1 << 10)
    source = _store(tmp_path / "source")
    migrate_projects_v1(
        source.db_path,
        approved=True,
        verified_backup_snapshot_id=SNAPSHOT_ID,
    )
    project_id = ProjectService(source).create(
        title="Project backup",
        goal="Khôi phục đúng dữ liệu",
        description="Synthetic",
    )
    source_notes = tmp_path / "source" / "notes"
    source_receipts = tmp_path / "source" / "receipts.json"
    backup = BackupService(source.db_path.parent, source_notes, source_receipts)
    archive = tmp_path / "project-v1.tlbackup"
    metadata = backup.create(
        archive,
        PASSPHRASE,
        confirmed_stopped=True,
        snapshot_id="9" * 32,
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

    restored = ProjectService(target).get(project_id)
    assert restored is not None
    assert restored["title"] == "Project backup"
    assert restored["goal"] == "Khôi phục đúng dữ liệu"
