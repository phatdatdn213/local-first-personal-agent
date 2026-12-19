"""Encrypted, local-only backup and restore for persistent user data.

The format is intentionally narrow.  It contains one SQLite snapshot and the
regular Markdown files referenced by the snapshot's ``notes`` table.  Runtime
authorization, credentials, configuration and in-memory conversation state are
never included.
"""

from __future__ import annotations

import io
import os
import re
import secrets
import sqlite3
import stat
import tempfile
import unicodedata
import uuid
import zipfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from typing import Any
from urllib.parse import quote

from src.services.backup_archive import (
    BACKUP_VERSION,
    MANIFEST_MAX_BYTES as _MANIFEST_MAX_BYTES,
    MAX_ARCHIVE_BYTES as _MAX_ARCHIVE_BYTES,
    MAX_PAYLOAD_BYTES as _MAX_PAYLOAD_BYTES,
    canonical_json as _canonical_json,
    decrypt as _decrypt,
    encrypt as _encrypt,
    sha256 as _sha256,
    strict_json as _strict_json,
    validate_passphrase as _validate_passphrase,
)
from src.services.backup_errors import BackupError
from src.services.managed_markdown import VaultHealthScanner
from src.memory.store import DataStore

ARCHIVE_SUFFIX = ".tlbackup"
BACKUP_FORMAT = "tro-ly-local-backup"
DATABASE_SCHEMA_VERSION = 1

_MAX_DATABASE_BYTES = 96 * 1024 * 1024
_MAX_NOTE_BYTES = 8 * 1024 * 1024
_MAX_NOTES = 4_096
_SHA256_RE = re.compile(r"\A[0-9a-f]{64}\Z")
_SNAPSHOT_ID_RE = re.compile(r"\A[0-9a-f]{32}\Z")
_SLUG_RE = re.compile(r"\A[\w-]{1,128}\Z", flags=re.UNICODE)
_PROCESS_LOCK = RLock()

_EXPECTED_SCHEMA: dict[str, tuple[str, ...]] = {
    "memories": ("id", "content", "category", "embedding", "created_at"),
    "todos": (
        "id",
        "title",
        "description",
        "due_at",
        "completed",
        "created_at",
    ),
    "profile": ("key", "value"),
    "calendar_events": (
        "id",
        "title",
        "description",
        "start_at",
        "end_at",
        "location",
        "source",
        "external_id",
        "created_at",
    ),
    "notes": (
        "id",
        "title",
        "slug",
        "file_path",
        "tags",
        "created_at",
        "updated_at",
    ),
    "scheduled_tasks": (
        "id",
        "title",
        "prompt",
        "run_at",
        "cron",
        "channel",
        "status",
        "created_at",
        "last_run_at",
    ),
}

_OPTIONAL_SCHEMA: dict[str, tuple[str, ...]] = {
    "daily_todo_rules": ("id", "title", "description", "last_day", "last_todo_id", "active"),
    "todo_repeat_intervals": ("rule_id", "interval", "anchor_day"),
    # Backward-compatible Phase 2 extension. Older v1 archives may not have
    # this table; DataStore.initialize() creates it on the next application
    # start. No unknown table is accepted.
    "todo_metadata": (
        "todo_id",
        "archived_at",
        "remind_at",
        "updated_at",
    ),
    # Local Morning Briefing history. It is optional so v1 archives created
    # before the feature remain restorable.
    "morning_briefings": (
        "id",
        "local_date",
        "timezone",
        "event_count",
        "upcoming_count",
        "first_upcoming_at",
        "events_json",
        "notification_status",
        "created_at",
        "notified_at",
    ),
    # Projects & Goals is an explicit migration. Legacy v1 archives remain
    # valid, while a migrated database must carry the complete versioned set.
    "schema_migrations": (
        "component",
        "version",
        "applied_at",
        "backup_snapshot_id",
    ),
    "projects": (
        "id",
        "title",
        "goal",
        "description",
        "status",
        "due_at",
        "created_at",
        "updated_at",
        "completed_at",
        "archived_at",
        "data_class",
    ),
    "project_milestones": (
        "id",
        "project_id",
        "title",
        "sequence",
        "due_at",
        "status",
    ),
    "todo_project_relations": (
        "todo_id",
        "project_id",
        "milestone_id",
        "linked_at",
    ),
    "focus_sessions": (
        "id",
        "local_date",
        "timezone",
        "todo_id",
        "todo_title",
        "project_id",
        "project_title",
        "started_at",
        "ended_at",
        "duration_seconds",
        "end_status",
        "reflection",
        "created_at",
    ),
    "daily_focus_targets": (
        "local_date",
        "timezone",
        "target_sessions",
        "created_at",
        "updated_at",
    ),
    "inbox_items": (
        "id",
        "input_type",
        "content",
        "state",
        "created_at",
        "updated_at",
        "reviewed_at",
        "converted_at",
        "archived_at",
    ),
    "inbox_conversions": (
        "inbox_item_id",
        "conversion_type",
        "target_id",
        "converted_at",
    ),
}


@dataclass(frozen=True)
class BackupMetadata:
    """Non-payload metadata safe for CLI status output."""

    snapshot_id: str
    created_at: str
    file_count: int
    total_bytes: int
    archive_sha256: str


@dataclass(frozen=True)
class RestoreResult:
    """Outcome of one confirmed restore."""

    metadata: BackupMetadata
    rollback_path: Path | None = field(default=None, repr=False)
    blocked_scheduled_tasks: int = 0
    receipt_quarantined: bool = False


@dataclass(frozen=True)
class _NotePayload:
    note_id: int
    slug: str
    archive_path: str
    data: bytes = field(repr=False)


@dataclass(frozen=True)
class _VerifiedPayload:
    metadata: BackupMetadata
    database: bytes = field(repr=False)
    notes: tuple[_NotePayload, ...] = field(repr=False)


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalized_name(value: str) -> str:
    return unicodedata.normalize("NFC", value).casefold()


