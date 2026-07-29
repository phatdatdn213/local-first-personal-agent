"""Scheduler reliability tests using only isolated temporary databases."""

from __future__ import annotations

import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import pytest

from src.config.settings import Settings
from src.core.types import DataClassification, SessionMode
from src.memory.store import DataStore
from src.services.scheduler import SchedulerService

APPROVAL_ID = "a" * 32


def _store(tmp_path: Path) -> DataStore:
    store = DataStore(tmp_path)
    store.initialize()
    return store


def _settings(tmp_path: Path, *, restore: bool = False) -> Settings:
    return Settings(
        _env_file=None,
        data_dir=tmp_path,
        scheduler_enabled=True,
        scheduler_restore_pending=restore,
    )


def _authorize(scheduler: SchedulerService, store: DataStore, task_id: int) -> None:
    task = store.get_scheduled_task(task_id)
    assert task is not None
    scheduler._receipts.record(
        task,
        approval_id=APPROVAL_ID,
        origin="interactive",
        session_mode=SessionMode.PUBLIC_RESEARCH,
        data_classification=DataClassification.PUBLIC,
    )


def test_atomic_claim_has_one_winner_across_connections(tmp_path: Path):
    store = _store(tmp_path)
    task_id = store.insert_scheduled_task(
        title="atomic",
        prompt="payload",
        run_at="2099-01-01T00:00:00+00:00",
    )
    barrier = threading.Barrier(2)

    def claim() -> dict | None:
        barrier.wait()
        return DataStore(tmp_path).claim_scheduled_task(
            task_id,
            claimed_at="2026-07-23T00:00:00+00:00",
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: claim(), range(2)))

    assert sum(result is not None for result in results) == 1
    assert store.get_scheduled_task(task_id)["status"] == "running"


def test_recurring_claim_is_idempotent_within_one_cron_minute(tmp_path: Path):
    store = _store(tmp_path)
    task_id = store.insert_scheduled_task(
        title="cron",
        prompt="payload",
        cron="* * * * *",
    )
    first = store.claim_scheduled_task(
        task_id,
        claimed_at="2026-07-23T08:15:05+00:00",
    )
    assert first is not None
    assert store.finalize_scheduled_task(task_id, succeeded=True, recurring=True)

    duplicate = store.claim_scheduled_task(
        task_id,
        claimed_at="2026-07-23T08:15:59+00:00",
    )
    assert duplicate is None

    next_occurrence = store.claim_scheduled_task(
        task_id,
        claimed_at="2026-07-23T08:16:00+00:00",
    )
    assert next_occurrence is not None


@pytest.mark.asyncio
async def test_concurrent_one_shot_execution_notifies_once(tmp_path: Path):
    store = _store(tmp_path)
    scheduler = SchedulerService(store, _settings(tmp_path))
    task_id = store.insert_scheduled_task(
        title="one shot",
        prompt="payload",
        run_at="2099-01-01T00:00:00+00:00",
    )
    _authorize(scheduler, store, task_id)
    notifications = 0

    async def notify(title: str, message: str) -> None:
        nonlocal notifications
        notifications += 1
        await asyncio.sleep(0.01)

    scheduler.set_notifier(notify)
    await asyncio.gather(
        scheduler._execute_task(task_id),
        scheduler._execute_task(task_id),
    )

    assert notifications == 1
    assert store.get_scheduled_task(task_id)["status"] == "completed"


@pytest.mark.asyncio
async def test_cancel_during_execution_is_not_overwritten_by_completion(
    tmp_path: Path,
):
    store = _store(tmp_path)
    scheduler = SchedulerService(store, _settings(tmp_path))
    task_id = store.insert_scheduled_task(
        title="cancel race",
        prompt="payload",
        run_at="2099-01-01T00:00:00+00:00",
    )
    _authorize(scheduler, store, task_id)
    entered = asyncio.Event()
    release = asyncio.Event()

    async def notify(title: str, message: str) -> None:
        entered.set()
        await release.wait()

    scheduler.set_notifier(notify)
    execution = asyncio.create_task(scheduler._execute_task(task_id))
    await entered.wait()

    assert scheduler.cancel(task_id)
    release.set()
    await execution

    assert store.get_scheduled_task(task_id)["status"] == "cancelled"


