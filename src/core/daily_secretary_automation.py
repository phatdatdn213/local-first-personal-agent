"""Deterministic contracts for Phase 33 daily secretary automation."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from types import MappingProxyType
from typing import Any, Mapping
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class SecretaryAutomationError(ValueError):
    """Fail-closed error containing only a stable code."""


class AutomationWorkflow(StrEnum):
    MORNING_BRIEFING = "morning_briefing"
    DAILY_REVIEW = "daily_review"
    WEEKLY_REVIEW = "weekly_review"
    WORK_RESULT_CAPTURE = "work_result_capture"
    NOTIFICATION = "notification"


class AutomationTriggerKind(StrEnum):
    SCHEDULE = "schedule"
    EVENT = "event"


class AutomationEffect(StrEnum):
    READ = "read"
    PROPOSAL = "proposal"
    LOCAL_NOTIFICATION = "local_notification"


class AutomationState(StrEnum):
    CLAIMED = "claimed"
    COMPLETED = "completed"
    FAILED = "failed"
    NEEDS_REVIEW = "needs_review"


@dataclass(frozen=True, slots=True)
class AutomationPolicy:
    workflow: AutomationWorkflow
    trigger_kind: AutomationTriggerKind
    effect: AutomationEffect
    timeout_seconds: int
    freshness_seconds: int


AUTOMATION_POLICIES: Mapping[AutomationWorkflow, AutomationPolicy] = MappingProxyType(
    {
        AutomationWorkflow.MORNING_BRIEFING: AutomationPolicy(
            AutomationWorkflow.MORNING_BRIEFING,
            AutomationTriggerKind.SCHEDULE,
            AutomationEffect.READ,
            5,
            36 * 60 * 60,
        ),
        AutomationWorkflow.DAILY_REVIEW: AutomationPolicy(
            AutomationWorkflow.DAILY_REVIEW,
            AutomationTriggerKind.SCHEDULE,
            AutomationEffect.READ,
            5,
            36 * 60 * 60,
        ),
        AutomationWorkflow.WEEKLY_REVIEW: AutomationPolicy(
            AutomationWorkflow.WEEKLY_REVIEW,
            AutomationTriggerKind.SCHEDULE,
            AutomationEffect.READ,
            5,
            8 * 24 * 60 * 60,
        ),
        AutomationWorkflow.WORK_RESULT_CAPTURE: AutomationPolicy(
            AutomationWorkflow.WORK_RESULT_CAPTURE,
            AutomationTriggerKind.EVENT,
            AutomationEffect.PROPOSAL,
            10,
            7 * 24 * 60 * 60,
        ),
        AutomationWorkflow.NOTIFICATION: AutomationPolicy(
            AutomationWorkflow.NOTIFICATION,
            AutomationTriggerKind.SCHEDULE,
            AutomationEffect.LOCAL_NOTIFICATION,
            5,
            36 * 60 * 60,
        ),
    }
)

_HEX_32 = re.compile(r"^[0-9a-f]{32}$")
_ALLOWED_FIELDS = frozenset(
    {
        "schema_version",
        "workflow",
        "trigger_kind",
        "occurred_at",
        "timezone",
        "data_class",
        "event_id",
        "execution_id",
    }
)


@dataclass(frozen=True, slots=True)
class AutomationTrigger:
    workflow: AutomationWorkflow
    trigger_kind: AutomationTriggerKind
    occurred_at: datetime
    timezone: str
    data_class: str
    idempotency_key: str
    event_id: str | None = None
    execution_id: str | None = None

    def fingerprint_payload(self) -> dict[str, Any]:
        return {
            "schema_version": "secretary_automation_trigger.v1",
            "workflow": self.workflow.value,
            "trigger_kind": self.trigger_kind.value,
            "occurred_at": self.occurred_at.isoformat(),
            "timezone": self.timezone,
            "data_class": self.data_class,
            "event_id": self.event_id,
            "execution_id": self.execution_id,
        }


def _aware_datetime(value: object) -> datetime:
    if not isinstance(value, str) or not 1 <= len(value) <= 64:
        raise SecretaryAutomationError("automation_occurred_at_invalid")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise SecretaryAutomationError("automation_occurred_at_invalid") from error
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise SecretaryAutomationError("automation_occurred_at_timezone_required")
    return parsed


def _identifier(value: object, *, code: str) -> str:
    if not isinstance(value, str) or _HEX_32.fullmatch(value) is None:
        raise SecretaryAutomationError(code)
    return value


def _schedule_slot(workflow: AutomationWorkflow, occurred_at: datetime, timezone: str) -> str:
    local = occurred_at.astimezone(ZoneInfo(timezone))
    if workflow is AutomationWorkflow.WEEKLY_REVIEW:
        year, week, _weekday = local.isocalendar()
        return f"{year}-W{week:02d}"
    return local.date().isoformat()


def _idempotency_key(
    workflow: AutomationWorkflow,
    occurred_at: datetime,
    timezone: str,
    event_id: str | None,
) -> str:
    identity = event_id if event_id is not None else _schedule_slot(workflow, occurred_at, timezone)
    encoded = json.dumps(
        ["secretary_automation.v1", workflow.value, timezone, identity],
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:32]


def parse_automation_trigger(raw: object) -> AutomationTrigger:
    if not isinstance(raw, dict) or any(not isinstance(key, str) for key in raw):
        raise SecretaryAutomationError("automation_trigger_invalid")
    if frozenset(raw) - _ALLOWED_FIELDS:
        raise SecretaryAutomationError("automation_trigger_fields_invalid")
    if raw.get("schema_version") != "secretary_automation_trigger.v1":
        raise SecretaryAutomationError("automation_schema_invalid")
    raw_workflow = raw.get("workflow")
    raw_trigger_kind = raw.get("trigger_kind")
    if not isinstance(raw_workflow, str) or not isinstance(raw_trigger_kind, str):
        raise SecretaryAutomationError("automation_workflow_invalid")
    try:
        workflow = AutomationWorkflow(raw_workflow)
        trigger_kind = AutomationTriggerKind(raw_trigger_kind)
    except (TypeError, ValueError) as error:
        raise SecretaryAutomationError("automation_workflow_invalid") from error
    policy = AUTOMATION_POLICIES[workflow]
    if trigger_kind is not policy.trigger_kind:
        raise SecretaryAutomationError("automation_trigger_kind_denied")
    data_class = raw.get("data_class")
    if data_class not in {"local_only", "personal"}:
        raise SecretaryAutomationError("automation_data_class_denied")
    timezone = raw.get("timezone")
    if not isinstance(timezone, str) or not 1 <= len(timezone) <= 64:
        raise SecretaryAutomationError("automation_timezone_invalid")
    try:
        ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise SecretaryAutomationError("automation_timezone_invalid") from error
    occurred_at = _aware_datetime(raw.get("occurred_at"))
    event_id = raw.get("event_id")
    execution_id = raw.get("execution_id")
    if workflow is AutomationWorkflow.WORK_RESULT_CAPTURE:
        event_id = _identifier(event_id, code="automation_event_id_invalid")
        execution_id = _identifier(execution_id, code="automation_execution_id_invalid")
    elif event_id is not None or execution_id is not None:
        raise SecretaryAutomationError("automation_trigger_fields_invalid")
    return AutomationTrigger(
        workflow=workflow,
        trigger_kind=trigger_kind,
        occurred_at=occurred_at,
        timezone=timezone,
        data_class=data_class,
        event_id=event_id,
        execution_id=execution_id,
        idempotency_key=_idempotency_key(workflow, occurred_at, timezone, event_id),
    )


def automation_fingerprint(trigger: AutomationTrigger) -> str:
    payload = trigger.fingerprint_payload()
    if trigger.trigger_kind is AutomationTriggerKind.SCHEDULE:
        payload["occurred_at"] = _schedule_slot(
            trigger.workflow,
            trigger.occurred_at,
            trigger.timezone,
        )
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


__all__ = [
    "AUTOMATION_POLICIES",
    "AutomationEffect",
    "AutomationPolicy",
    "AutomationState",
    "AutomationTrigger",
    "AutomationTriggerKind",
    "AutomationWorkflow",
    "SecretaryAutomationError",
    "automation_fingerprint",
    "parse_automation_trigger",
]
