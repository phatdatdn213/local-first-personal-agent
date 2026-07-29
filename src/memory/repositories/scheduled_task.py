"""Scheduled task persistence and claim lifecycle."""

from __future__ import annotations

from typing import Any

from src.memory.repositories.base import (
    Repository,
    inserted_id,
    utc_minute_start,
    utcnow,
)


class ScheduledTaskRepository(Repository):
    def insert(
        self,
        title: str,
        prompt: str,
        run_at: str | None = None,
        cron: str | None = None,
        channel: str = "notification",
    ) -> int:
        with self._connect() as conn:
            cursor = conn.execute(
                """INSERT INTO scheduled_tasks
                   (title, prompt, run_at, cron, channel, status, created_at)
                   VALUES (?, ?, ?, ?, ?, 'pending', ?)""",
                (title, prompt, run_at, cron, channel, utcnow()),
            )
            return inserted_id(cursor)

    def list_all(self, status: str | None = "pending") -> list[dict[str, Any]]:
        with self._connect() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM scheduled_tasks WHERE status = ? ORDER BY id DESC",
                    (status,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM scheduled_tasks ORDER BY id DESC").fetchall()
            return [dict(row) for row in rows]

    def get(self, task_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM scheduled_tasks WHERE id = ?", (task_id,)).fetchone()
            return dict(row) if row else None

    def claim(
        self,
        task_id: int,
        claimed_at: str | None = None,
    ) -> dict[str, Any] | None:
        """Atomically claim one pending task for execution.

        Recurring tasks are additionally limited to one claim per UTC minute.
        The scheduler accepts five-field cron expressions, whose smallest
        supported interval is one minute. ``last_run_at`` doubles as the claim
        timestamp so a concurrent scheduler or same-minute retry cannot execute
        the same occurrence again.
        """
        claim_time = claimed_at or utcnow()
        recurring_not_before = utc_minute_start(claim_time)
        with self._connect() as conn:
            cursor = conn.execute(
                """UPDATE scheduled_tasks
                   SET status = 'running', last_run_at = ?
                   WHERE id = ?
                     AND status = 'pending'
                     AND (
                         cron IS NULL
                         OR cron = ''
                         OR last_run_at IS NULL
                         OR last_run_at < ?
                     )""",
                (claim_time, task_id, recurring_not_before),
            )
            if cursor.rowcount != 1:
                return None
            row = conn.execute(
                "SELECT * FROM scheduled_tasks WHERE id = ?",
                (task_id,),
            ).fetchone()
            return dict(row) if row else None

    def finalize(
        self,
        task_id: int,
        *,
        succeeded: bool,
        recurring: bool,
    ) -> bool:
        """Finish a claimed task without overwriting cancellation or recovery."""
        if recurring:
            target_status = "pending"
        else:
            target_status = "completed" if succeeded else "failed"
        with self._connect() as conn:
            cursor = conn.execute(
                """UPDATE scheduled_tasks
                   SET status = ?
                   WHERE id = ? AND status = 'running'""",
                (target_status, task_id),
            )
            return cursor.rowcount == 1

    def recover_interrupted(self, stale_before: str) -> list[dict[str, Any]]:
        """Recover expired execution claims conservatively.

        A one-shot action may already have produced its external side effect
        before the process stopped, so it is marked failed for manual review
        instead of being replayed. Recurring tasks return to pending and become
        eligible only for a later cron occurrence.
        """
        recovered: list[dict[str, Any]] = []
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            rows = conn.execute(
                """SELECT * FROM scheduled_tasks
                   WHERE status = 'running'
                     AND (last_run_at IS NULL OR last_run_at < ?)
                   ORDER BY id ASC""",
                (stale_before,),
            ).fetchall()
            for row in rows:
                target_status = "pending" if row["cron"] else "failed"
                cursor = conn.execute(
                    """UPDATE scheduled_tasks
                       SET status = ?
                       WHERE id = ?
                         AND status = 'running'
                         AND (last_run_at IS NULL OR last_run_at < ?)""",
                    (target_status, row["id"], stale_before),
                )
                if cursor.rowcount == 1:
                    item = dict(row)
                    item["status"] = target_status
                    recovered.append(item)
        return recovered

    def update_status(self, task_id: int, status: str, last_run_at: str | None = None) -> bool:
        with self._connect() as conn:
            if last_run_at:
                cursor = conn.execute(
                    "UPDATE scheduled_tasks SET status = ?, last_run_at = ? WHERE id = ?",
                    (status, last_run_at, task_id),
                )
            else:
                cursor = conn.execute(
                    "UPDATE scheduled_tasks SET status = ? WHERE id = ?",
                    (status, task_id),
                )
            return cursor.rowcount > 0

    def block(self, task_id: int, expected_status: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(
                """UPDATE scheduled_tasks
                   SET status = 'blocked'
                   WHERE id = ? AND status = ?""",
                (task_id, expected_status),
            )
            return cursor.rowcount == 1

    def cancel(self, task_id: int) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(
                """UPDATE scheduled_tasks
                   SET status = 'cancelled'
                   WHERE id = ? AND status IN ('pending', 'running', 'blocked')""",
                (task_id,),
            )
            return cursor.rowcount == 1

    def delete_terminal(self, task_id: int) -> bool:
        """Hard-delete history only after a task can no longer execute."""
        with self._connect() as conn:
            cursor = conn.execute(
                """DELETE FROM scheduled_tasks
                   WHERE id = ?
                     AND status IN ('cancelled', 'completed', 'failed')""",
                (task_id,),
            )
            return cursor.rowcount == 1
