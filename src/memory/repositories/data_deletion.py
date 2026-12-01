"""One transactional deletion of selected dashboard-owned SQLite records."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import stat
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from src.memory.repositories.base import ConnectionFactory, Repository, utcnow


class DeletionGroup(StrEnum):
    TODOS = "todos"
    PROJECTS = "projects"
    INBOX = "inbox"


_TABLES = {
    DeletionGroup.TODOS: ("todos", "title"),
    DeletionGroup.PROJECTS: ("projects", "title"),
    DeletionGroup.INBOX: ("inbox_items", "content"),
}


class DeletionConflict(ValueError):
    pass


@dataclass(frozen=True)
class DeletionPreview:
    count: int
    label: str | None
    milestones: int
    relations: int
    conversions: int
    fingerprint: str


@dataclass(frozen=True)
class _Selection:
    table: str
    where: str
    args: tuple[int, ...]

    def rows(self, connection: sqlite3.Connection) -> sqlite3.Cursor:
        return connection.execute(
            f"SELECT * FROM {self.table} WHERE {self.where} ORDER BY rowid", self.args
        )

    def delete(self, connection: sqlite3.Connection) -> None:
        connection.execute(f"DELETE FROM {self.table} WHERE {self.where}", self.args)


def _has_table(connection: sqlite3.Connection, table: str) -> bool:
    return (
        connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
        ).fetchone()
        is not None
    )


def _selections(
    connection: sqlite3.Connection, group: DeletionGroup, item_id: int | None
) -> tuple[_Selection, ...]:
    table, _ = _TABLES[group]
    if not _has_table(connection, table):
        raise DeletionConflict("deletion_group_unavailable")
    args = () if item_id is None else (item_id,)
    target = _Selection(table, "1" if item_id is None else "id = ?", args)
    dependent: list[_Selection] = []
    if group is DeletionGroup.TODOS:
        dependent.append(
            _Selection("todo_metadata", "1" if item_id is None else "todo_id = ?", args)
        )
    if group in {DeletionGroup.TODOS, DeletionGroup.PROJECTS} and _has_table(
        connection, "todo_project_relations"
    ):
        column = "todo_id" if group is DeletionGroup.TODOS else "project_id"
        dependent.append(
            _Selection("todo_project_relations", "1" if item_id is None else f"{column} = ?", args)
        )
    if group is DeletionGroup.PROJECTS:
        dependent.append(
            _Selection("project_milestones", "1" if item_id is None else "project_id = ?", args)
        )
    if group is DeletionGroup.INBOX:
        dependent.append(
            _Selection("inbox_conversions", "1" if item_id is None else "inbox_item_id = ?", args)
        )
    return (*dependent, target)


def _preview(
    connection: sqlite3.Connection,
    selections: tuple[_Selection, ...],
    label_column: str,
    item_id: int | None,
) -> DeletionPreview:
    counts: dict[str, int] = {}
    digest = hashlib.sha256()
    label = None
    for selection in selections:
        digest.update(selection.table.encode() + b"\0")
        count = 0
        for row in selection.rows(connection):
            digest.update(json.dumps(tuple(row), ensure_ascii=True).encode() + b"\n")
            count += 1
            if item_id is not None and selection is selections[-1]:
                label = str(row[label_column])[:160]
        counts[selection.table] = count
    return DeletionPreview(
        count=counts[selections[-1].table],
        label=label,
        milestones=counts.get("project_milestones", 0),
        relations=counts.get("todo_project_relations", 0),
        conversions=counts.get("inbox_conversions", 0),
        fingerprint=digest.hexdigest(),
    )


class DataDeletionRepository(Repository):
    def __init__(self, connect: ConnectionFactory, receipt_path: Path) -> None:
        super().__init__(connect)
        self._receipt_path = receipt_path

    def _attach_receipts(self, connection: sqlite3.Connection, *, create: bool = False) -> bool:
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        if create:
            flags = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
        try:
            fd = os.open(self._receipt_path, flags, 0o600)
        except FileNotFoundError:
            if create:
                raise
            return False
        try:
            info = os.fstat(fd)
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_nlink != 1
                or info.st_uid != os.getuid()
                or stat.S_IMODE(info.st_mode) != 0o600
            ):
                raise DeletionConflict("deletion_receipts_unsafe")
        finally:
            os.close(fd)
        connection.execute("ATTACH DATABASE ? AS deletion_log", (str(self._receipt_path),))
        return True

    def begin_receipt(
        self, action_id: str, group: DeletionGroup, item_id: int | None, count: int
    ) -> None:
        with self._connect() as connection:
            self._attach_receipts(connection, create=True)
            connection.execute("PRAGMA deletion_log.synchronous = FULL")
            connection.execute("""CREATE TABLE IF NOT EXISTS deletion_log.receipts (
                action_id TEXT PRIMARY KEY,
                group_name TEXT NOT NULL,
                item_id INTEGER,
                item_count INTEGER NOT NULL,
                state TEXT NOT NULL CHECK(state IN ('unconfirmed', 'completed', 'not_applied')),
                backup_id TEXT,
                updated_at TEXT NOT NULL
            )""")
            connection.execute(
                """INSERT INTO deletion_log.receipts VALUES (?, ?, ?, ?, 'unconfirmed', NULL, ?)""",
                (action_id, group.value, item_id, count, utcnow()),
            )

    def mark_not_applied(self, action_id: str) -> None:
        with self._connect() as connection:
            if not self._attach_receipts(connection):
                raise DeletionConflict("deletion_receipts_missing")
            connection.execute(
                """UPDATE deletion_log.receipts SET state = 'not_applied', updated_at = ?
                   WHERE action_id = ? AND state = 'unconfirmed'""",
                (utcnow(), action_id),
            )

    def recent_receipts(self) -> list[dict[str, Any]]:
        with self._connect() as connection:
            if not self._attach_receipts(connection):
                return []
            rows = connection.execute(
                """SELECT action_id, group_name, item_id, item_count, state, backup_id, updated_at
                   FROM deletion_log.receipts ORDER BY updated_at DESC, action_id LIMIT 20"""
            )
            return [dict(row) for row in rows]

    def page(self, group: DeletionGroup, offset: int) -> list[tuple[int, str]]:
        table, label = _TABLES[group]
        with self._connect() as connection:
            if not _has_table(connection, table):
                raise DeletionConflict("deletion_group_unavailable")
            rows = connection.execute(
                f"SELECT id, substr({label}, 1, 160) FROM {table} ORDER BY id LIMIT 51 OFFSET ?",
                (offset,),
            )
            return [(int(row[0]), str(row[1])) for row in rows]

    def preview(self, group: DeletionGroup, item_id: int | None) -> DeletionPreview:
        with self._connect() as connection:
            connection.execute("BEGIN")
            return _preview(
                connection, _selections(connection, group, item_id), _TABLES[group][1], item_id
            )

    def apply(
        self,
        group: DeletionGroup,
        item_id: int | None,
        fingerprint: str,
        *,
        action_id: str,
        backup_id: str,
    ) -> bool:
        with self._connect() as connection:
            if not self._attach_receipts(connection):
                raise DeletionConflict("deletion_receipts_missing")
            # SQLite's atomic commit across attached files requires a persistent
            # main DB and rollback journaling with syncing enabled on both files.
            for database in ("main", "deletion_log"):
                mode = connection.execute(f"PRAGMA {database}.journal_mode").fetchone()[0]
                if mode != "delete":
                    raise DeletionConflict("deletion_requires_rollback_journal")
                connection.execute(f"PRAGMA {database}.synchronous = FULL")
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("BEGIN IMMEDIATE")
            selections = _selections(connection, group, item_id)
            preview = _preview(connection, selections, _TABLES[group][1], item_id)
            if not preview.count or preview.fingerprint != fingerprint:
                return False
            for selection in selections:
                selection.delete(connection)
            changed = connection.execute(
                """UPDATE deletion_log.receipts
                   SET state = 'completed', backup_id = ?, updated_at = ?
                   WHERE action_id = ? AND state = 'unconfirmed'
                     AND group_name = ? AND item_id IS ? AND item_count = ?""",
                (backup_id, utcnow(), action_id, group.value, item_id, preview.count),
            )
            if changed.rowcount != 1:
                raise DeletionConflict("deletion_receipt_conflict")
            return True
