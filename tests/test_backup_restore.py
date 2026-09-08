"""Security and recovery contract for the local backup service."""

from __future__ import annotations

import io
import json
import os
import sqlite3
import stat
import zipfile
from dataclasses import dataclass
from pathlib import Path

import pytest

from src.memory.store import DataStore
from src.services import backup as backup_module
from src.services import backup_archive as backup_archive_module
from src.services.backup import BackupError, BackupService
from src.services.notes import NotesService

PASSPHRASE = "correct horse battery staple"
SNAPSHOT_ID = "a" * 32


@dataclass(frozen=True)
class SeededStorage:
    data_dir: Path
    notes_dir: Path
    receipts_path: Path
    store: DataStore
    note_slug: str
    note_path: Path


@pytest.fixture
def fast_kdf(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep tests fast while exercising the same Scrypt/AES-GCM code path."""

    assert backup_archive_module._SCRYPT_N >= 1 << 15
    monkeypatch.setattr(backup_archive_module, "_SCRYPT_N", 1 << 10)


def _seed_storage(
    root: Path,
    label: str,
    *,
    scheduled_statuses: tuple[str, ...] = (),
) -> SeededStorage:
    data_dir = root / "custom-data"
    notes_dir = root / "custom-note-vault"
    receipts_path = root / "runtime-auth" / "scheduler_receipts.json"
    store = DataStore(data_dir)
    store.initialize()
    store.insert_memory(f"memory-{label}", category="test", embedding=[0.1, 0.2])
    store.insert_todo(f"todo-{label}", description=f"description-{label}")
    store.set_profile_field("owner", label)
    store.insert_calendar_event(
        f"calendar-{label}",
        "2030-01-02T03:04:05+00:00",
        description=f"calendar-description-{label}",
    )
    store.insert_morning_briefing_if_absent(
        local_date="2030-01-02",
        timezone_name="Asia/Ho_Chi_Minh",
        events=[
            {
                "id": 1,
                "title": f"briefing-{label}",
                "start_at": "2030-01-02T10:04:05+07:00",
                "end_at": None,
                "location": "",
                "source": "local",
            }
        ],
        event_count=1,
        upcoming_count=1,
        first_upcoming_at="2030-01-02T10:04:05+07:00",
        created_at="2030-01-02T00:00:00+00:00",
    )
    note = NotesService(store, notes_dir).create(
        f"Ghi chú {label}",
        content=f"# note-content-{label}\n",
        tags=["backup", label],
    )
    for index, status in enumerate(scheduled_statuses):
        task_id = store.insert_scheduled_task(
            title=f"scheduled-{label}-{index}",
            prompt=f"scheduled-prompt-{label}-{index}",
            run_at="2099-01-01T00:00:00+00:00",
        )
        if status != "pending":
            assert store.update_scheduled_task_status(task_id, status)
    return SeededStorage(
        data_dir=data_dir,
        notes_dir=notes_dir,
        receipts_path=receipts_path,
        store=store,
        note_slug=note["slug"],
        note_path=Path(note["file_path"]),
    )


def _service(storage: SeededStorage, **kwargs: object) -> BackupService:
    return BackupService(
        storage.data_dir,
        storage.notes_dir,
        storage.receipts_path,
        **kwargs,
    )


def _database_rows(path: Path, query: str) -> list[tuple[object, ...]]:
    connection = sqlite3.connect(path)
    try:
        return connection.execute(query).fetchall()
    finally:
        connection.close()


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def _replace_database_payload(plaintext: bytes, database: bytes) -> bytes:
    """Return a canonical payload whose manifest honestly describes a new DB."""

    with zipfile.ZipFile(io.BytesIO(plaintext), "r") as archive:
        manifest = json.loads(archive.read("manifest.json"))
        files = {name: archive.read(name) for name in archive.namelist() if name != "manifest.json"}
    files["payload/assistant.db"] = database
    for record in manifest["files"]:
        if record["kind"] == "database":
            record["size"] = len(database)
            record["sha256"] = backup_module._sha256(database)
    return backup_module._write_zip(manifest, files)


def test_encrypted_round_trip_custom_roots_blocks_tasks_and_preserves_authority(
    tmp_path: Path,
    fast_kdf: None,
) -> None:
    source = _seed_storage(
        tmp_path / "source",
        "source",
        scheduled_statuses=("pending", "running", "completed"),
    )
    source.note_path.write_text(
        source.note_path.read_text(encoding="utf-8").replace(
            "# note-content-source", "# body edited in Obsidian"
        ),
        encoding="utf-8",
    )
    source_todo = source.store.list_todos(status="active")[0]
    assert source.store.set_todo_reminder(
        source_todo["id"],
        "2030-01-02T02:30:00+00:00",
    )
    assert source.store.complete_todo(source_todo["id"])
    assert source.store.archive_todo(source_todo["id"])
    source.receipts_path.parent.mkdir(parents=True)
    source.receipts_path.write_text("SOURCE-RECEIPT-MUST-NOT-BE-BACKED-UP", encoding="utf-8")
    source_grants = source.data_dir / "approval_grants.json"
    source_grants.write_text("SOURCE-GRANT-MUST-NOT-BE-BACKED-UP", encoding="utf-8")

    archive = tmp_path / "backups" / "source.tlbackup"
    metadata = _service(source).create(
        archive,
        PASSPHRASE,
        confirmed_stopped=True,
        snapshot_id=SNAPSHOT_ID,
    )
    assert metadata.snapshot_id == SNAPSHOT_ID
    assert metadata.file_count == 2
    assert metadata.archive_sha256 == backup_module._sha256(archive.read_bytes())
    assert _mode(archive) == 0o600
    assert _service(source).verify(archive, PASSPHRASE) == metadata

    target = _seed_storage(tmp_path / "target", "target")
    target_grants = target.data_dir / "approval_grants.json"
    target_grants.write_text("CURRENT-GRANTS-MUST-SURVIVE", encoding="utf-8")
    target.receipts_path.parent.mkdir(parents=True)
    target.receipts_path.write_text("CURRENT-RECEIPT-MUST-BE-QUARANTINED", encoding="utf-8")
    rollback = tmp_path / "backups" / "pre-restore.tlbackup"

    result = _service(target).restore(
        archive,
        PASSPHRASE,
        confirmed_stopped=True,
        confirmation_snapshot_id=SNAPSHOT_ID,
        rollback_output=rollback,
    )

    assert result.metadata == metadata
    assert result.rollback_path == rollback
    assert result.blocked_scheduled_tasks == 2
    assert result.receipt_quarantined
    assert rollback.exists()
    assert _service(target).verify(rollback, PASSPHRASE).snapshot_id != SNAPSHOT_ID

    assert target.store.get_profile_data()["owner"] == "source"
    restored_todo = target.store.list_todos(status="archived")[0]
    assert restored_todo["title"] == "todo-source"
    assert restored_todo["remind_at"] == "2030-01-02T02:30:00+00:00"
    assert target.store.get_all_memories()[0]["content"] == "memory-source"
    assert target.store.list_calendar_events()[0]["title"] == "calendar-source"
    assert target.store.list_morning_briefings()[0]["events"][0]["title"] == ("briefing-source")
    assert [
        row[0]
        for row in _database_rows(
            target.store.db_path,
            "SELECT status FROM scheduled_tasks ORDER BY id",
        )
    ] == ["blocked", "blocked", "completed"]

    restored_notes = target.store.list_notes()
    assert len(restored_notes) == 1
    restored_note_path = Path(restored_notes[0]["file_path"])
    assert restored_note_path == (target.notes_dir / f"{source.note_slug}.md").resolve()
    restored_text = restored_note_path.read_text(encoding="utf-8")
    assert restored_text.startswith("---\ntype: note\nsource: manual\n")
    assert restored_text.endswith("# body edited in Obsidian\n")
    assert not target.note_path.exists()

    assert target_grants.read_text(encoding="utf-8") == "CURRENT-GRANTS-MUST-SURVIVE"
    assert not target.receipts_path.exists()
    quarantined = list(target.receipts_path.parent.glob("scheduler_receipts.json.quarantined-*"))
    assert len(quarantined) == 1
    assert quarantined[0].read_text(encoding="utf-8") == ("CURRENT-RECEIPT-MUST-BE-QUARANTINED")
    assert _mode(target.data_dir) == 0o700
    assert _mode(target.notes_dir) == 0o700
    assert _mode(target.store.db_path) == 0o600
    assert _mode(restored_note_path) == 0o600
    assert _mode(quarantined[0]) == 0o600


def test_backup_accepts_legacy_database_without_todo_metadata(
    tmp_path: Path,
    fast_kdf: None,
) -> None:
    source = _seed_storage(tmp_path / "source", "legacy")
    connection = sqlite3.connect(source.store.db_path)
    try:
        connection.execute("DROP TABLE todo_metadata")
        connection.commit()
    finally:
        connection.close()

    archive = tmp_path / "legacy.tlbackup"
    service = _service(source)
    metadata = service.create(
        archive,
        PASSPHRASE,
        confirmed_stopped=True,
        snapshot_id=SNAPSHOT_ID,
    )

    assert service.verify(archive, PASSPHRASE) == metadata


def test_backup_accepts_legacy_database_without_morning_briefings(
    tmp_path: Path,
    fast_kdf: None,
) -> None:
    source = _seed_storage(tmp_path / "source", "legacy")
    connection = sqlite3.connect(source.store.db_path)
    try:
        connection.execute("DROP TABLE morning_briefings")
        connection.commit()
    finally:
        connection.close()

    archive = tmp_path / "legacy-no-briefing.tlbackup"
    service = _service(source)
    metadata = service.create(
        archive,
        PASSPHRASE,
        confirmed_stopped=True,
        snapshot_id=SNAPSHOT_ID,
    )

    assert service.verify(archive, PASSPHRASE) == metadata


def test_wrong_passphrase_tamper_and_confirmation_fail_before_target_mutation(
    tmp_path: Path,
    fast_kdf: None,
) -> None:
    source = _seed_storage(tmp_path / "source", "source")
    archive = tmp_path / "source.tlbackup"
    service = _service(source)
    service.create(
        archive,
        PASSPHRASE,
        confirmed_stopped=True,
        snapshot_id=SNAPSHOT_ID,
    )

    with pytest.raises(BackupError, match="Sai passphrase|thay đổi"):
        service.verify(archive, "this passphrase is wrong")

    tampered = tmp_path / "tampered.tlbackup"
    raw = bytearray(archive.read_bytes())
    raw[-1] ^= 0x01
    tampered.write_bytes(raw)
    with pytest.raises(BackupError, match="Sai passphrase|thay đổi"):
        service.verify(tampered, PASSPHRASE)

    target = _seed_storage(tmp_path / "target", "target")
    target.receipts_path.parent.mkdir(parents=True)
    target.receipts_path.write_text("receipt-before", encoding="utf-8")
    database_before = target.store.db_path.read_bytes()
    note_before = target.note_path.read_bytes()

    with pytest.raises(BackupError, match="Snapshot ID"):
        _service(target).restore(
            archive,
            PASSPHRASE,
            confirmed_stopped=True,
            confirmation_snapshot_id="b" * 32,
        )
    with pytest.raises(BackupError, match="đã dừng"):
        _service(target).restore(
            archive,
            PASSPHRASE,
            confirmed_stopped=False,
            confirmation_snapshot_id=SNAPSHOT_ID,
        )

    assert target.store.db_path.read_bytes() == database_before
    assert target.note_path.read_bytes() == note_before
    assert target.receipts_path.read_text(encoding="utf-8") == "receipt-before"
    assert not list(tmp_path.glob("pre-restore-*.tlbackup"))


def test_create_refuses_missing_database_existing_output_and_missing_confirmation(
    tmp_path: Path,
    fast_kdf: None,
) -> None:
    missing_data = tmp_path / "missing-data"
    missing = BackupService(
        missing_data,
        tmp_path / "missing-notes",
        tmp_path / "missing-receipts.json",
    )
    output = tmp_path / "missing.tlbackup"
    with pytest.raises(BackupError, match="Database chưa tồn tại"):
        missing.create(output, PASSPHRASE, confirmed_stopped=True)
    assert not missing_data.exists()
    assert not output.exists()

    seeded = _seed_storage(tmp_path / "seeded", "seeded")
    existing = tmp_path / "existing.tlbackup"
    existing.write_bytes(b"do-not-overwrite")
    with pytest.raises(BackupError, match="không ghi đè"):
        _service(seeded).create(existing, PASSPHRASE, confirmed_stopped=True)
    assert existing.read_bytes() == b"do-not-overwrite"

    unconfirmed = tmp_path / "unconfirmed.tlbackup"
    with pytest.raises(BackupError, match="đã dừng"):
        _service(seeded).create(unconfirmed, PASSPHRASE, confirmed_stopped=False)
    assert not unconfirmed.exists()


def test_backup_stops_on_managed_markdown_metadata_drift(
    tmp_path: Path,
    fast_kdf: None,
) -> None:
    storage = _seed_storage(tmp_path / "source", "drift")
    storage.note_path.write_text(
        storage.note_path.read_text(encoding="utf-8").replace(
            'title: "Ghi chú drift"', 'title: "Changed outside the app"'
        ),
        encoding="utf-8",
    )
    archive = tmp_path / "drift.tlbackup"

    with pytest.raises(BackupError, match="drift"):
        _service(storage).create(
            archive,
            PASSPHRASE,
            confirmed_stopped=True,
            snapshot_id=SNAPSHOT_ID,
        )

    assert not archive.exists()


@pytest.mark.parametrize(
    "passphrase",
    [
        "short",
        "valid-length-but-control\n",
    ],
)
def test_create_rejects_invalid_passphrase_without_output(
    tmp_path: Path,
    fast_kdf: None,
    passphrase: str,
) -> None:
    storage = _seed_storage(tmp_path / "seeded", "seeded")
    output = tmp_path / "invalid-passphrase.tlbackup"

    with pytest.raises(BackupError, match="Passphrase"):
        _service(storage).create(
            output,
            passphrase,
            confirmed_stopped=True,
        )

    assert not output.exists()


@pytest.mark.parametrize("location", ["data", "notes"])
def test_create_rejects_output_inside_managed_storage(
    tmp_path: Path,
    fast_kdf: None,
    location: str,
) -> None:
    storage = _seed_storage(tmp_path / "seeded", "seeded")
    managed_root = storage.data_dir if location == "data" else storage.notes_dir
    output = managed_root / "inside.tlbackup"

    with pytest.raises(BackupError, match="nằm ngoài storage"):
        _service(storage).create(
            output,
            PASSPHRASE,
            confirmed_stopped=True,
        )

    assert not output.exists()


def test_archive_allowlist_excludes_secret_and_authorization_files(
    tmp_path: Path,
    fast_kdf: None,
) -> None:
    storage = _seed_storage(tmp_path / "source", "source")
    sentinel = "SENSITIVE-AUTHORIZATION-SENTINEL"
    excluded = [
        storage.data_dir / ".env",
        storage.data_dir / "google_credentials.json",
        storage.data_dir / "google_calendar_token.json",
        storage.data_dir / "approval_grants.json",
        storage.data_dir / "scheduler_receipts.json",
        storage.data_dir / "arbitrary-secret.txt",
    ]
    for path in excluded:
        path.write_text(f"{sentinel}:{path.name}", encoding="utf-8")
    unmanaged = storage.notes_dir / "personal-unmanaged.md"
    unmanaged.write_text("unmanaged-note-must-not-be-backed-up", encoding="utf-8")
    obsidian_config = storage.notes_dir / ".obsidian" / "workspace.json"
    obsidian_config.parent.mkdir()
    obsidian_config.write_text("obsidian-config-must-not-be-backed-up", encoding="utf-8")

    archive = tmp_path / "allowlist.tlbackup"
    _service(storage).create(
        archive,
        PASSPHRASE,
        confirmed_stopped=True,
        snapshot_id=SNAPSHOT_ID,
    )
    plaintext = backup_module._decrypt(archive.read_bytes(), PASSPHRASE)
    assert sentinel.encode() not in plaintext
    assert b"unmanaged-note-must-not-be-backed-up" not in plaintext
    assert b"obsidian-config-must-not-be-backed-up" not in plaintext
    with zipfile.ZipFile(io.BytesIO(plaintext)) as payload:
        assert set(payload.namelist()) == {
            "manifest.json",
            "payload/assistant.db",
            "payload/notes/1.md",
        }
        manifest = json.loads(payload.read("manifest.json"))
        assert manifest["excludes"] == [
            "authorization",
            "credentials",
            "environment",
            "runtime_sessions",
        ]
    for path in excluded:
        assert path.read_text(encoding="utf-8").startswith(sentinel)


@pytest.mark.parametrize("unsafe_kind", ["missing", "outside", "symlink", "hardlink"])
def test_create_rejects_unsafe_note_references(
    tmp_path: Path,
    fast_kdf: None,
    unsafe_kind: str,
) -> None:
    root = tmp_path / unsafe_kind
    data_dir = root / "data"
    notes_dir = root / "notes"
    notes_dir.mkdir(parents=True)
    store = DataStore(data_dir)
    store.initialize()
    outside = root / "outside.md"
    outside.write_text("company-file-must-not-be-read", encoding="utf-8")
    note_path = notes_dir / "unsafe.md"
    if unsafe_kind == "outside":
        metadata_path = outside
    elif unsafe_kind == "symlink":
        note_path.symlink_to(outside)
        metadata_path = note_path
    elif unsafe_kind == "hardlink":
        os.link(outside, note_path)
        metadata_path = note_path
    else:
        metadata_path = note_path
    store.insert_note("Unsafe", "unsafe", str(metadata_path))
    service = BackupService(data_dir, notes_dir, root / "receipts.json")
    archive = root / "unsafe.tlbackup"

    with pytest.raises(BackupError):
        service.create(
            archive,
            PASSPHRASE,
            confirmed_stopped=True,
            snapshot_id=SNAPSHOT_ID,
        )
    assert not archive.exists()


def test_create_rejects_symlink_data_root(
    tmp_path: Path,
    fast_kdf: None,
) -> None:
    actual = _seed_storage(tmp_path / "actual", "actual")
    configured_data = tmp_path / "configured-data"
    configured_data.symlink_to(actual.data_dir, target_is_directory=True)
    archive = tmp_path / "symlink-root.tlbackup"
    service = BackupService(
        configured_data,
        actual.notes_dir,
        actual.receipts_path,
    )

    with pytest.raises(BackupError, match="Storage root|symlink"):
        service.create(
            archive,
            PASSPHRASE,
            confirmed_stopped=True,
            snapshot_id=SNAPSHOT_ID,
        )

    assert not archive.exists()


def test_restore_into_empty_custom_target_rewrites_note_paths(
    tmp_path: Path,
    fast_kdf: None,
) -> None:
    source = _seed_storage(
        tmp_path / "source",
        "source",
        scheduled_statuses=("pending",),
    )
    archive = tmp_path / "source.tlbackup"
    _service(source).create(
        archive,
        PASSPHRASE,
        confirmed_stopped=True,
        snapshot_id=SNAPSHOT_ID,
    )

    target_data = tmp_path / "empty-target" / "data"
    target_notes = tmp_path / "empty-target" / "notes"
    target_receipts = tmp_path / "empty-target" / "auth" / "receipts.json"
    target_service = BackupService(target_data, target_notes, target_receipts)
    result = target_service.restore(
        archive,
        PASSPHRASE,
        confirmed_stopped=True,
        confirmation_snapshot_id=SNAPSHOT_ID,
    )

    assert result.rollback_path is None
    assert result.blocked_scheduled_tasks == 1
    assert not result.receipt_quarantined
    target_store = DataStore(target_data)
    assert target_store.get_profile_data()["owner"] == "source"
    notes = target_store.list_notes()
    assert len(notes) == 1
    expected_note = (target_notes / f"{source.note_slug}.md").resolve()
    assert Path(notes[0]["file_path"]) == expected_note
    restored_text = expected_note.read_text(encoding="utf-8")
    assert restored_text.startswith("---\ntype: note\nsource: manual\n")
    assert restored_text.endswith("# note-content-source\n")
    assert _database_rows(
        target_store.db_path,
        "SELECT status FROM scheduled_tasks",
    ) == [("blocked",)]
    assert _mode(target_data) == 0o700
    assert _mode(target_notes) == 0o700
    assert _mode(target_store.db_path) == 0o600


def test_restore_refuses_untracked_note_collision_without_mutating_current_data(
    tmp_path: Path,
    fast_kdf: None,
) -> None:
    source = _seed_storage(tmp_path / "source", "source")
    archive = tmp_path / "source.tlbackup"
    _service(source).create(
        archive,
        PASSPHRASE,
        confirmed_stopped=True,
        snapshot_id=SNAPSHOT_ID,
    )

    target = _seed_storage(tmp_path / "target", "target")
    collision = target.notes_dir / f"{source.note_slug}.md"
    collision.write_text("untracked-file-must-survive", encoding="utf-8")
    database_before = target.store.db_path.read_bytes()
    current_note_before = target.note_path.read_bytes()
    rollback = tmp_path / "collision-rollback.tlbackup"

    with pytest.raises(BackupError, match="không được quản lý"):
        _service(target).restore(
            archive,
            PASSPHRASE,
            confirmed_stopped=True,
            confirmation_snapshot_id=SNAPSHOT_ID,
            rollback_output=rollback,
        )

    assert target.store.db_path.read_bytes() == database_before
    assert target.note_path.read_bytes() == current_note_before
    assert collision.read_text(encoding="utf-8") == "untracked-file-must-survive"
    assert rollback.exists()
    assert not list(target.notes_dir.parent.glob(".troly-notes-stage-*"))
    assert not list(target.notes_dir.parent.glob(".troly-notes-rollback-*"))


@pytest.mark.parametrize(
    "failure_stage",
    [
        "after_receipt_quarantined",
        "after_old_notes_moved",
        "after_old_database_moved",
        "after_notes_installed",
        "after_database_installed",
        "after_restore_verified",
    ],
)
def test_restore_failure_rolls_back_database_notes_and_receipt_at_every_checkpoint(
    tmp_path: Path,
    fast_kdf: None,
    failure_stage: str,
) -> None:
    source = _seed_storage(tmp_path / "source", "incoming")
    NotesService(source.store, source.notes_dir).create(
        "Incoming second",
        content="incoming-second-note",
    )
    archive = tmp_path / "incoming.tlbackup"
    _service(source).create(
        archive,
        PASSPHRASE,
        confirmed_stopped=True,
        snapshot_id=SNAPSHOT_ID,
    )

    target = _seed_storage(tmp_path / "target", "current")
    target.receipts_path.parent.mkdir(parents=True)
    target.receipts_path.write_text("current-receipt", encoding="utf-8")
    grants = target.data_dir / "approval_grants.json"
    grants.write_text("current-grants", encoding="utf-8")
    database_before = target.store.db_path.read_bytes()
    note_before = target.note_path.read_bytes()
    rollback = tmp_path / "pre-restore.tlbackup"

    def inject_failure(stage: str) -> None:
        if stage == failure_stage:
            raise RuntimeError("synthetic restore failure")

    restore_service = BackupService(
        target.data_dir,
        target.notes_dir,
        target.receipts_path,
        failure_hook=inject_failure,
    )
    with pytest.raises(BackupError, match="Restore thất bại"):
        restore_service.restore(
            archive,
            PASSPHRASE,
            confirmed_stopped=True,
            confirmation_snapshot_id=SNAPSHOT_ID,
            rollback_output=rollback,
        )

    assert target.store.db_path.read_bytes() == database_before
    assert target.note_path.read_bytes() == note_before
    assert target.receipts_path.read_text(encoding="utf-8") == "current-receipt"
    assert grants.read_text(encoding="utf-8") == "current-grants"
    assert rollback.exists()
    assert restore_service.verify(rollback, PASSPHRASE).file_count == 2
    assert not list(target.data_dir.glob(".troly-db-rollback-*"))
    assert not list(target.notes_dir.parent.glob(".troly-notes-stage-*"))
    assert not list(target.notes_dir.parent.glob(".troly-notes-rollback-*"))
    assert not list(target.receipts_path.parent.glob("*.quarantined-*"))
    assert sorted(path.name for path in target.notes_dir.glob("*.md")) == [target.note_path.name]


@pytest.mark.parametrize("database_kind", ["corrupt", "wrong-schema"])
def test_verify_and_restore_reject_invalid_sqlite_before_target_mutation(
    tmp_path: Path,
    fast_kdf: None,
    database_kind: str,
) -> None:
    source = _seed_storage(tmp_path / "source", "source")
    archive = tmp_path / "source.tlbackup"
    source_service = _service(source)
    source_service.create(
        archive,
        PASSPHRASE,
        confirmed_stopped=True,
        snapshot_id=SNAPSHOT_ID,
    )
    plaintext = backup_module._decrypt(archive.read_bytes(), PASSPHRASE)
    if database_kind == "corrupt":
        replacement = b"not-a-sqlite-database"
    else:
        wrong_schema_path = tmp_path / "wrong-schema.db"
        connection = sqlite3.connect(wrong_schema_path)
        try:
            connection.execute("CREATE TABLE unexpected (id INTEGER PRIMARY KEY)")
            connection.commit()
        finally:
            connection.close()
        replacement = wrong_schema_path.read_bytes()
    malicious_plaintext = _replace_database_payload(plaintext, replacement)
    malicious = tmp_path / f"{database_kind}.tlbackup"
    malicious.write_bytes(backup_module._encrypt(malicious_plaintext, PASSPHRASE))

    with pytest.raises(BackupError, match="SQLite|schema"):
        source_service.verify(malicious, PASSPHRASE)

    target = _seed_storage(tmp_path / "target", "target")
    database_before = target.store.db_path.read_bytes()
    note_before = target.note_path.read_bytes()
    with pytest.raises(BackupError, match="SQLite|schema"):
        _service(target).restore(
            malicious,
            PASSPHRASE,
            confirmed_stopped=True,
            confirmation_snapshot_id=SNAPSHOT_ID,
        )
    assert target.store.db_path.read_bytes() == database_before
    assert target.note_path.read_bytes() == note_before


def test_verify_rejects_malicious_archive_entries_and_enforces_archive_quota(
    tmp_path: Path,
    fast_kdf: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    storage = _seed_storage(tmp_path / "source", "source")
    archive = tmp_path / "source.tlbackup"
    service = _service(storage)
    service.create(
        archive,
        PASSPHRASE,
        confirmed_stopped=True,
        snapshot_id=SNAPSHOT_ID,
    )
    plaintext = backup_module._decrypt(archive.read_bytes(), PASSPHRASE)

    traversal_stream = io.BytesIO(plaintext)
    with zipfile.ZipFile(traversal_stream, "a") as payload:
        payload.writestr("../escape.txt", b"escape")
    traversal = tmp_path / "traversal.tlbackup"
    traversal.write_bytes(backup_module._encrypt(traversal_stream.getvalue(), PASSPHRASE))
    with pytest.raises(BackupError, match="tên file không an toàn"):
        service.verify(traversal, PASSPHRASE)

    symlink_stream = io.BytesIO(plaintext)
    symlink = zipfile.ZipInfo("payload/symlink")
    symlink.compress_type = zipfile.ZIP_STORED
    symlink.create_system = 3
    symlink.external_attr = (stat.S_IFLNK | 0o777) << 16
    with zipfile.ZipFile(symlink_stream, "a") as payload:
        payload.writestr(symlink, b"../../outside")
    symlink_archive = tmp_path / "symlink.tlbackup"
    symlink_archive.write_bytes(backup_module._encrypt(symlink_stream.getvalue(), PASSPHRASE))
    with pytest.raises(BackupError, match="entry không được hỗ trợ"):
        service.verify(symlink_archive, PASSPHRASE)

    collision_stream = io.BytesIO(plaintext)
    with zipfile.ZipFile(collision_stream, "a") as payload:
        payload.writestr("MANIFEST.JSON", b"collision")
    collision = tmp_path / "collision.tlbackup"
    collision.write_bytes(backup_module._encrypt(collision_stream.getvalue(), PASSPHRASE))
    with pytest.raises(BackupError, match="trùng hoặc mơ hồ"):
        service.verify(collision, PASSPHRASE)

    monkeypatch.setattr(backup_module, "_MAX_ARCHIVE_BYTES", archive.stat().st_size - 1)
    with pytest.raises(BackupError, match="không an toàn|kích thước"):
        service.verify(archive, PASSPHRASE)
