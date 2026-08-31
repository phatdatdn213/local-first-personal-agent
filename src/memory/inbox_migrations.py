"""Explicit, versioned schema migration for the local Inbox.

Application bootstrap deliberately does not call this module. Runtime data may
only be migrated after a verified encrypted backup and an explicit approval.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

INBOX_SCHEMA_COMPONENT = "local_inbox"
INBOX_SCHEMA_VERSION = 1
_SNAPSHOT_ID_RE = re.compile(r"\A[0-9a-f]{32}\Z")
_INBOX_TABLES = frozenset({"inbox_items", "inbox_conversions"})


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


class InboxMigrationError(RuntimeError):
    """Raised when the Inbox schema cannot be inspected or migrated safely."""


@dataclass(frozen=True)
class InboxSchemaStatus:
    version: int
    target_version: int
    ready: bool
    migration_required: bool
    error_code: str | None = None


@dataclass(frozen=True)
class InboxMigrationResult:
    source_version: int
    target_version: int
    backup_snapshot_id: str
    applied: bool


def _table_names(connection: sqlite3.Connection) -> set[str]:
    return {
        str(row[0])
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        )
    }


def _columns(connection: sqlite3.Connection, table: str) -> tuple[str, ...]:
    return tuple(str(row[1]) for row in connection.execute(f'PRAGMA table_info("{table}")'))


def _inspect_connection(connection: sqlite3.Connection) -> InboxSchemaStatus:
    tables = _table_names(connection)
    inbox_tables = tables & _INBOX_TABLES
    has_migrations = "schema_migrations" in tables
    if not inbox_tables and not has_migrations:
        return InboxSchemaStatus(0, INBOX_SCHEMA_VERSION, False, True)
    if inbox_tables and inbox_tables != _INBOX_TABLES:
        return InboxSchemaStatus(0, INBOX_SCHEMA_VERSION, False, False, "partial_schema")
    if not has_migrations:
        return InboxSchemaStatus(0, INBOX_SCHEMA_VERSION, False, False, "missing_version")
    if _columns(connection, "schema_migrations") != (
        "component",
        "version",
        "applied_at",
        "backup_snapshot_id",
    ):
        return InboxSchemaStatus(0, INBOX_SCHEMA_VERSION, False, False, "version_schema_drift")
    row = connection.execute(
        "SELECT version FROM schema_migrations WHERE component = ?",
        (INBOX_SCHEMA_COMPONENT,),
    ).fetchone()
    if row is None:
        if inbox_tables:
            return InboxSchemaStatus(0, INBOX_SCHEMA_VERSION, False, False, "missing_version")
        return InboxSchemaStatus(0, INBOX_SCHEMA_VERSION, False, True)
    if type(row[0]) is not int or row[0] != INBOX_SCHEMA_VERSION:
        return InboxSchemaStatus(0, INBOX_SCHEMA_VERSION, False, False, "unsupported_version")
    expected = {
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
    if any(_columns(connection, table) != columns for table, columns in expected.items()):
        return InboxSchemaStatus(1, INBOX_SCHEMA_VERSION, False, False, "column_drift")
    if connection.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
        return InboxSchemaStatus(1, INBOX_SCHEMA_VERSION, False, False, "integrity_failed")
    return InboxSchemaStatus(1, INBOX_SCHEMA_VERSION, True, False)


def inspect_inbox_schema(database: Path) -> InboxSchemaStatus:
    """Inspect without creating or modifying the database."""

    path = database.resolve(strict=False)
    if not path.is_file():
        return InboxSchemaStatus(0, INBOX_SCHEMA_VERSION, False, False, "database_missing")
    try:
        connection = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    except sqlite3.Error as error:
        raise InboxMigrationError("Không thể mở SQLite để kiểm tra schema Inbox.") from error
    try:
        return _inspect_connection(connection)
    finally:
        connection.close()


def migrate_inbox_v1(
    database: Path,
    *,
    approved: bool,
    verified_backup_snapshot_id: str,
) -> InboxMigrationResult:
    """Apply Inbox v1 transactionally after approval and verified backup."""

    if approved is not True:
        raise InboxMigrationError("inbox_migration_approval_required")
    if (
        not isinstance(verified_backup_snapshot_id, str)
        or _SNAPSHOT_ID_RE.fullmatch(verified_backup_snapshot_id) is None
    ):
        raise InboxMigrationError("verified_backup_required")
    path = database.resolve(strict=False)
    if not path.is_file():
        raise InboxMigrationError("database_missing")
    connection = sqlite3.connect(path)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("BEGIN IMMEDIATE")
        before = _inspect_connection(connection)
        if before.ready:
            connection.rollback()
            return InboxMigrationResult(
                before.version,
                before.target_version,
                verified_backup_snapshot_id,
                False,
            )
        if not before.migration_required or before.version != 0:
            raise InboxMigrationError(before.error_code or "inbox_schema_not_migratable")
        statements = (
            """CREATE TABLE IF NOT EXISTS schema_migrations (
                component TEXT PRIMARY KEY,
                version INTEGER NOT NULL,
                applied_at TEXT NOT NULL,
                backup_snapshot_id TEXT NOT NULL
            )""",
            """CREATE TABLE inbox_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                input_type TEXT NOT NULL CHECK(input_type IN ('text', 'voice_transcript')),
                content TEXT NOT NULL,
                state TEXT NOT NULL CHECK(state IN ('new', 'reviewed', 'converted', 'archived')),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                reviewed_at TEXT,
                converted_at TEXT,
                archived_at TEXT
            )""",
            """CREATE TABLE inbox_conversions (
                inbox_item_id INTEGER PRIMARY KEY,
                conversion_type TEXT NOT NULL CHECK(conversion_type IN ('todo', 'note', 'project_link')),
                target_id INTEGER NOT NULL CHECK(target_id > 0),
                converted_at TEXT NOT NULL,
                FOREIGN KEY(inbox_item_id) REFERENCES inbox_items(id) ON DELETE RESTRICT
            )""",
            "CREATE INDEX idx_inbox_items_state ON inbox_items(state, updated_at DESC, id DESC)",
        )
        for statement in statements:
            connection.execute(statement)
        connection.execute(
            """INSERT INTO schema_migrations
               (component, version, applied_at, backup_snapshot_id) VALUES (?, ?, ?, ?)""",
            (
                INBOX_SCHEMA_COMPONENT,
                INBOX_SCHEMA_VERSION,
                _utcnow(),
                verified_backup_snapshot_id,
            ),
        )
        after = _inspect_connection(connection)
        if not after.ready:
            raise InboxMigrationError(after.error_code or "inbox_schema_verification_failed")
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
    return InboxMigrationResult(0, INBOX_SCHEMA_VERSION, verified_backup_snapshot_id, True)


__all__ = [
    "INBOX_SCHEMA_COMPONENT",
    "INBOX_SCHEMA_VERSION",
    "InboxMigrationError",
    "InboxMigrationResult",
    "InboxSchemaStatus",
    "inspect_inbox_schema",
    "migrate_inbox_v1",
]