@pytest.mark.asyncio
async def test_failure_retries_cron_next_occurrence_but_not_one_shot(
    tmp_path: Path,
):
    store = _store(tmp_path)
    scheduler = SchedulerService(store, _settings(tmp_path))
    cron_id = store.insert_scheduled_task(
        title="cron failure",
        prompt="payload",
        cron="* * * * *",
    )
    one_shot_id = store.insert_scheduled_task(
        title="one-shot failure",
        prompt="payload",
        run_at="2099-01-01T00:00:00+00:00",
    )
    _authorize(scheduler, store, cron_id)
    _authorize(scheduler, store, one_shot_id)

    async def fail(title: str, message: str) -> None:
        raise RuntimeError("expected failure")

    scheduler.set_notifier(fail)
    await scheduler._execute_task(cron_id)
    await scheduler._execute_task(one_shot_id)

    assert store.get_scheduled_task(cron_id)["status"] == "pending"
    assert store.get_scheduled_task(one_shot_id)["status"] == "failed"


def test_stale_claim_recovery_does_not_replay_one_shot(tmp_path: Path):
    store = _store(tmp_path)
    cron_id = store.insert_scheduled_task(
        title="stale cron",
        prompt="payload",
        cron="0 9 * * *",
    )
    one_shot_id = store.insert_scheduled_task(
        title="stale one shot",
        prompt="payload",
        run_at="2020-01-01T00:00:00+00:00",
    )
    claimed_at = "2020-01-01T00:00:00+00:00"
    assert store.claim_scheduled_task(cron_id, claimed_at=claimed_at)
    assert store.claim_scheduled_task(one_shot_id, claimed_at=claimed_at)

    recovered = store.recover_interrupted_scheduled_tasks("2020-01-01T00:15:01+00:00")

    assert {item["id"] for item in recovered} == {cron_id, one_shot_id}
    assert store.get_scheduled_task(cron_id)["status"] == "pending"
    assert store.get_scheduled_task(one_shot_id)["status"] == "failed"


@pytest.mark.asyncio
async def test_restart_restores_only_safe_stale_work(tmp_path: Path):
    store = _store(tmp_path)
    receipt_writer = SchedulerService(store, _settings(tmp_path, restore=True))
    cron_id = store.insert_scheduled_task(
        title="restart cron",
        prompt="payload",
        cron="0 9 * * *",
    )
    one_shot_id = store.insert_scheduled_task(
        title="restart one shot",
        prompt="payload",
        run_at="2020-01-01T00:00:00+00:00",
    )
    _authorize(receipt_writer, store, cron_id)
    _authorize(receipt_writer, store, one_shot_id)
    stale_claim = "2020-01-01T00:00:00+00:00"
    assert store.claim_scheduled_task(cron_id, claimed_at=stale_claim)
    assert store.claim_scheduled_task(one_shot_id, claimed_at=stale_claim)

    scheduler = SchedulerService(store, _settings(tmp_path, restore=True))
    await scheduler.start()
    try:
        assert store.get_scheduled_task(cron_id)["status"] == "pending"
        assert store.get_scheduled_task(one_shot_id)["status"] == "failed"
        assert scheduler._scheduler.get_job(f"task-{cron_id}") is not None
        assert scheduler._scheduler.get_job(f"task-{one_shot_id}") is None
    finally:
        await scheduler.stop()


def test_fresh_running_claim_is_not_recovered(tmp_path: Path):
    store = _store(tmp_path)
    task_id = store.insert_scheduled_task(
        title="active",
        prompt="payload",
        cron="* * * * *",
    )
    claimed_at = datetime.now(timezone.utc).isoformat()
    assert store.claim_scheduled_task(task_id, claimed_at=claimed_at)

    recovered = store.recover_interrupted_scheduled_tasks(claimed_at)

    assert recovered == []
    assert store.get_scheduled_task(task_id)["status"] == "running"
