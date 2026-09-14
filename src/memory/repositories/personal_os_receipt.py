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

    def snapshot(self) -> bytes:
        """Consistent read-only image, including WAL; no live file copy."""
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)) as source:
            with closing(sqlite3.connect(":memory:")) as clone:
                source.backup(clone)
                return clone.serialize()

    @staticmethod
    def rows(image: bytes) -> dict[str, tuple[str, str]]:
        import re

        with closing(sqlite3.connect(":memory:")) as db:
            db.deserialize(image)
            if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                raise ValueError("personal_os_journal_invalid")
            result = {}
            for identity, fingerprint, state in db.execute("SELECT * FROM personal_os_receipts"):
                if (
                    not re.fullmatch(r"[0-9a-f]{32}", identity)
                    or not re.fullmatch(r"[0-9a-f]{64}", fingerprint)
                    or state not in {"prepared", "claimed", "applied", "rejected", "failed"}
                ):
                    raise ValueError("personal_os_journal_invalid")
                result[identity] = (fingerprint, state)
            return result

    @classmethod
    def recovery_image(cls, archived: bytes, current: bytes) -> bytes:
        """Union reserved IDs; never downgrade current terminal/claimed history."""
        merged = cls.rows(archived)
        for identity, row in cls.rows(current).items():
            if identity in merged and merged[identity][0] != row[0]:
                raise ValueError("personal_os_journal_conflict")
            old = merged.get(identity)
            if old and old[1] in {"applied", "rejected", "failed", "claimed"}:
                if row[1] == "prepared":
                    continue
                if old[1] != row[1] and old[1] != "claimed":
                    raise ValueError("personal_os_journal_conflict")
            merged[identity] = row
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute(
                "CREATE TABLE personal_os_receipts (request_id TEXT PRIMARY KEY, "
                "fingerprint TEXT NOT NULL, state TEXT NOT NULL)"
            )
            db.executemany(
                "INSERT INTO personal_os_receipts VALUES (?, ?, ?)",
                [(i, f, "claimed" if s == "prepared" else s) for i, (f, s) in merged.items()],
            )
            db.commit()
            return db.serialize()