def _validate_archive_name(name: str) -> None:
    if (
        not isinstance(name, str)
        or not name
        or len(name) > 512
        or "\x00" in name
        or "\\" in name
        or name.startswith("/")
        or name.endswith("/")
    ):
        raise BackupError("Backup chứa tên file không an toàn.")
    parts = name.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise BackupError("Backup chứa tên file không an toàn.")


def _validate_slug(slug: object) -> str:
    if (
        not isinstance(slug, str)
        or _SLUG_RE.fullmatch(slug) is None
        or slug in {".", ".."}
        or "/" in slug
        or "\\" in slug
    ):
        raise BackupError("Backup chứa note metadata không hợp lệ.")
    return slug


def _zip_info(name: str) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name)
    info.compress_type = zipfile.ZIP_STORED
    info.create_system = 3
    info.external_attr = (stat.S_IFREG | 0o600) << 16
    return info


def _write_zip(manifest: dict[str, Any], files: dict[str, bytes]) -> bytes:
    manifest_bytes = _canonical_json(manifest)
    if len(manifest_bytes) > _MANIFEST_MAX_BYTES:
        raise BackupError("Manifest backup vượt giới hạn an toàn.")
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", allowZip64=False) as archive:
        archive.writestr(_zip_info("manifest.json"), manifest_bytes)
        for name, data in files.items():
            archive.writestr(_zip_info(name), data)
    value = stream.getvalue()
    if len(value) > _MAX_PAYLOAD_BYTES + _MANIFEST_MAX_BYTES:
        raise BackupError("Dữ liệu backup vượt giới hạn an toàn.")
    return value


def _read_regular(path: Path, limit: int) -> bytes:
    try:
        before = path.lstat()
    except OSError as error:
        raise BackupError("Không thể đọc file dữ liệu cần backup.") from error
    if (
        stat.S_ISLNK(before.st_mode)
        or not stat.S_ISREG(before.st_mode)
        or before.st_nlink != 1
        or before.st_size < 0
        or before.st_size > limit
    ):
        raise BackupError("File dữ liệu cần backup không an toàn.")
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        descriptor = os.open(path, flags)
    except OSError as error:
        raise BackupError("Không thể đọc file dữ liệu cần backup.") from error
    try:
        opened = os.fstat(descriptor)
        if (
            not stat.S_ISREG(opened.st_mode)
            or opened.st_nlink != 1
            or opened.st_dev != before.st_dev
            or opened.st_ino != before.st_ino
        ):
            raise BackupError("File dữ liệu đã thay đổi trong lúc backup.")
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = os.read(descriptor, min(1024 * 1024, limit + 1 - total))
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
            if total > limit:
                raise BackupError("File dữ liệu vượt giới hạn an toàn.")
        after = os.fstat(descriptor)
        if (
            after.st_dev != opened.st_dev
            or after.st_ino != opened.st_ino
            or after.st_size != opened.st_size
            or after.st_mtime_ns != opened.st_mtime_ns
            or total != opened.st_size
        ):
            raise BackupError("File dữ liệu đã thay đổi trong lúc backup.")
        return b"".join(chunks)
    finally:
        os.close(descriptor)


def _chmod_exact(path: Path, mode: int) -> None:
    try:
        os.chmod(path, mode)
    except OSError as error:
        raise BackupError("Không thể áp dụng quyền file an toàn.") from error


def _fsync_directory(path: Path) -> None:
    flags = os.O_RDONLY
    if hasattr(os, "O_DIRECTORY"):
        flags |= os.O_DIRECTORY
    try:
        descriptor = os.open(path, flags)
    except OSError:
        return
    try:
        os.fsync(descriptor)
    except OSError:
        pass
    finally:
        os.close(descriptor)


def _publish_new_file(destination: Path, data: bytes) -> Path:
    parent = destination.parent
    parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if parent.is_symlink():
        raise BackupError("Thư mục backup không an toàn.")
    try:
        descriptor, raw_temp = tempfile.mkstemp(
            prefix=f".{destination.name}.",
            suffix=".tmp",
            dir=parent,
        )
    except OSError as error:
        raise BackupError("Không thể tạo file backup tạm.") from error
    temp_path = Path(raw_temp)
    linked = False
    published = False
    try:
        os.fchmod(descriptor, 0o600)
        view = memoryview(data)
        offset = 0
        while offset < len(view):
            offset += os.write(descriptor, view[offset:])
        os.fsync(descriptor)
        os.close(descriptor)
        descriptor = -1
        try:
            os.link(temp_path, destination)
        except FileExistsError as error:
            raise BackupError("File backup đích đã tồn tại; không ghi đè.") from error
        except OSError as error:
            raise BackupError("Không thể publish file backup an toàn.") from error
        linked = True
        _chmod_exact(destination, 0o600)
        _fsync_directory(parent)
        published = True
        return destination
    finally:
        if descriptor >= 0:
            os.close(descriptor)
        try:
            temp_path.unlink(missing_ok=True)
        except OSError:
            pass
        if linked and not published:
            try:
                destination.unlink(missing_ok=True)
            except OSError:
                pass


def _sqlite_uri(path: Path) -> str:
    return f"file:{quote(str(path.resolve()), safe='/')}?mode=ro"


def _quick_check(connection: sqlite3.Connection) -> None:
    rows = connection.execute("PRAGMA quick_check").fetchall()
    if not rows or any(tuple(row) != ("ok",) for row in rows):
        raise BackupError("SQLite snapshot không vượt qua kiểm tra integrity.")


