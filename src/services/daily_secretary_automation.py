"""Assistant-owned execution boundary for Phase 33 automation triggers."""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from src.core.daily_secretary_automation import (
    AUTOMATION_POLICIES,
    AutomationState,
    AutomationTrigger,
    AutomationWorkflow,
    SecretaryAutomationError,
    parse_automation_trigger,
)
from src.core.secretary_contract import SecretaryDataClass
from src.services.activity_history import ActivityHistoryService, ReviewPeriod
from src.services.secretary_automation_receipts import (
    AutomationReceipt,
    SecretaryAutomationReceiptStore,
)
from src.services.secretary_proposals import SecretaryProposalService
from src.services.secretary_read import SecretaryReadService


class LocalNotificationSink(Protocol):
    async def __call__(self, summary: Mapping[str, int]) -> None: ...


Clock = Callable[[], datetime]


def _result_fingerprint(value: Mapping[str, Any]) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class DailySecretaryAutomationService:
    """Claim once, execute one code-owned workflow, and persist a terminal receipt."""

    def __init__(
        self,
        *,
        reads: SecretaryReadService,
        activity: ActivityHistoryService,
        receipts: SecretaryAutomationReceiptStore,
        proposals: SecretaryProposalService | None,
        notification_sink: LocalNotificationSink | None = None,
        clock: Clock | None = None,
    ) -> None:
        self._reads = reads
        self._activity = activity
        self._receipts = receipts
        self._proposals = proposals
        self._notification_sink = notification_sink
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    async def _execute(self, trigger: AutomationTrigger) -> dict[str, Any]:
        local_date = trigger.occurred_at.astimezone(ZoneInfo(trigger.timezone)).date()
        if trigger.workflow is AutomationWorkflow.MORNING_BRIEFING:
            return await self._reads.get_daily_briefing(
                local_date=local_date,
                timezone_name=trigger.timezone,
                generated_at=self._clock(),
            )
        if trigger.workflow in {
            AutomationWorkflow.DAILY_REVIEW,
            AutomationWorkflow.WEEKLY_REVIEW,
        }:
            period = (
                ReviewPeriod.DAILY
                if trigger.workflow is AutomationWorkflow.DAILY_REVIEW
                else ReviewPeriod.WEEKLY
            )
            return self._activity.review(
                period=period,
                anchor_date=local_date.isoformat(),
                timezone_name=trigger.timezone,
            )
        if trigger.workflow is AutomationWorkflow.WORK_RESULT_CAPTURE:
            if self._proposals is None or trigger.execution_id is None:
                raise SecretaryAutomationError("automation_proposal_unavailable")
            proposal = await self._proposals.stage(
                "secretary_stage_work_result",
                {
                    "client_request_id": trigger.idempotency_key,
                    "execution_id": trigger.execution_id,
                },
                data_class=SecretaryDataClass(trigger.data_class),
            )
            return {
                "schema_version": "secretary_automation_proposal.v1",
                "session_id": proposal.session_id,
                "pending_approval": proposal.pending_approval,
            }
        if trigger.workflow is AutomationWorkflow.NOTIFICATION:
            briefing = await self._reads.get_daily_briefing(
                local_date=local_date,
                timezone_name=trigger.timezone,
                generated_at=self._clock(),
            )
            if self._notification_sink is None:
                raise SecretaryAutomationError("automation_notification_unconfigured")
            categories = briefing["categories"]
            summary = {
                "due_or_overdue": len(categories["due_or_overdue"]),
                "projects_missing_next_action": len(categories["projects_missing_next_action"]),
                "new_work_results": len(categories["new_work_results"]),
                "research_needs_review": len(categories["research_needs_review"]),
                "pending_proposals": len(categories["pending_proposals"]),
            }
            await self._notification_sink(summary)
            return {
                "schema_version": "secretary_notification_receipt.v1",
                "delivery": "local_notification",
                "counts": summary,
            }
        raise SecretaryAutomationError("automation_workflow_denied")

    async def run(self, raw_trigger: object) -> dict[str, Any]:
        trigger = parse_automation_trigger(raw_trigger)
        receipt, duplicate = self._receipts.claim(trigger)
        if duplicate:
            return self._response(receipt, duplicate=True, output=None)
        policy = AUTOMATION_POLICIES[trigger.workflow]
        try:
            async with asyncio.timeout(policy.timeout_seconds):
                output = await self._execute(trigger)
            receipt = self._receipts.finish(
                trigger.idempotency_key,
                state=AutomationState.COMPLETED,
                outcome_code="automation_completed",
                result_fingerprint=_result_fingerprint(output),
            )
            return self._response(receipt, duplicate=False, output=output)
        except SecretaryAutomationError as error:
            receipt = self._receipts.finish(
                trigger.idempotency_key,
                state=AutomationState.FAILED,
                outcome_code=str(error),
            )
            return self._response(receipt, duplicate=False, output=None)
        except (TimeoutError, asyncio.TimeoutError):
            receipt = self._receipts.finish(
                trigger.idempotency_key,
                state=AutomationState.NEEDS_REVIEW,
                outcome_code="automation_timeout_unknown",
            )
            return self._response(receipt, duplicate=False, output=None)
        except asyncio.CancelledError:
            self._receipts.finish(
                trigger.idempotency_key,
                state=AutomationState.NEEDS_REVIEW,
                outcome_code="automation_execution_cancelled_unknown",
            )
            raise
        except Exception:
            receipt = self._receipts.finish(
                trigger.idempotency_key,
                state=AutomationState.NEEDS_REVIEW,
                outcome_code="automation_execution_unknown",
            )
            return self._response(receipt, duplicate=False, output=None)

    @staticmethod
    def _response(
        receipt: AutomationReceipt,
        *,
        duplicate: bool,
        output: dict[str, Any] | None,
    ) -> dict[str, Any]:
        return {
            "schema_version": "secretary_automation_result.v1",
            "idempotency_key": receipt.idempotency_key,
            "workflow": receipt.workflow,
            "state": receipt.state,
            "outcome_code": receipt.outcome_code,
            "duplicate": duplicate,
            "retry_allowed": False,
            "receipt": receipt.public_dict(),
            "output": output,
        }

    def status(self, *, limit: int = 50) -> dict[str, Any]:
        now = self._clock()
        if now.tzinfo is None or now.utcoffset() is None:
            now = now.replace(tzinfo=timezone.utc)
        receipts = self._receipts.list_recent(limit=limit)
        latest: dict[str, AutomationReceipt | None] = {
            workflow.value: None for workflow in AutomationWorkflow
        }
        for receipt in receipts:
            if latest[receipt.workflow] is None:
                latest[receipt.workflow] = receipt
        workflows: list[dict[str, Any]] = []
        for workflow in AutomationWorkflow:
            latest_receipt = latest[workflow.value]
            freshness = "offline"
            if latest_receipt is not None:
                if latest_receipt.state in {
                    AutomationState.FAILED.value,
                    AutomationState.NEEDS_REVIEW.value,
                }:
                    freshness = "failed"
                elif latest_receipt.state == AutomationState.CLAIMED.value:
                    freshness = "running"
                elif latest_receipt.finished_at is not None:
                    try:
                        finished = datetime.fromisoformat(latest_receipt.finished_at)
                        age = max(0.0, (now - finished).total_seconds())
                        freshness = (
                            "fresh"
                            if age <= AUTOMATION_POLICIES[workflow].freshness_seconds
                            else "stale"
                        )
                    except ValueError:
                        freshness = "failed"
            workflows.append(
                {
                    "workflow": workflow.value,
                    "freshness": freshness,
                    "last_state": None if latest_receipt is None else latest_receipt.state,
                    "last_finished_at": (
                        None if latest_receipt is None else latest_receipt.finished_at
                    ),
                    "outcome_code": (
                        None if latest_receipt is None else latest_receipt.outcome_code
                    ),
                    "retry_allowed": False,
                }
            )
        return {
            "schema_version": "secretary_automation_status.v1",
            "checked_at": now.isoformat(),
            "workflows": workflows,
        }


__all__ = ["DailySecretaryAutomationService", "LocalNotificationSink"]
