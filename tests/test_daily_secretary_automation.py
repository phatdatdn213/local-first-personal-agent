from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from src.core.daily_secretary_automation import (
    AutomationState,
    SecretaryAutomationError,
    parse_automation_trigger,
)
from src.services.daily_secretary_automation import DailySecretaryAutomationService
from src.services.secretary_automation_receipts import (
    AutomationReceiptError,
    SecretaryAutomationReceiptStore,
)


class FakeReads:
    def __init__(self) -> None:
        self.calls = 0

    async def get_daily_briefing(self, **_values: Any) -> dict[str, Any]:
        self.calls += 1
        return {
            "schema_version": "assistant_daily_briefing.v1",
            "categories": {
                "due_or_overdue": [{"id": "a" * 32}],
                "projects_missing_next_action": [],
                "new_work_results": [],
                "research_needs_review": [],
                "pending_proposals": [],
            },
        }


class FakeActivity:
    def __init__(self) -> None:
        self.periods: list[str] = []

    def review(self, *, period: Any, **_values: Any) -> dict[str, Any]:
        self.periods.append(period.value)
        return {"schema_version": "activity_review.v1", "period": period.value}


class FakeProposals:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any], str]] = []

    async def stage(self, tool: str, arguments: dict[str, Any], *, data_class: Any) -> Any:
        self.calls.append((tool, arguments, data_class.value))
        return type(
            "Proposal",
            (),
            {"session_id": "automation-session", "pending_approval": {"id": "pending-1"}},
        )()


class FakeNotifications:
    def __init__(self, *, fail: bool = False) -> None:
        self.calls: list[dict[str, int]] = []
        self.fail = fail

    async def __call__(self, summary: Any) -> None:
        self.calls.append(dict(summary))
        if self.fail:
            raise TimeoutError


class BlockingNotification:
    def __init__(self) -> None:
        self.started = asyncio.Event()
        self.calls = 0

    async def __call__(self, _summary: Any) -> None:
        self.calls += 1
        self.started.set()
        await asyncio.Event().wait()


def trigger(
    workflow: str,
    *,
    occurred_at: str = "2026-09-08T07:00:00+07:00",
) -> dict[str, Any]:
    value: dict[str, Any] = {
        "schema_version": "secretary_automation_trigger.v1",
        "workflow": workflow,
        "trigger_kind": "event" if workflow == "work_result_capture" else "schedule",
        "occurred_at": occurred_at,
        "timezone": "Asia/Ho_Chi_Minh",
        "data_class": "local_only",
    }
    if workflow == "work_result_capture":
        value.update({"event_id": "b" * 32, "execution_id": "c" * 32})
    return value


def service(
    tmp_path: Path,
    *,
    reads: FakeReads | None = None,
    activity: FakeActivity | None = None,
    proposals: FakeProposals | None = None,
    notifications: FakeNotifications | None = None,
) -> DailySecretaryAutomationService:
    return DailySecretaryAutomationService(
        reads=reads or FakeReads(),  # type: ignore[arg-type]
        activity=activity or FakeActivity(),  # type: ignore[arg-type]
        receipts=SecretaryAutomationReceiptStore(tmp_path / "receipts.json"),
        proposals=proposals or FakeProposals(),  # type: ignore[arg-type]
        notification_sink=notifications,  # type: ignore[arg-type]
        clock=lambda: datetime(2026, 9, 8, 1, tzinfo=timezone.utc),
    )


@pytest.mark.asyncio
async def test_all_five_workflows_have_exact_terminal_scope_and_receipt(tmp_path: Path) -> None:
    reads = FakeReads()
    activity = FakeActivity()
    proposals = FakeProposals()
    notifications = FakeNotifications()
    automation = service(
        tmp_path,
        reads=reads,
        activity=activity,
        proposals=proposals,
        notifications=notifications,
    )

    results = [
        await automation.run(trigger(workflow))
        for workflow in (
            "morning_briefing",
            "daily_review",
            "weekly_review",
            "work_result_capture",
            "notification",
        )
    ]

    assert [item["state"] for item in results] == ["completed"] * 5
    assert all(item["retry_allowed"] is False for item in results)
    assert len({item["idempotency_key"] for item in results}) == 5
    assert activity.periods == ["daily", "weekly"]
    assert len(proposals.calls) == 1
    assert proposals.calls[0][0] == "secretary_stage_work_result"
    assert len(notifications.calls) == 1
    assert len(SecretaryAutomationReceiptStore(tmp_path / "receipts.json").list_recent()) == 5


