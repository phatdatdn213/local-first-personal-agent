"""Read-only n8n execution metadata for the Personal OS intake guard."""

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any


def retention_status(database: Path) -> dict[str, Any]:
    """Metadata only. Cap intake; never delete/rewrite n8n engine records."""
    if not database.is_file() or database.is_symlink():
        return {"state": "unavailable", "intake_allowed": False}
    try:
        with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
            count, oldest = db.execute(
                "SELECT count(*), min(COALESCE(startedAt,createdAt)) FROM execution_entity "
                "WHERE status IN ('new','running','waiting')"
            ).fetchone()
            stale = db.execute(
                "SELECT count(*) FROM execution_entity WHERE status IN ('new','running','waiting') "
                "AND datetime(COALESCE(startedAt,createdAt)) < datetime('now','-24 hours')"
            ).fetchone()[0]
        size = database.stat().st_size + sum(
            p.stat().st_size
            for p in (Path(str(database) + "-wal"), Path(str(database) + "-shm"))
            if p.exists()
        )
        allowed = count < 100 and not stale and size < 32 * 1024 * 1024
        return {
            "state": "within_intake_limit" if allowed else "review_required",
            "intake_allowed": allowed,
            "unfinished_count": count,
            "unfinished_older_than_24h": stale,
            "database_bytes": size,
            "zero_retention": False,
        }
    except (sqlite3.Error, OSError):
        return {"state": "unavailable", "intake_allowed": False}
