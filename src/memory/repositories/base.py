"""Shared repository primitives."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import datetime, timezone

ConnectionFactory = Callable[[], AbstractContextManager[sqlite3.Connection]]


class Repository:
    """Base class for repositories sharing the data-store connection policy."""

    def __init__(self, connect: ConnectionFactory) -> None:
        self._connect = connect


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def utc_minute_start(value: str) -> str:
    """Return the UTC minute containing an ISO-8601 timestamp."""
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).replace(second=0, microsecond=0).isoformat()


def inserted_id(cursor: sqlite3.Cursor) -> int:
    """Return the row ID from a successful SQLite insert."""
    if cursor.lastrowid is None:
        raise RuntimeError("SQLite insert không trả về row ID.")
    return cursor.lastrowid
