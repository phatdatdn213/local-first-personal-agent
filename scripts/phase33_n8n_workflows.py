#!/usr/bin/env python3
"""Generate inactive, transport-only Phase 33 n8n workflows."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from src.core.daily_secretary_automation import (
    AUTOMATION_POLICIES,
    AutomationWorkflow,
)

ASSISTANT_BASE_URL = "http://127.0.0.1:8000"
ASSISTANT_CREDENTIAL_ID = "PHASE33_ASSISTANT_API_CREDENTIAL_ID"
_LOOPBACK_BASE_URL = re.compile(r"^http://127\.0\.0\.1:(\d{1,5})$")

_SCHEDULES = {
    AutomationWorkflow.MORNING_BRIEFING: "0 7 * * *",
    AutomationWorkflow.DAILY_REVIEW: "0 18 * * *",
    AutomationWorkflow.WEEKLY_REVIEW: "30 18 * * 0",
    AutomationWorkflow.NOTIFICATION: "5 7 * * *",
}


def _validate_base_url(value: str) -> str:
    match = _LOOPBACK_BASE_URL.fullmatch(value)
    if match is None or not 1 <= int(match.group(1)) <= 65_535:
        raise ValueError("assistant_base_url_invalid")
    return value


def _trigger_node(workflow: AutomationWorkflow) -> dict[str, Any]:
    if workflow is AutomationWorkflow.WORK_RESULT_CAPTURE:
        return {
            "parameters": {"inputSource": "passthrough"},
            "id": f"phase33-{workflow.value}-event",
            "name": "Internal Work Result Event",
            "type": "n8n-nodes-base.executeWorkflowTrigger",
            "typeVersion": 1.1,
            "position": [0, 0],
        }
    return {
        "parameters": {
            "rule": {
                "interval": [
                    {
                        "field": "cronExpression",
                        "expression": _SCHEDULES[workflow],
                    }
                ]
            }
        },
        "id": f"phase33-{workflow.value}-schedule",
        "name": "Code-owned Schedule",
        "type": "n8n-nodes-base.scheduleTrigger",
        "typeVersion": 1.2,
        "position": [0, 0],
    }


def _request_body(workflow: AutomationWorkflow) -> str:
    policy = AUTOMATION_POLICIES[workflow]
    base = {
        "schema_version": "secretary_automation_trigger.v1",
        "workflow": workflow.value,
        "trigger_kind": policy.trigger_kind.value,
        "timezone": "Asia/Ho_Chi_Minh",
        "data_class": "local_only",
    }
    pairs = [f"{json.dumps(key)}: {json.dumps(value)}" for key, value in base.items()]
    pairs.append('"occurred_at": ($json.occurred_at || $json.timestamp || $now.toISO())')
    if workflow is AutomationWorkflow.WORK_RESULT_CAPTURE:
        pairs.extend(
            [
                '"event_id": $json.event_id',
                '"execution_id": $json.execution_id',
            ]
        )
    return "={{ JSON.stringify({" + ", ".join(pairs) + "}) }}"


def build_workflow(
    workflow: AutomationWorkflow,
    *,
    assistant_base_url: str = ASSISTANT_BASE_URL,
) -> dict[str, Any]:
    assistant_base_url = _validate_base_url(assistant_base_url)
    policy = AUTOMATION_POLICIES[workflow]
    trigger = _trigger_node(workflow)
    request = {
        "parameters": {
            "url": f"={assistant_base_url}/secretary/automation/triggers",
            "authentication": "genericCredentialType",
            "genericAuthType": "httpHeaderAuth",
            "method": "POST",
            "sendBody": True,
            "contentType": "json",
            "specifyBody": "json",
            "jsonBody": _request_body(workflow),
            "options": {
                "timeout": policy.timeout_seconds * 1000,
                "redirect": {"redirect": {"followRedirects": False}},
                "response": {"response": {"neverError": False, "responseFormat": "json"}},
            },
        },
        "id": f"phase33-{workflow.value}-assistant",
        "name": "Assistant Automation Boundary",
        "type": "n8n-nodes-base.httpRequest",
        "typeVersion": 4.2,
        "position": [300, 0],
        "credentials": {
            "httpHeaderAuth": {
                "id": ASSISTANT_CREDENTIAL_ID,
                "name": "Phase 33 Assistant API Key",
            }
        },
    }
    return {
        "id": f"phase33-{workflow.value}",
        "name": f"Phase 33 - {workflow.value} (inactive)",
        "nodes": [trigger, request],
        "connections": {
            trigger["name"]: {"main": [[{"node": request["name"], "type": "main", "index": 0}]]}
        },
        "active": False,
        "settings": {
            "executionOrder": "v1",
            "executionTimeout": policy.timeout_seconds + 2,
            "saveDataErrorExecution": "none",
            "saveDataSuccessExecution": "none",
            "saveExecutionProgress": False,
            "saveManualExecutions": False,
        },
        "meta": {
            "phase": "33",
            "workflow": workflow.value,
            "trigger_kind": policy.trigger_kind.value,
            "effect": policy.effect.value,
            "idempotency_owner": "assistant",
            "receipt_owner": "assistant",
            "retry_on_unknown": False,
            "credential_values_in_definition": False,
            "activation_requires_separate_approval": True,
        },
    }


def build_workflows(*, assistant_base_url: str = ASSISTANT_BASE_URL) -> list[dict[str, Any]]:
    return [
        build_workflow(workflow, assistant_base_url=assistant_base_url)
        for workflow in AutomationWorkflow
    ]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    parser.add_argument("--assistant-base-url", default=ASSISTANT_BASE_URL)
    args = parser.parse_args()
    rendered = (
        json.dumps(
            build_workflows(assistant_base_url=args.assistant_base_url),
            ensure_ascii=False,
            indent=2,
        )
        + "\n"
    )
    if args.output is None:
        print(rendered, end="")
    else:
        args.output.write_text(rendered, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
