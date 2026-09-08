"""Explicit, versioned migration for backend Activity History.

The bootstrap path deliberately leaves this schema untouched. Runtime migration
requires a verified encrypted backup receipt and a separate operator approval.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

ACTIVITY_SCHEMA_COMPONENT = "activity_history"
ACTIVITY_SCHEMA_VERSION = 1
_SNAPSHOT_ID_RE = re.compile(r"\A[0-9a-f]{32}\Z")
_ACTIVITY_TABLES = frozenset({"focus_sessions", "daily_focus_targets"})
_PROJECT_TABLES = frozenset({"projects", "project_milestones", "todo_project_relations"})
_TODO_COLUMNS_V0 = (
    "id",
    "title",
    "description",
    "due_at",
    "completed",
    "created_at",
)
_TODO_COLUMNS_V1 = (*_TODO_COLUMNS_V0, "completed_at")


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


class ActivityMigrationError(RuntimeError):
    """Raised when Activity History cannot be inspected or migrated safely."""


@dataclass(frozen=True)
class ActivitySchemaStatus:
    version: int
    target_version: int
    ready: bool
    migration_required: bool
    history_started_at: str | None = None
    error_code: str | None = None

    def to_mapping(self) -> dict[str, object]:
        return {
            "version": self.version,
            "target_version": self.target_version,
            "ready": self.ready,
            "migration_required": self.migration_required,
            "history_started_at": self.history_started_at,
            "legacy_browser_history_imported": False,
            "error_code": self.error_code,
        }


@dataclass(frozen=True)
class ActivityMigrationResult:
    source_version: int
    target_version: int
    backup_snapshot_id: str
    history_started_at: str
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


def _aware_timestamp(value: object) -> bool:
    if not isinstance(value, str) or not value:
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None and parsed.utcoffset() is not None


def _status(
    version: int,
    *,
    ready: bool,
    migration_required: bool,
    history_started_at: str | None = None,
    error_code: str | None = None,
) -> ActivitySchemaStatus:
    return ActivitySchemaStatus(
        version,
        ACTIVITY_SCHEMA_VERSION,
        ready,
        migration_required,
        history_started_at,
        error_code,
    )


def _inspect_connection(connection: sqlite3.Connection) -> ActivitySchemaStatus:
    tables = _table_names(connection)
    if "todos" not in tables:
        return _status(0, ready=False, migration_required=False, error_code="todos_missing")
    todo_columns = _columns(connection, "todos")
    activity_tables = tables & _ACTIVITY_TABLES
    has_completed_at = todo_columns == _TODO_COLUMNS_V1
    legacy_todos = todo_columns == _TODO_COLUMNS_V0
    if not has_completed_at and not legacy_todos:
        return _status(0, ready=False, migration_required=False, error_code="todo_schema_drift")

    has_migrations = "schema_migrations" in tables
    receipt: tuple[object, ...] | None = None
    if has_migrations:
        if _columns(connection, "schema_migrations") != (
            "component",
            "version",
            "applied_at",
            "backup_snapshot_id",
        ):
            return _status(
                0,
                ready=False,
                migration_required=False,
                error_code="version_schema_drift",
            )
        receipt = connection.execute(
            "SELECT version, applied_at FROM schema_migrations WHERE component = ?",
            (ACTIVITY_SCHEMA_COMPONENT,),
        ).fetchone()

    if tables & _PROJECT_TABLES != _PROJECT_TABLES or not has_migrations:
        return _status(
            0,
            ready=False,
            migration_required=False,
            error_code="projects_schema_required",
        )
    project_receipt = connection.execute(
        "SELECT version FROM schema_migrations WHERE component = 'projects_goals'"
    ).fetchone()
    if project_receipt not in {(1,), (2,)}:
        return _status(
            0,
            ready=False,
            migration_required=False,
            error_code="projects_schema_required",
        )

    no_artifacts = legacy_todos and not activity_tables and receipt is None
    if no_artifacts:
        return _status(0, ready=False, migration_required=True)
    if activity_tables != _ACTIVITY_TABLES or not has_completed_at:
        return _status(0, ready=False, migration_required=False, error_code="partial_schema")
    if receipt is None:
        return _status(0, ready=False, migration_required=False, error_code="missing_version")
    version, applied_at = receipt
    if type(version) is not int or version != ACTIVITY_SCHEMA_VERSION:
        return _status(0, ready=False, migration_required=False, error_code="unsupported_version")
    if not isinstance(applied_at, str) or not _aware_timestamp(applied_at):
        return _status(version, ready=False, migration_required=False, error_code="invalid_start")
    expected = {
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
    }
    if any(_columns(connection, table) != columns for table, columns in expected.items()):
        return _status(version, ready=False, migration_required=False, error_code="column_drift")
    if connection.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
        return _status(
            version, ready=False, migration_required=False, error_code="integrity_failed"
        )
    return _status(
        version,
        ready=True,
        migration_required=False,
        history_started_at=applied_at,
    )


def inspect_activity_schema(database: Path) -> ActivitySchemaStatus:
    """Inspect Activity History without creating or modifying the database."""

    path = database.resolve(strict=False)
    if not path.is_file():
        return _status(0, ready=False, migration_required=False, error_code="database_missing")
    try:
        connection = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    except sqlite3.Error as error:
        raise ActivityMigrationError("Không thể mở SQLite để kiểm tra Activity History.") from error
    try:
        return _inspect_connection(connection)
    finally:
        connection.close()


def migrate_activity_history_v1(
    database: Path,
    *,
    approved: bool,
    verified_backup_snapshot_id: str,
) -> ActivityMigrationResult:
    """Apply Activity History v1 transactionally after backup and approval."""

    if approved is not True:
        raise ActivityMigrationError("activity_migration_approval_required")
    if (
        not isinstance(verified_backup_snapshot_id, str)
        or _SNAPSHOT_ID_RE.fullmatch(verified_backup_snapshot_id) is None
    ):
        raise ActivityMigrationError("verified_backup_required")
    path = database.resolve(strict=False)
    if not path.is_file():
        raise ActivityMigrationError("database_missing")

    connection = sqlite3.connect(path)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("BEGIN IMMEDIATE")
        before = _inspect_connection(connection)
        if before.ready:
            connection.rollback()
            return ActivityMigrationResult(
                source_version=before.version,
                target_version=before.target_version,
                backup_snapshot_id=verified_backup_snapshot_id,
                history_started_at=before.history_started_at or "",
                applied=False,
            )
        if not before.migration_required or before.version != 0:
            raise ActivityMigrationError(before.error_code or "activity_schema_not_migratable")

        applied_at = _utcnow()
        connection.execute(
            """CREATE TABLE IF NOT EXISTS schema_migrations (
                component TEXT PRIMARY KEY,
                version INTEGER NOT NULL,
                applied_at TEXT NOT NULL,
                backup_snapshot_id TEXT NOT NULL
            )"""
        )
        connection.execute("ALTER TABLE todos ADD COLUMN completed_at TEXT")
        connection.execute(
            """CREATE TABLE focus_sessions (
                id TEXT PRIMARY KEY,
                local_date TEXT NOT NULL,
                timezone TEXT NOT NULL,
                todo_id INTEGER,
                todo_title TEXT,
                project_id INTEGER,
                project_title TEXT,
                started_at TEXT NOT NULL,
                ended_at TEXT NOT NULL,
                duration_seconds INTEGER NOT NULL
                    CHECK(duration_seconds >= 0 AND duration_seconds <= 10800),
                end_status TEXT NOT NULL
                    CHECK(end_status IN ('completed', 'abandoned')),
                reflection TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )"""
        )
        connection.execute(
            """CREATE TABLE daily_focus_targets (
                local_date TEXT NOT NULL,
                timezone TEXT NOT NULL,
                target_sessions INTEGER NOT NULL
                    CHECK(target_sessions >= 1 AND target_sessions <= 24),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY(local_date, timezone)
            )"""
        )
        connection.execute(
            """CREATE INDEX idx_focus_sessions_local_date
               ON focus_sessions(timezone, local_date, ended_at)"""
        )
        connection.execute(
            """INSERT INTO schema_migrations
               (component, version, applied_at, backup_snapshot_id)
               VALUES (?, ?, ?, ?)""",
            (
                ACTIVITY_SCHEMA_COMPONENT,
                ACTIVITY_SCHEMA_VERSION,
                applied_at,
                verified_backup_snapshot_id,
            ),
        )
        after = _inspect_connection(connection)
        if not after.ready:
            raise ActivityMigrationError(after.error_code or "activity_schema_verification_failed")
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

    return ActivityMigrationResult(
        source_version=0,
        target_version=ACTIVITY_SCHEMA_VERSION,
        backup_snapshot_id=verified_backup_snapshot_id,
        history_started_at=applied_at,
        applied=True,
    )


__all__ = [
    "ACTIVITY_SCHEMA_COMPONENT",
    "ACTIVITY_SCHEMA_VERSION",
    "ActivityMigrationError",
    "ActivityMigrationResult",
    "ActivitySchemaStatus",
    "inspect_activity_schema",
    "migrate_activity_history_v1",
]