def _validate_schema(connection: sqlite3.Connection) -> None:
    rows = connection.execute(
        "SELECT name FROM sqlite_master "
        "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()
    tables = {row[0] for row in rows if isinstance(row[0], str)}
    required_tables = set(_EXPECTED_SCHEMA)
    allowed_tables = required_tables | set(_OPTIONAL_SCHEMA)
    if not required_tables <= tables or not tables <= allowed_tables:
        raise BackupError("SQLite snapshot không tương thích schema hiện tại.")
    if "todo_repeat_intervals" in tables and "daily_todo_rules" not in tables:
        raise BackupError("SQLite snapshot thiếu bảng quy tắc lặp Todo.")
    expected_schema = {
        **_EXPECTED_SCHEMA,
        **{table: columns for table, columns in _OPTIONAL_SCHEMA.items() if table in tables},
    }
    for table, expected_columns in expected_schema.items():
        if table in {"todos", "projects"}:
            continue
        columns = tuple(
            row[1] for row in connection.execute(f'PRAGMA table_info("{table}")').fetchall()
        )
        if columns != expected_columns:
            raise BackupError("SQLite snapshot không tương thích schema hiện tại.")
    todo_columns = tuple(
        row[1] for row in connection.execute('PRAGMA table_info("todos")').fetchall()
    )
    legacy_todo_columns = _EXPECTED_SCHEMA["todos"]
    activity_todo_columns = (*legacy_todo_columns, "completed_at")
    if todo_columns not in {legacy_todo_columns, activity_todo_columns}:
        raise BackupError("SQLite snapshot không tương thích schema Todo.")

    project_columns = (
        tuple(row[1] for row in connection.execute('PRAGMA table_info("projects")').fetchall())
        if "projects" in tables
        else ()
    )
    project_v2_columns = _OPTIONAL_SCHEMA["projects"]
    project_v1_columns = project_v2_columns[:-1]
    if project_columns and project_columns not in {project_v1_columns, project_v2_columns}:
        raise BackupError("SQLite snapshot không tương thích schema Project.")

    project_tables = {"projects", "project_milestones", "todo_project_relations"}
    present_project_tables = tables & project_tables
    if present_project_tables and present_project_tables != project_tables:
        raise BackupError("SQLite snapshot không tương thích schema Project.")
    if present_project_tables:
        if "schema_migrations" not in tables:
            raise BackupError("SQLite snapshot không tương thích schema Project.")
        row = connection.execute(
            "SELECT version FROM schema_migrations WHERE component = 'projects_goals'"
        ).fetchone()
        expected_project_version = 2 if project_columns == project_v2_columns else 1
        if row is None or tuple(row) != (expected_project_version,):
            raise BackupError("SQLite snapshot không tương thích schema Project.")

    activity_tables = {"focus_sessions", "daily_focus_targets"}
    present_activity_tables = tables & activity_tables
    if present_activity_tables and present_activity_tables != activity_tables:
        raise BackupError("SQLite snapshot không tương thích Activity History.")
    if present_activity_tables:
        if "schema_migrations" not in tables or todo_columns != activity_todo_columns:
            raise BackupError("SQLite snapshot không tương thích Activity History.")
        row = connection.execute(
            "SELECT version FROM schema_migrations WHERE component = 'activity_history'"
        ).fetchone()
        if row is None or tuple(row) != (1,):
            raise BackupError("SQLite snapshot không tương thích Activity History.")
    elif todo_columns == activity_todo_columns:
        raise BackupError("SQLite snapshot thiếu Activity History tables.")

    inbox_tables = {"inbox_items", "inbox_conversions"}
    present_inbox_tables = tables & inbox_tables
    if present_inbox_tables and present_inbox_tables != inbox_tables:
        raise BackupError("SQLite snapshot không tương thích Local Inbox.")
    if present_inbox_tables:
        if "schema_migrations" not in tables:
            raise BackupError("SQLite snapshot không tương thích Local Inbox.")
        row = connection.execute(
            "SELECT version FROM schema_migrations WHERE component = 'local_inbox'"
        ).fetchone()
        if row is None or tuple(row) != (1,):
            raise BackupError("SQLite snapshot không tương thích Local Inbox.")

    if "schema_migrations" in tables:
        expected_components = set()
        if present_project_tables:
            expected_components.add("projects_goals")
        if present_activity_tables:
            expected_components.add("activity_history")
        if present_inbox_tables:
            expected_components.add("local_inbox")
        components = {
            row[0]
            for row in connection.execute("SELECT component FROM schema_migrations").fetchall()
        }
        if components != expected_components:
            raise BackupError("SQLite snapshot chứa migration receipt không được hỗ trợ.")


def _validate_sqlite_file(path: Path) -> None:
    try:
        connection = sqlite3.connect(_sqlite_uri(path), uri=True)
    except sqlite3.Error as error:
        raise BackupError("Không thể mở SQLite snapshot.") from error
    try:
        _quick_check(connection)
        _validate_schema(connection)
    except sqlite3.Error as error:
        raise BackupError("SQLite snapshot không hợp lệ.") from error
    finally:
        connection.close()


def _snapshot_sqlite(source: Path, destination: Path) -> None:
    _read_regular(source, _MAX_DATABASE_BYTES)
    try:
        source_connection = sqlite3.connect(_sqlite_uri(source), uri=True)
        target_connection = sqlite3.connect(destination)
    except sqlite3.Error as error:
        raise BackupError("Không thể mở database để tạo snapshot.") from error
    try:
        _quick_check(source_connection)
        _validate_schema(source_connection)
        source_connection.backup(target_connection)
        target_connection.commit()
        _quick_check(target_connection)
        _validate_schema(target_connection)
    except sqlite3.Error as error:
        raise BackupError("Không thể tạo SQLite snapshot nhất quán.") from error
    finally:
        target_connection.close()
        source_connection.close()
    _chmod_exact(destination, 0o600)


def _note_rows(database: Path) -> list[tuple[int, str, str]]:
    try:
        connection = sqlite3.connect(_sqlite_uri(database), uri=True)
        rows = connection.execute("SELECT id, slug, file_path FROM notes ORDER BY id").fetchall()
    except sqlite3.Error as error:
        raise BackupError("Không thể đọc note metadata từ snapshot.") from error
    finally:
        try:
            connection.close()
        except UnboundLocalError:
            pass
    result: list[tuple[int, str, str]] = []
    for note_id, slug, file_path in rows:
        if type(note_id) is not int or note_id <= 0 or not isinstance(file_path, str):
            raise BackupError("Snapshot chứa note metadata không hợp lệ.")
        result.append((note_id, _validate_slug(slug), file_path))
    if len(result) > _MAX_NOTES:
        raise BackupError("Số lượng note vượt giới hạn backup.")
    return result


def _assert_unique_note_targets(rows: list[tuple[int, str, str]]) -> None:
    seen: set[str] = set()
    for _, slug, _ in rows:
        normalized = _normalized_name(f"{slug}.md")
        if normalized in seen:
            raise BackupError("Note metadata tạo tên file trùng hoặc mơ hồ.")
        seen.add(normalized)


def _canonical_root(path: Path, *, required: bool) -> Path:
    try:
        if path.is_symlink():
            raise BackupError("Storage root không được là symlink.")
        if required and not path.is_dir():
            raise BackupError("Storage root cần backup không tồn tại.")
        return path.resolve(strict=required)
    except OSError as error:
        raise BackupError("Không thể xác minh storage root.") from error


def _collect_note_payloads(
    database: Path,
    notes_dir: Path,
) -> tuple[tuple[_NotePayload, ...], dict[str, bytes]]:
    rows = _note_rows(database)
    _assert_unique_note_targets(rows)
    if not rows:
        return (), {}
    root = _canonical_root(notes_dir, required=True)
    notes: list[_NotePayload] = []
    files: dict[str, bytes] = {}
    total = 0
    for note_id, slug, raw_path in rows:
        path = Path(raw_path)
        try:
            resolved = path.resolve(strict=True)
        except (OSError, RuntimeError) as error:
            raise BackupError("Note được tham chiếu không tồn tại.") from error
        expected = (root / f"{slug}.md").resolve(strict=False)
        if resolved != expected or not resolved.is_relative_to(root):
            raise BackupError("Note metadata trỏ ra ngoài notes vault.")
        data = _read_regular(resolved, _MAX_NOTE_BYTES)
        total += len(data)
        if total > _MAX_PAYLOAD_BYTES:
            raise BackupError("Tổng dữ liệu note vượt giới hạn backup.")
        archive_path = f"payload/notes/{note_id}.md"
        note = _NotePayload(note_id, slug, archive_path, data)
        notes.append(note)
        files[archive_path] = data
    return tuple(notes), files


def _file_record(
    path: str,
    kind: str,
    data: bytes,
    *,
    note_id: int | None = None,
    slug: str | None = None,
) -> dict[str, Any]:
    record: dict[str, Any] = {
        "kind": kind,
        "path": path,
        "sha256": _sha256(data),
        "size": len(data),
    }
    if note_id is not None:
        record["note_id"] = note_id
    if slug is not None:
        record["slug"] = slug
    return record


def _manifest_and_files(
    database: bytes,
    notes: tuple[_NotePayload, ...],
    note_files: dict[str, bytes],
    *,
    snapshot_id: str,
    created_at: str,
) -> tuple[dict[str, Any], dict[str, bytes]]:
    files: dict[str, bytes] = {"payload/assistant.db": database, **note_files}
    records = [
        _file_record(
            "payload/assistant.db",
            "database",
            database,
        )
    ]
    records.extend(
        _file_record(
            note.archive_path,
            "note",
            note.data,
            note_id=note.note_id,
            slug=note.slug,
        )
        for note in notes
    )
    total_bytes = sum(len(value) for value in files.values())
    if total_bytes > _MAX_PAYLOAD_BYTES:
        raise BackupError("Tổng dữ liệu vượt giới hạn backup.")
    manifest = {
        "created_at": created_at,
        "database_schema_version": DATABASE_SCHEMA_VERSION,
        "excludes": [
            "authorization",
            "credentials",
            "environment",
            "runtime_sessions",
        ],
        "files": records,
        "format": BACKUP_FORMAT,
        "snapshot_id": snapshot_id,
        "version": BACKUP_VERSION,
    }
    return manifest, files


def _manifest_metadata(
    manifest: dict[str, Any],
    archive_sha256: str,
) -> BackupMetadata:
    records = manifest["files"]
    return BackupMetadata(
        snapshot_id=manifest["snapshot_id"],
        created_at=manifest["created_at"],
        file_count=len(records),
        total_bytes=sum(record["size"] for record in records),
        archive_sha256=archive_sha256,
    )


def _validate_manifest_record(record: object) -> tuple[str, str, int, str, int | None, str | None]:
    if not isinstance(record, dict):
        raise BackupError("Manifest backup không hợp lệ.")
    kind = record.get("kind")
    expected_keys = {"kind", "path", "sha256", "size"}
    if kind == "note":
        expected_keys |= {"note_id", "slug"}
    if set(record) != expected_keys or kind not in {"database", "note"}:
        raise BackupError("Manifest backup không hợp lệ.")
    path = record.get("path")
    size = record.get("size")
    digest = record.get("sha256")
    if (
        not isinstance(path, str)
        or type(size) is not int
        or size < 0
        or not isinstance(digest, str)
        or _SHA256_RE.fullmatch(digest) is None
    ):
        raise BackupError("Manifest backup không hợp lệ.")
    _validate_archive_name(path)
    note_id: int | None = None
    slug: str | None = None
    if kind == "database":
        if path != "payload/assistant.db" or size > _MAX_DATABASE_BYTES:
            raise BackupError("Manifest database không hợp lệ.")
    else:
        note_id = record.get("note_id")
        slug = _validate_slug(record.get("slug"))
        if (
            type(note_id) is not int
            or note_id <= 0
            or path != f"payload/notes/{note_id}.md"
            or size > _MAX_NOTE_BYTES
        ):
            raise BackupError("Manifest note không hợp lệ.")
    return path, kind, size, digest, note_id, slug


def _validate_manifest(manifest: object) -> dict[str, Any]:
    if (
        not isinstance(manifest, dict)
        or set(manifest)
        != {
            "created_at",
            "database_schema_version",
            "excludes",
            "files",
            "format",
            "snapshot_id",
            "version",
        }
        or manifest.get("format") != BACKUP_FORMAT
        or type(manifest.get("version")) is not int
        or manifest.get("version") != BACKUP_VERSION
        or type(manifest.get("database_schema_version")) is not int
        or manifest.get("database_schema_version") != DATABASE_SCHEMA_VERSION
        or manifest.get("excludes")
        != [
            "authorization",
            "credentials",
            "environment",
            "runtime_sessions",
        ]
        or not isinstance(manifest.get("created_at"), str)
        or not isinstance(manifest.get("snapshot_id"), str)
        or _SNAPSHOT_ID_RE.fullmatch(manifest["snapshot_id"]) is None
        or not isinstance(manifest.get("files"), list)
        or not 1 <= len(manifest["files"]) <= _MAX_NOTES + 1
    ):
        raise BackupError("Manifest backup không tương thích.")
    try:
        created_at = datetime.fromisoformat(manifest["created_at"])
    except ValueError as error:
        raise BackupError("Manifest backup có thời gian không hợp lệ.") from error
    if created_at.tzinfo is None:
        raise BackupError("Manifest backup có thời gian không hợp lệ.")
    return manifest


def _parse_zip(plaintext: bytes, archive_sha256: str) -> _VerifiedPayload:
    try:
        archive = zipfile.ZipFile(io.BytesIO(plaintext), "r")
    except (zipfile.BadZipFile, ValueError) as error:
        raise BackupError("Payload backup không phải archive hợp lệ.") from error
    with archive:
        infos = archive.infolist()
        if not 2 <= len(infos) <= _MAX_NOTES + 2:
            raise BackupError("Backup có số lượng entry không hợp lệ.")
        names: set[str] = set()
        normalized_names: set[str] = set()
        for info in infos:
            _validate_archive_name(info.filename)
            normalized = _normalized_name(info.filename)
            if info.filename in names or normalized in normalized_names:
                raise BackupError("Backup chứa entry trùng hoặc mơ hồ.")
            names.add(info.filename)
            normalized_names.add(normalized)
            file_type = stat.S_IFMT(info.external_attr >> 16)
            if (
                info.is_dir()
                or info.flag_bits & 0x1
                or info.compress_type != zipfile.ZIP_STORED
                or (file_type not in {0, stat.S_IFREG})
                or info.file_size < 0
                or info.compress_size != info.file_size
            ):
                raise BackupError("Backup chứa entry không được hỗ trợ.")
        try:
            manifest_info = archive.getinfo("manifest.json")
        except KeyError as error:
            raise BackupError("Backup thiếu manifest.") from error
        if manifest_info.file_size > _MANIFEST_MAX_BYTES:
            raise BackupError("Manifest backup vượt giới hạn.")
        manifest_raw = archive.read(manifest_info)
        manifest = _validate_manifest(_strict_json(manifest_raw))
        if _canonical_json(manifest) != manifest_raw:
            raise BackupError("Manifest backup không canonical.")

        database: bytes | None = None
        notes: list[_NotePayload] = []
        expected_names = {"manifest.json"}
        note_targets: set[str] = set()
        total_bytes = 0
        saw_database = False
        for raw_record in manifest["files"]:
            path, kind, size, digest, note_id, slug = _validate_manifest_record(raw_record)
            if path in expected_names:
                raise BackupError("Manifest backup chứa entry trùng.")
            expected_names.add(path)
            try:
                info = archive.getinfo(path)
            except KeyError as error:
                raise BackupError("Backup thiếu payload đã khai báo.") from error
            if info.file_size != size:
                raise BackupError("Kích thước payload không khớp manifest.")
            data = archive.read(info)
            total_bytes += len(data)
            if total_bytes > _MAX_PAYLOAD_BYTES or _sha256(data) != digest:
                raise BackupError("Payload backup không vượt qua integrity check.")
            if kind == "database":
                if saw_database:
                    raise BackupError("Backup chứa nhiều database.")
                database = data
                saw_database = True
            else:
                assert note_id is not None and slug is not None
                normalized_target = _normalized_name(f"{slug}.md")
                if normalized_target in note_targets:
                    raise BackupError("Backup chứa note target trùng hoặc mơ hồ.")
                note_targets.add(normalized_target)
                notes.append(_NotePayload(note_id, slug, path, data))
        if not saw_database or database is None or names != expected_names:
            raise BackupError("Backup chứa entry thiếu hoặc ngoài allowlist.")

    _validate_database_bytes(database, tuple(notes))
    metadata = _manifest_metadata(manifest, archive_sha256)
    return _VerifiedPayload(metadata, database, tuple(notes))


def _validate_database_bytes(
    database: bytes,
    notes: tuple[_NotePayload, ...],
) -> None:
    if len(database) > _MAX_DATABASE_BYTES:
        raise BackupError("SQLite snapshot vượt giới hạn.")
    with tempfile.TemporaryDirectory(prefix="troly-backup-verify-") as raw_dir:
        directory = Path(raw_dir)
        _chmod_exact(directory, 0o700)
        path = directory / "assistant.db"
        path.write_bytes(database)
        _chmod_exact(path, 0o600)
        _validate_sqlite_file(path)
        rows = _note_rows(path)
    expected = [(note.note_id, note.slug) for note in notes]
    actual = [(note_id, slug) for note_id, slug, _ in rows]
    if actual != expected:
        raise BackupError("Note payload không khớp SQLite metadata.")


@contextmanager
def _maintenance_lock(lock_path: Path) -> Iterator[None]:
    lock_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    flags = os.O_RDWR | os.O_CREAT
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        descriptor = os.open(lock_path, flags, 0o600)
    except OSError as error:
        raise BackupError("Không thể tạo maintenance lock.") from error
    _chmod_exact(lock_path, 0o600)
    with _PROCESS_LOCK:
        locked = False
        try:
            try:
                import fcntl

                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                locked = True
            except ImportError:
                locked = True
            except BlockingIOError as error:
                raise BackupError("Một tác vụ backup/restore khác đang chạy.") from error
            yield
        finally:
            if locked:
                try:
                    import fcntl

                    fcntl.flock(descriptor, fcntl.LOCK_UN)
                except (ImportError, OSError):
                    pass
            os.close(descriptor)


class BackupService:
    """Create, verify and restore one bounded encrypted local snapshot."""

    def __init__(
        self,
        data_dir: Path,
        notes_dir: Path,
        scheduler_receipts_path: Path,
        *,
        failure_hook: Callable[[str], None] | None = None,
    ) -> None:
        self._data_dir = Path(data_dir)
        self._notes_dir = Path(notes_dir)
        self._scheduler_receipts_path = Path(scheduler_receipts_path)
        self._database_path = self._data_dir / "assistant.db"
        self._lock_path = self._data_dir.parent / ".troly-backup.lock"
        self._failure_hook = failure_hook

    def _checkpoint(self, stage: str) -> None:
        if self._failure_hook is not None:
            self._failure_hook(stage)

    def _validate_output_path(self, output_path: Path) -> Path:
        output = Path(output_path).expanduser()
        if output.suffix != ARCHIVE_SUFFIX or not output.name:
            raise BackupError(f"File backup phải có đuôi {ARCHIVE_SUFFIX}.")
        if output.exists() or output.is_symlink():
            raise BackupError("File backup đích đã tồn tại; không ghi đè.")
        try:
            parent = output.parent.resolve(strict=False)
            destination = parent / output.name
            data_root = self._data_dir.resolve(strict=False)
            notes_root = self._notes_dir.resolve(strict=False)
        except (OSError, RuntimeError) as error:
            raise BackupError("Đường dẫn backup không hợp lệ.") from error
        if destination.is_relative_to(data_root) or destination.is_relative_to(notes_root):
            raise BackupError("File backup phải nằm ngoài storage đang được snapshot.")
        return destination

    def _create_locked(
        self,
        output_path: Path,
        passphrase: str,
        *,
        snapshot_id: str | None = None,
    ) -> BackupMetadata:
        if not self._database_path.exists():
            raise BackupError("Database chưa tồn tại; không có dữ liệu để backup.")
        data_root = _canonical_root(self._data_dir, required=True)
        try:
            database_parent = self._database_path.parent.resolve(strict=True)
        except (OSError, RuntimeError) as error:
            raise BackupError("Không thể xác minh DATA_DIR khi backup.") from error
        if database_parent != data_root:
            raise BackupError("Database không nằm trực tiếp trong DATA_DIR đã xác minh.")
        output = self._validate_output_path(output_path)
        effective_snapshot_id = snapshot_id or uuid.uuid4().hex
        if _SNAPSHOT_ID_RE.fullmatch(effective_snapshot_id) is None:
            raise BackupError("Snapshot ID không hợp lệ.")
        with tempfile.TemporaryDirectory(
            prefix="troly-backup-",
            dir=output.parent if output.parent.exists() else None,
        ) as raw_dir:
            directory = Path(raw_dir)
            _chmod_exact(directory, 0o700)
            database_snapshot = directory / "assistant.db"
            _snapshot_sqlite(self._database_path, database_snapshot)
            vault_health = VaultHealthScanner(
                DataStore(directory),
                self._notes_dir,
            ).scan()
            if vault_health.status != "healthy":
                raise BackupError("Managed Markdown có drift; backup đã dừng an toàn.")
            notes, note_files = _collect_note_payloads(
                database_snapshot,
                self._notes_dir,
            )
            database = _read_regular(database_snapshot, _MAX_DATABASE_BYTES)
            created_at = _utcnow()
            manifest, files = _manifest_and_files(
                database,
                notes,
                note_files,
                snapshot_id=effective_snapshot_id,
                created_at=created_at,
            )
            plaintext = _write_zip(manifest, files)
            encrypted = _encrypt(plaintext, passphrase)
        if len(encrypted) > _MAX_ARCHIVE_BYTES:
            raise BackupError("File backup vượt giới hạn an toàn.")
        _publish_new_file(output, encrypted)
        return _manifest_metadata(manifest, _sha256(encrypted))

    def create(
        self,
        output_path: Path,
        passphrase: str,
        *,
        confirmed_stopped: bool,
        snapshot_id: str | None = None,
    ) -> BackupMetadata:
        """Create a new encrypted snapshot without overwriting any file."""

        if confirmed_stopped is not True:
            raise BackupError("Cần xác nhận app và scheduler đã dừng trước khi backup.")
        _validate_passphrase(passphrase)
        if not self._database_path.exists():
            raise BackupError("Database chưa tồn tại; không có dữ liệu để backup.")
        with _maintenance_lock(self._lock_path):
            return self._create_locked(
                output_path,
                passphrase,
                snapshot_id=snapshot_id,
            )

    def create_online_consistent(
        self,
        output_path: Path,
        passphrase: str,
        *,
        snapshot_id: str | None = None,
    ) -> BackupMetadata:
        """Create a read-only online snapshot for the scheduled backup owner.

        SQLite is copied through its backup API. Note bytes are selected from
        that copied metadata and read with the existing regular-file bounds.
        This path never pauses, restores, or mutates canonical storage.
        """

        _validate_passphrase(passphrase)
        if not self._database_path.exists():
            raise BackupError("Database chưa tồn tại; không có dữ liệu để backup.")
        with _maintenance_lock(self._lock_path):
            return self._create_locked(
                output_path,
                passphrase,
                snapshot_id=snapshot_id,
            )

    def _load_verified(
        self,
        archive_path: Path,
        passphrase: str,
    ) -> _VerifiedPayload:
        archive = Path(archive_path)
        if archive.suffix != ARCHIVE_SUFFIX:
            raise BackupError(f"File backup phải có đuôi {ARCHIVE_SUFFIX}.")
        encrypted = _read_regular(archive, _MAX_ARCHIVE_BYTES)
        plaintext = _decrypt(encrypted, passphrase)
        return _parse_zip(plaintext, _sha256(encrypted))

    def verify(
        self,
        archive_path: Path,
        passphrase: str,
    ) -> BackupMetadata:
        """Verify encryption, manifest, hashes, SQLite and note parity."""

        return self._load_verified(archive_path, passphrase).metadata

    def _default_rollback_path(
        self,
        archive_path: Path,
        incoming_snapshot_id: str,
    ) -> Path:
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        return Path(archive_path).parent / (
            f"pre-restore-{timestamp}-{incoming_snapshot_id[:8]}-{uuid.uuid4().hex[:8]}"
            f"{ARCHIVE_SUFFIX}"
        )

    def _stage_database(
        self,
        database: bytes,
        notes: tuple[_NotePayload, ...],
    ) -> tuple[Path, int]:
        self._data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        if self._data_dir.is_symlink():
            raise BackupError("DATA_DIR không được là symlink khi restore.")
        _chmod_exact(self._data_dir, 0o700)
        descriptor, raw_path = tempfile.mkstemp(
            prefix=".assistant-restore-",
            suffix=".db",
            dir=self._data_dir,
        )
        path = Path(raw_path)
        try:
            os.fchmod(descriptor, 0o600)
            view = memoryview(database)
            offset = 0
            while offset < len(view):
                offset += os.write(descriptor, view[offset:])
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
        try:
            connection = sqlite3.connect(path)
            blocked = connection.execute(
                "UPDATE scheduled_tasks SET status = 'blocked' "
                "WHERE status IN ('pending', 'running')"
            ).rowcount
            target_root = self._notes_dir.resolve(strict=False)
            for note in notes:
                target = (target_root / f"{note.slug}.md").resolve(strict=False)
                updated = connection.execute(
                    "UPDATE notes SET file_path = ? WHERE id = ? AND slug = ?",
                    (str(target), note.note_id, note.slug),
                ).rowcount
                if updated != 1:
                    raise BackupError("Không thể rewrite note path khi restore.")
            connection.commit()
            _quick_check(connection)
            _validate_schema(connection)
        except (sqlite3.Error, BackupError):
            path.unlink(missing_ok=True)
            raise
        finally:
            try:
                connection.close()
            except UnboundLocalError:
                pass
        _chmod_exact(path, 0o600)
        return path, blocked

    def _stage_notes(
        self,
        notes: tuple[_NotePayload, ...],
    ) -> tuple[Path, dict[Path, Path]]:
        parent = self._notes_dir.parent
        parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if parent.is_symlink() or self._notes_dir.is_symlink():
            raise BackupError("NOTES_DIR không được là symlink khi restore.")
        raw_dir = tempfile.mkdtemp(prefix=".troly-notes-stage-", dir=parent)
        stage_dir = Path(raw_dir)
        _chmod_exact(stage_dir, 0o700)
        mapping: dict[Path, Path] = {}
        normalized: set[str] = set()
        try:
            for note in notes:
                target = self._notes_dir / f"{note.slug}.md"
                target_key = _normalized_name(target.name)
                if target_key in normalized:
                    raise BackupError("Restore tạo note target trùng hoặc mơ hồ.")
                normalized.add(target_key)
                staged = stage_dir / f"{note.note_id}.md"
                staged.write_bytes(note.data)
                _chmod_exact(staged, 0o600)
                mapping[staged] = target
        except Exception:
            for child in stage_dir.iterdir():
                child.unlink(missing_ok=True)
            stage_dir.rmdir()
            raise
        return stage_dir, mapping

    def _current_managed_notes(self) -> set[Path]:
        if not self._database_path.exists():
            return set()
        _validate_sqlite_file(self._database_path)
        rows = _note_rows(self._database_path)
        _assert_unique_note_targets(rows)
        root = _canonical_root(self._notes_dir, required=bool(rows))
        result: set[Path] = set()
        for _, slug, raw_path in rows:
            try:
                resolved = Path(raw_path).resolve(strict=True)
            except (OSError, RuntimeError) as error:
                raise BackupError("Current note metadata không nhất quán.") from error
            expected = (root / f"{slug}.md").resolve(strict=False)
            if resolved != expected or not resolved.is_relative_to(root):
                raise BackupError("Current note metadata trỏ ngoài notes vault.")
            _read_regular(resolved, _MAX_NOTE_BYTES)
            result.add(resolved)
        return result

    def _validate_restore_targets(
        self,
        note_mapping: dict[Path, Path],
        current_managed_notes: set[Path],
    ) -> None:
        if self._database_path.is_symlink():
            raise BackupError("Database target không được là symlink.")
        for target in note_mapping.values():
            if target.is_symlink():
                raise BackupError("Note target không được là symlink.")
            if target.exists():
                resolved = target.resolve(strict=True)
                if resolved not in current_managed_notes:
                    raise BackupError("Restore sẽ đè một file note không được quản lý.")
        receipt = self._scheduler_receipts_path
        if receipt.is_symlink():
            raise BackupError("Scheduler receipt path không được là symlink.")
        if receipt.exists():
            _read_regular(receipt, 2 * 1024 * 1024)

    def _quarantine_path(self, snapshot_id: str) -> Path:
        receipt = self._scheduler_receipts_path
        return receipt.with_name(
            f"{receipt.name}.quarantined-{snapshot_id[:8]}-{uuid.uuid4().hex[:8]}"
        )

    def _quarantine_receipt(self, snapshot_id: str) -> Path:
        receipt = self._scheduler_receipts_path
        for _ in range(16):
            quarantine = self._quarantine_path(snapshot_id)
            try:
                os.link(receipt, quarantine)
            except FileExistsError:
                continue
            except OSError as error:
                raise BackupError("Không thể quarantine scheduler receipt.") from error
            try:
                receipt.unlink()
                _chmod_exact(quarantine, 0o600)
            except Exception:
                quarantine.unlink(missing_ok=True)
                raise
            return quarantine
        raise BackupError("Không thể tạo tên quarantine an toàn.")

    def restore(
        self,
        archive_path: Path,
        passphrase: str,
        *,
        confirmed_stopped: bool,
        confirmation_snapshot_id: str,
        rollback_output: Path | None = None,
    ) -> RestoreResult:
        """Restore one verified snapshot with pre-backup and in-process rollback."""

        if confirmed_stopped is not True:
            raise BackupError("Cần xác nhận app và scheduler đã dừng trước khi restore.")
        payload = self._load_verified(archive_path, passphrase)
        if not isinstance(confirmation_snapshot_id, str) or not secrets.compare_digest(
            confirmation_snapshot_id,
            payload.metadata.snapshot_id,
        ):
            raise BackupError("Snapshot ID xác nhận không khớp; chưa restore.")

        with _maintenance_lock(self._lock_path):
            rollback_path: Path | None = None
            if self._database_path.exists():
                rollback_path = (
                    Path(rollback_output)
                    if rollback_output is not None
                    else self._default_rollback_path(
                        archive_path,
                        payload.metadata.snapshot_id,
                    )
                )
                self._create_locked(rollback_path, passphrase)

            staged_database: Path | None = None
            note_stage_dir: Path | None = None
            rollback_db_dir: Path | None = None
            rollback_notes_dir: Path | None = None
            old_database: Path | None = None
            old_sidecars: list[tuple[Path, Path]] = []
            moved_old_notes: list[tuple[Path, Path]] = []
            installed_notes: list[Path] = []
            installed_database = False
            quarantined_receipt: Path | None = None
            blocked = 0
            cleanup_rollback_dirs = False
            try:
                staged_database, blocked = self._stage_database(
                    payload.database,
                    payload.notes,
                )
                note_stage_dir, note_mapping = self._stage_notes(payload.notes)
                current_managed = self._current_managed_notes()
                self._validate_restore_targets(note_mapping, current_managed)

                rollback_db_dir = Path(
                    tempfile.mkdtemp(prefix=".troly-db-rollback-", dir=self._data_dir)
                )
                _chmod_exact(rollback_db_dir, 0o700)
                notes_parent = self._notes_dir.parent
                rollback_notes_dir = Path(
                    tempfile.mkdtemp(prefix=".troly-notes-rollback-", dir=notes_parent)
                )
                _chmod_exact(rollback_notes_dir, 0o700)

                receipt = self._scheduler_receipts_path
                if receipt.exists():
                    quarantined_receipt = self._quarantine_receipt(payload.metadata.snapshot_id)
                self._checkpoint("after_receipt_quarantined")

                self._notes_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
                _chmod_exact(self._notes_dir, 0o700)
                for index, current in enumerate(sorted(current_managed, key=str)):
                    rollback_note = rollback_notes_dir / f"{index}.md"
                    os.replace(current, rollback_note)
                    moved_old_notes.append((current, rollback_note))
                self._checkpoint("after_old_notes_moved")

                if self._database_path.exists():
                    old_database = rollback_db_dir / "assistant.db"
                    os.replace(self._database_path, old_database)
                for suffix in ("-wal", "-shm", "-journal"):
                    sidecar = Path(f"{self._database_path}{suffix}")
                    if sidecar.exists():
                        if sidecar.is_symlink():
                            raise BackupError("SQLite sidecar không an toàn.")
                        rollback_sidecar = rollback_db_dir / sidecar.name
                        os.replace(sidecar, rollback_sidecar)
                        old_sidecars.append((sidecar, rollback_sidecar))
                self._checkpoint("after_old_database_moved")

                for staged, target in note_mapping.items():
                    os.replace(staged, target)
                    _chmod_exact(target, 0o600)
                    installed_notes.append(target)
                self._checkpoint("after_notes_installed")

                os.replace(staged_database, self._database_path)
                staged_database = None
                installed_database = True
                _chmod_exact(self._database_path, 0o600)
                self._checkpoint("after_database_installed")

                _validate_sqlite_file(self._database_path)
                for note in payload.notes:
                    restored = self._notes_dir / f"{note.slug}.md"
                    if _sha256(_read_regular(restored, _MAX_NOTE_BYTES)) != _sha256(note.data):
                        raise BackupError("Note restore không vượt qua integrity check.")
                self._checkpoint("after_restore_verified")
                _fsync_directory(self._data_dir)
                _fsync_directory(self._notes_dir)
                cleanup_rollback_dirs = True
            except Exception as error:
                try:
                    if installed_database:
                        self._database_path.unlink(missing_ok=True)
                    for target in installed_notes:
                        target.unlink(missing_ok=True)
                    if old_database is not None and old_database.exists():
                        os.replace(old_database, self._database_path)
                    for original, rollback_sidecar in old_sidecars:
                        if rollback_sidecar.exists():
                            os.replace(rollback_sidecar, original)
                    for original, rollback_note in moved_old_notes:
                        if rollback_note.exists():
                            original.parent.mkdir(parents=True, exist_ok=True)
                            os.replace(rollback_note, original)
                    if quarantined_receipt is not None and quarantined_receipt.exists():
                        self._scheduler_receipts_path.parent.mkdir(
                            parents=True,
                            exist_ok=True,
                        )
                        os.replace(
                            quarantined_receipt,
                            self._scheduler_receipts_path,
                        )
                    cleanup_rollback_dirs = True
                except OSError as rollback_error:
                    raise BackupError(
                        "Restore thất bại và rollback tự động không hoàn tất; "
                        "hãy dùng pre-restore backup."
                    ) from rollback_error
                if isinstance(error, BackupError):
                    raise
                raise BackupError(
                    "Restore thất bại; dữ liệu trước restore đã được khôi phục."
                ) from error
            finally:
                if staged_database is not None:
                    staged_database.unlink(missing_ok=True)
                if note_stage_dir is not None:
                    try:
                        for child in note_stage_dir.iterdir():
                            child.unlink(missing_ok=True)
                        note_stage_dir.rmdir()
                    except OSError:
                        pass
                for directory in (rollback_db_dir, rollback_notes_dir):
                    if directory is None:
                        continue
                    if not cleanup_rollback_dirs:
                        continue
                    try:
                        for child in directory.iterdir():
                            child.unlink(missing_ok=True)
                        directory.rmdir()
                    except OSError:
                        pass

            return RestoreResult(
                metadata=payload.metadata,
                rollback_path=rollback_path,
                blocked_scheduled_tasks=blocked,
                receipt_quarantined=quarantined_receipt is not None,
            )