@pytest.mark.asyncio
async def test_duplicate_trigger_does_not_repeat_proposal_or_notification(tmp_path: Path) -> None:
    proposals = FakeProposals()
    notifications = FakeNotifications()
    automation = service(tmp_path, proposals=proposals, notifications=notifications)

    first = await automation.run(trigger("notification"))
    duplicate = await automation.run(
        trigger("notification", occurred_at="2026-09-08T20:00:00+07:00")
    )
    work_first = await automation.run(trigger("work_result_capture"))
    work_duplicate = await automation.run(trigger("work_result_capture"))

    assert first["duplicate"] is False
    assert duplicate["duplicate"] is True
    assert work_first["duplicate"] is False
    assert work_duplicate["duplicate"] is True
    assert len(notifications.calls) == 1
    assert len(proposals.calls) == 1


@pytest.mark.asyncio
async def test_timeout_is_needs_review_and_never_retried(tmp_path: Path) -> None:
    notifications = FakeNotifications(fail=True)
    automation = service(tmp_path, notifications=notifications)

    first = await automation.run(trigger("notification"))
    duplicate = await automation.run(trigger("notification"))

    assert first["state"] == AutomationState.NEEDS_REVIEW.value
    assert first["outcome_code"] == "automation_timeout_unknown"
    assert duplicate["duplicate"] is True
    assert duplicate["retry_allowed"] is False
    assert len(notifications.calls) == 1


@pytest.mark.asyncio
async def test_restart_marks_claimed_execution_needs_review_without_replay(tmp_path: Path) -> None:
    path = tmp_path / "receipts.json"
    raw = trigger("morning_briefing")
    parsed = parse_automation_trigger(raw)
    SecretaryAutomationReceiptStore(path).claim(parsed)
    reads = FakeReads()
    restarted = DailySecretaryAutomationService(
        reads=reads,  # type: ignore[arg-type]
        activity=FakeActivity(),  # type: ignore[arg-type]
        receipts=SecretaryAutomationReceiptStore(path),
        proposals=FakeProposals(),  # type: ignore[arg-type]
    )

    result = await restarted.run(raw)

    assert result["duplicate"] is True
    assert result["state"] == "needs_review"
    assert result["outcome_code"] == "automation_interrupted_unknown"
    assert reads.calls == 0


@pytest.mark.asyncio
async def test_cancelled_transport_marks_unknown_and_duplicate_never_replays(
    tmp_path: Path,
) -> None:
    notifications = BlockingNotification()
    automation = service(tmp_path, notifications=notifications)  # type: ignore[arg-type]
    running = asyncio.create_task(automation.run(trigger("notification")))
    await notifications.started.wait()

    running.cancel()
    with pytest.raises(asyncio.CancelledError):
        await running
    duplicate = await automation.run(trigger("notification"))

    assert duplicate["duplicate"] is True
    assert duplicate["state"] == AutomationState.NEEDS_REVIEW.value
    assert duplicate["outcome_code"] == "automation_execution_cancelled_unknown"
    assert duplicate["retry_allowed"] is False
    assert notifications.calls == 1


def test_illegal_classification_and_corrupt_receipts_fail_closed(tmp_path: Path) -> None:
    denied = trigger("daily_review")
    denied["data_class"] = "company"
    with pytest.raises(SecretaryAutomationError, match="^automation_data_class_denied$"):
        parse_automation_trigger(denied)

    path = tmp_path / "receipts.json"
    path.write_text("not-json", encoding="utf-8")
    receipts = SecretaryAutomationReceiptStore(path)
    with pytest.raises(AutomationReceiptError, match="^automation_receipt_store_unavailable$"):
        receipts.claim(parse_automation_trigger(trigger("daily_review")))
