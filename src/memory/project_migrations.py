"""Explicit, versioned schema migration for Projects & Goals.

The application bootstrap deliberately does not call this module.  A runtime
database may only be migrated by an operator after a verified encrypted backup
and a separate approval for the exact database.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

PROJECT_SCHEMA_COMPONENT = "projects_goals"
PROJECT_SCHEMA_VERSION = 2
_SNAPSHOT_ID_RE = re.compile(r"\A[0-9a-f]{32}\Z")
_PROJECT_TABLES = frozenset({"projects", "project_milestones", "todo_project_relations"})


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


class ProjectMigrationError(RuntimeError):
    """Raised when the project schema cannot be inspected or migrated safely."""


@dataclass(frozen=True)
class ProjectSchemaStatus:
    version: int
    target_version: int
    ready: bool
    migration_required: bool
    error_code: str | None = None

    def to_mapping(self) -> dict[str, object]:
        return {
            "version": self.version,
            "target_version": self.target_version,
            "ready": self.ready,
            "migration_required": self.migration_required,
            "error_code": self.error_code,
        }


@dataclass(frozen=True)
class ProjectMigrationResult:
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


def _inspect_connection(connection: sqlite3.Connection) -> ProjectSchemaStatus:
    tables = _table_names(connection)
    project_tables = tables & _PROJECT_TABLES
    has_migrations = "schema_migrations" in tables

    if not project_tables and not has_migrations:
        return ProjectSchemaStatus(0, PROJECT_SCHEMA_VERSION, False, True)
    if project_tables and project_tables != _PROJECT_TABLES:
        return ProjectSchemaStatus(0, PROJECT_SCHEMA_VERSION, False, False, "partial_schema")
    if not has_migrations:
        return ProjectSchemaStatus(0, PROJECT_SCHEMA_VERSION, False, False, "missing_version")
    if _columns(connection, "schema_migrations") != (
        "component",
        "version",
        "applied_at",
        "backup_snapshot_id",
    ):
        return ProjectSchemaStatus(0, PROJECT_SCHEMA_VERSION, False, False, "version_schema_drift")

    row = connection.execute(
        "SELECT version FROM schema_migrations WHERE component = ?",
        (PROJECT_SCHEMA_COMPONENT,),
    ).fetchone()
    if row is None:
        if project_tables:
            return ProjectSchemaStatus(0, PROJECT_SCHEMA_VERSION, False, False, "missing_version")
        return ProjectSchemaStatus(0, PROJECT_SCHEMA_VERSION, False, True)
    version = row[0]
    if type(version) is not int or version not in {1, PROJECT_SCHEMA_VERSION}:
        return ProjectSchemaStatus(0, PROJECT_SCHEMA_VERSION, False, False, "unsupported_version")
    if project_tables != _PROJECT_TABLES:
        return ProjectSchemaStatus(version, PROJECT_SCHEMA_VERSION, False, False, "missing_tables")

    project_columns = (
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
        *(("data_class",) if version == 2 else ()),
    )
    expected = {
        "projects": project_columns,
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
    }
    if any(_columns(connection, table) != columns for table, columns in expected.items()):
        return ProjectSchemaStatus(version, PROJECT_SCHEMA_VERSION, False, False, "column_drift")
    quick_check = connection.execute("PRAGMA quick_check").fetchall()
    if quick_check != [("ok",)]:
        return ProjectSchemaStatus(
            version, PROJECT_SCHEMA_VERSION, False, False, "integrity_failed"
        )
    if connection.execute("PRAGMA foreign_key_check").fetchall():
        return ProjectSchemaStatus(
            version, PROJECT_SCHEMA_VERSION, False, False, "foreign_key_failed"
        )
    if version == 1:
        return ProjectSchemaStatus(version, PROJECT_SCHEMA_VERSION, False, True)
    return ProjectSchemaStatus(version, PROJECT_SCHEMA_VERSION, True, False)


def inspect_project_schema(database: Path) -> ProjectSchemaStatus:
    """Inspect without creating or modifying the database."""

    path = database.resolve(strict=False)
    if not path.is_file():
        return ProjectSchemaStatus(0, PROJECT_SCHEMA_VERSION, False, False, "database_missing")
    try:
        connection = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    except sqlite3.Error as error:
        raise ProjectMigrationError("Không thể mở SQLite để kiểm tra schema Project.") from error
    try:
        return _inspect_connection(connection)
    finally:
        connection.close()


def migrate_projects_v2(
    database: Path,
    *,
    approved: bool,
    verified_backup_snapshot_id: str,
) -> ProjectMigrationResult:
    """Apply Project v2 transactionally after approval and a backup receipt."""

    if approved is not True:
        raise ProjectMigrationError("project_migration_approval_required")
    if (
        not isinstance(verified_backup_snapshot_id, str)
        or _SNAPSHOT_ID_RE.fullmatch(verified_backup_snapshot_id) is None
    ):
        raise ProjectMigrationError("verified_backup_required")
    path = database.resolve(strict=False)
    if not path.is_file():
        raise ProjectMigrationError("database_missing")

    connection = sqlite3.connect(path)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("BEGIN IMMEDIATE")
        before = _inspect_connection(connection)
        if before.ready:
            connection.rollback()
            return ProjectMigrationResult(
                source_version=before.version,
                target_version=before.target_version,
                backup_snapshot_id=verified_backup_snapshot_id,
                applied=False,
            )
        if not before.migration_required or before.version not in {0, 1}:
            raise ProjectMigrationError(before.error_code or "project_schema_not_migratable")

        statements = (
            """CREATE TABLE IF NOT EXISTS schema_migrations (
                component TEXT PRIMARY KEY,
                version INTEGER NOT NULL,
                applied_at TEXT NOT NULL,
                backup_snapshot_id TEXT NOT NULL
            )""",
            """CREATE TABLE projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                goal TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL CHECK(status IN ('active', 'paused', 'completed', 'archived')),
                due_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                completed_at TEXT,
                archived_at TEXT,
                data_class TEXT NOT NULL DEFAULT 'local_only'
                    CHECK(data_class IN ('company', 'personal', 'public', 'local_only'))
            )""",
            """CREATE TABLE project_milestones (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                sequence INTEGER NOT NULL CHECK(sequence > 0),
                due_at TEXT,
                status TEXT NOT NULL CHECK(status IN ('pending', 'completed')),
                UNIQUE(project_id, sequence),
                UNIQUE(id, project_id),
                FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE RESTRICT
            )""",
            """CREATE TABLE todo_project_relations (
                todo_id INTEGER NOT NULL,
                project_id INTEGER NOT NULL,
                milestone_id INTEGER,
                linked_at TEXT NOT NULL,
                PRIMARY KEY(todo_id, project_id),
                FOREIGN KEY(todo_id) REFERENCES todos(id) ON DELETE RESTRICT,
                FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE RESTRICT,
                FOREIGN KEY(milestone_id, project_id)
                    REFERENCES project_milestones(id, project_id) ON DELETE RESTRICT
            )""",
            "CREATE INDEX idx_projects_status ON projects(status, updated_at DESC)",
            """CREATE INDEX idx_project_milestones_project
                ON project_milestones(project_id, sequence)""",
            """CREATE INDEX idx_todo_project_relations_project
                ON todo_project_relations(project_id, milestone_id)""",
        )
        if before.version == 0:
            for statement in statements:
                connection.execute(statement)
            connection.execute(
                """INSERT INTO schema_migrations
                   (component, version, applied_at, backup_snapshot_id)
                   VALUES (?, ?, ?, ?)""",
                (
                    PROJECT_SCHEMA_COMPONENT,
                    PROJECT_SCHEMA_VERSION,
                    _utcnow(),
                    verified_backup_snapshot_id,
                ),
            )
        else:
            connection.execute(
                """ALTER TABLE projects ADD COLUMN data_class TEXT NOT NULL
                   DEFAULT 'local_only'
                   CHECK(data_class IN ('company', 'personal', 'public', 'local_only'))"""
            )
            connection.execute(
                """UPDATE schema_migrations
                   SET version = ?, applied_at = ?, backup_snapshot_id = ?
                   WHERE component = ? AND version = 1""",
                (
                    PROJECT_SCHEMA_VERSION,
                    _utcnow(),
                    verified_backup_snapshot_id,
                    PROJECT_SCHEMA_COMPONENT,
                ),
            )
        after = _inspect_connection(connection)
        if not after.ready:
            raise ProjectMigrationError(after.error_code or "project_schema_verification_failed")
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

    return ProjectMigrationResult(
        source_version=before.version,
        target_version=PROJECT_SCHEMA_VERSION,
        backup_snapshot_id=verified_backup_snapshot_id,
        applied=True,
    )


def migrate_projects_v1(
    database: Path,
    *,
    approved: bool,
    verified_backup_snapshot_id: str,
) -> ProjectMigrationResult:
    """Compatibility entrypoint; new callers should use migrate_projects_v2."""

    return migrate_projects_v2(
        database,
        approved=approved,
        verified_backup_snapshot_id=verified_backup_snapshot_id,
    )


__all__ = [
    "PROJECT_SCHEMA_COMPONENT",
    "PROJECT_SCHEMA_VERSION",
    "ProjectMigrationError",
    "ProjectMigrationResult",
    "ProjectSchemaStatus",
    "inspect_project_schema",
    "migrate_projects_v1",
    "migrate_projects_v2",
]
