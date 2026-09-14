"""Separate, payload-free Personal OS journal; never auto-migrated."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path


class PersonalOSReceiptRepository:
    def __init__(self, path: Path) -> None:
        self.path = path

    def initialize(self) -> None:
        """Explicit offline/approved provisioning, outside runtime bootstrap."""
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS personal_os_receipts ("
                "request_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, state TEXT NOT NULL)"
            )

    def reserve(self, request_id: str, fingerprint: str) -> None:
        with closing(sqlite3.connect(f"file:{self.path}?mode=rw", uri=True)) as db, db:
            db.execute(
                "INSERT INTO personal_os_receipts VALUES (?, ?, 'prepared')",
                (request_id, fingerprint),
            )

    def transition(self, request_id: str, old: str, new: str) -> None:
        with closing(sqlite3.connect(f"file:{self.path}?mode=rw", uri=True)) as db, db:
            result = db.execute(
                "UPDATE personal_os_receipts SET state=? WHERE request_id=? AND state=?",
                (new, request_id, old),
            )
            if result.rowcount != 1:
                raise ValueError("personal_os_receipt_consumed")

    def state(self, request_id: str) -> str | None:
        with closing(sqlite3.connect(f"file:{self.path}?mode=rw", uri=True)) as db, db:
            row = db.execute(
                "SELECT state FROM personal_os_receipts WHERE request_id=?", (request_id,)
            ).fetchone()
        return None if row is None else ("needs_review" if row[0] == "claimed" else str(row[0]))
