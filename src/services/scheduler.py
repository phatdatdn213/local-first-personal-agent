"""Task scheduler — nhắc việc và chạy agent theo lịch."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.interval import IntervalTrigger

from src.config.settings import Settings
from src.core.types import DataClassification, SessionMode
from src.memory.store import DataStore
from src.services.scheduler_receipts import SchedulerReceiptStore

logger = logging.getLogger(__name__)

TaskHandler = Callable[[dict[str, Any]], Awaitable[str | None]]

CLAIM_LEASE = timedelta(minutes=15)
CLAIM_RECOVERY_INTERVAL_SECONDS = 60
CLAIM_RECOVERY_JOB_ID = "system-scheduler-claim-recovery"


def _parse_run_at(run_at: str, tz: ZoneInfo) -> datetime:
    dt = datetime.fromisoformat(run_at.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz)
    return dt


def _parse_daily_cron(daily_at: str) -> str:
    """Chuyển '09:00' thành cron '0 9 * * *'."""
    parts = daily_at.split(":")
    if len(parts) != 2:
        raise ValueError("daily_at phải có định dạng HH:MM")
    hour, minute = (int(item) for item in parts)
    if not 0 <= hour <= 23 or not 0 <= minute <= 59:
        raise ValueError("daily_at nằm ngoài phạm vi hợp lệ")
    return f"{minute} {hour} * * *"


def _cron_trigger(cron: str, tz: ZoneInfo) -> CronTrigger:
    parts = cron.split()
    if len(parts) == 5:
        return CronTrigger(
            minute=parts[0],
            hour=parts[1],
            day=parts[2],
            month=parts[3],
            day_of_week=parts[4],
            timezone=tz,
        )
    return CronTrigger.from_crontab(cron, timezone=tz)


class SchedulerService:
    def __init__(self, store: DataStore, settings: Settings) -> None:
        self._store = store
        self._settings = settings
        self._tz = ZoneInfo(settings.scheduler_timezone)
        self._scheduler = AsyncIOScheduler(timezone=self._tz)
        self._receipts = SchedulerReceiptStore(settings.effective_scheduler_receipts_path)
        self._handler: TaskHandler | None = None
        self._notify: Callable[[str, str], Awaitable[None]] | None = None

    def set_handler(self, handler: TaskHandler) -> None:
        self._handler = handler

    def set_notifier(self, notifier: Callable[[str, str], Awaitable[None]]) -> None:
        self._notify = notifier

    async def start(self) -> None:
        if not self._settings.scheduler_enabled:
            return
        if self._settings.scheduler_restore_pending:
            self._recover_stale_claims(schedule_recovered=False)
            self._load_pending_tasks()
            self._schedule_claim_recovery()
        if not self._scheduler.running:
            self._scheduler.start()
        logger.info("Scheduler started")

    async def stop(self) -> None:
        if self._scheduler.running:
            self._scheduler.shutdown(wait=False)

    def schedule_task(
        self,
        task_id: int,
        title: str,
        prompt: str,
        run_at: str | None = None,
        cron: str | None = None,
        channel: str = "notification",
    ) -> None:
        job_id = f"task-{task_id}"

        async def _run() -> None:
            await self._execute_task(task_id)

        if cron:
            trigger = _cron_trigger(cron, self._tz)
            self._scheduler.add_job(
                _run,
                trigger=trigger,
                id=job_id,
                replace_existing=True,
                coalesce=True,
                max_instances=1,
                misfire_grace_time=None,
            )
        elif run_at:
            dt = _parse_run_at(run_at, self._tz)
            self._scheduler.add_job(
                _run,
                trigger=DateTrigger(run_date=dt),
                id=job_id,
                replace_existing=True,
                coalesce=True,
                max_instances=1,
                misfire_grace_time=None,
            )
        else:
            raise ValueError("Cần run_at hoặc cron")

    def unschedule_task(self, task_id: int) -> None:
        job_id = f"task-{task_id}"
        if self._scheduler.get_job(job_id):
            self._scheduler.remove_job(job_id)

    def _load_pending_tasks(self) -> None:
        for task in self._store.list_scheduled_tasks(status="pending"):
            if not self._receipts.is_authorized(task):
                self._store.block_scheduled_task(task["id"], "pending")
                logger.warning("Task #%s blocked: missing approval receipt", task["id"])
                continue
            try:
                self.schedule_task(
                    task_id=task["id"],
                    title=task["title"],
                    prompt=task["prompt"],
                    run_at=task.get("run_at"),
                    cron=task.get("cron"),
                    channel=task.get("channel", "notification"),
                )
            except Exception:
                self._store.update_scheduled_task_status(task["id"], "failed")
                self._receipts.revoke(task["id"])
                logger.error("Task #%s could not be restored", task["id"])

    def _stale_claim_cutoff(self) -> str:
        return (datetime.now(timezone.utc) - CLAIM_LEASE).isoformat()

    def _recover_stale_claims(self, *, schedule_recovered: bool) -> int:
        recovered = self._store.recover_interrupted_scheduled_tasks(self._stale_claim_cutoff())
        for task in recovered:
            if task["status"] != "pending":
                self._receipts.revoke(task["id"])
        if schedule_recovered:
            for task in recovered:
                if task["status"] != "pending":
                    continue
                if not self._receipts.is_authorized(task):
                    self._store.block_scheduled_task(task["id"], "pending")
                    logger.warning("Task #%s blocked: invalid approval receipt", task["id"])
                    continue
                try:
                    self.schedule_task(
                        task_id=task["id"],
                        title=task["title"],
                        prompt=task["prompt"],
                        run_at=task.get("run_at"),
                        cron=task.get("cron"),
                        channel=task.get("channel", "notification"),
                    )
                except Exception:
                    self._store.update_scheduled_task_status(task["id"], "failed")
                    self._receipts.revoke(task["id"])
                    logger.error("Task #%s could not be restored", task["id"])
        if recovered:
            logger.warning("Recovered %d stale scheduler claim(s)", len(recovered))
        return len(recovered)

    def _schedule_claim_recovery(self) -> None:
        async def _recover() -> None:
            self._recover_stale_claims(schedule_recovered=True)

        self._scheduler.add_job(
            _recover,
            trigger=IntervalTrigger(seconds=CLAIM_RECOVERY_INTERVAL_SECONDS),
            id=CLAIM_RECOVERY_JOB_ID,
            replace_existing=True,
            coalesce=True,
            max_instances=1,
        )

    async def _execute_task(self, task_id: int) -> None:
        task = self._store.claim_scheduled_task(task_id)
        if not task:
            return
        if not self._receipts.is_authorized(task):
            self._store.block_scheduled_task(task_id, "running")
            self.unschedule_task(task_id)
            logger.warning("Task #%s blocked: invalid approval receipt", task_id)
            return

        title = task["title"]
        channel = task.get("channel", "notification")
        recurring = bool(task.get("cron"))
        result_text: str | None = None

        try:
            async with asyncio.timeout(self._settings.scheduler_execution_timeout_seconds):
                if channel == "agent":
                    if self._handler is None:
                        raise RuntimeError("Agent task handler chưa được cấu hình")
                    result_text = await self._handler(task)
                elif channel == "notification":
                    result_text = task["prompt"]
                else:
                    raise RuntimeError("Task channel không hợp lệ")

                message = result_text or task["prompt"]
                if self._notify:
                    await self._notify(title, message)

            logger.info("Task #%s executed", task_id)
            finalized = self._store.finalize_scheduled_task(
                task_id,
                succeeded=True,
                recurring=recurring,
            )
            if not recurring and finalized:
                self.unschedule_task(task_id)
                self._receipts.revoke(task_id)
        except Exception:
            logger.error("Task #%s failed", task_id)
            try:
                self._store.finalize_scheduled_task(
                    task_id,
                    succeeded=False,
                    recurring=recurring,
                )
                if not recurring:
                    self._receipts.revoke(task_id)
            except Exception:
                logger.error("Task #%s status could not be finalized", task_id)

    def add_and_schedule(
        self,
        title: str,
        prompt: str,
        run_at: str | None = None,
        cron: str | None = None,
        daily_at: str | None = None,
        channel: str = "notification",
        *,
        approval_id: str,
        approval_origin: str,
        session_mode: SessionMode,
        data_classification: DataClassification,
    ) -> int:
        cron_expr = cron
        if daily_at and not cron_expr:
            cron_expr = _parse_daily_cron(daily_at)
        if channel not in {"notification", "agent"}:
            raise ValueError("Channel không hợp lệ")
        if cron_expr:
            _cron_trigger(cron_expr, self._tz)
        elif run_at:
            _parse_run_at(run_at, self._tz)
        else:
            raise ValueError("Cần run_at, cron hoặc daily_at")

        task_id = self._store.insert_scheduled_task(
            title=title,
            prompt=prompt,
            run_at=run_at if not cron_expr else None,
            cron=cron_expr,
            channel=channel,
        )
        try:
            task = self._store.get_scheduled_task(task_id)
            if task is None:
                raise RuntimeError("Scheduled task vừa tạo không tồn tại.")
            self._receipts.record(
                task,
                approval_id=approval_id,
                origin=approval_origin,
                session_mode=session_mode,
                data_classification=data_classification,
            )
            self.schedule_task(task_id, title, prompt, run_at, cron_expr, channel)
        except Exception:
            self._store.update_scheduled_task_status(task_id, "failed")
            self._receipts.revoke(task_id)
            raise
        return task_id

    def cancel(self, task_id: int) -> bool:
        cancelled = self._store.cancel_scheduled_task(task_id)
        if cancelled:
            self.unschedule_task(task_id)
            self._receipts.revoke(task_id)
        return cancelled

    def delete_terminal(self, task_id: int) -> bool:
        """Delete terminal history without racing an executable task."""
        deleted = self._store.delete_terminal_scheduled_task(task_id)
        if deleted:
            self.unschedule_task(task_id)
            self._receipts.revoke(task_id)
        return deleted

    def list_tasks(self, status: str | None = "pending") -> list[dict[str, Any]]:
        return self._store.list_scheduled_tasks(status=status)
