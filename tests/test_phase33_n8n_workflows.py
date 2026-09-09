from __future__ import annotations

import json

import pytest

from scripts.phase33_n8n_workflows import (
    ASSISTANT_CREDENTIAL_ID,
    AutomationWorkflow,
    build_workflow,
    build_workflows,
)
from src.core.daily_secretary_automation import AUTOMATION_POLICIES


def test_phase33_has_five_inactive_transport_only_workflows() -> None:
    workflows = build_workflows()

    assert [item["meta"]["workflow"] for item in workflows] == [
        item.value for item in AutomationWorkflow
    ]
    assert all(item["active"] is False for item in workflows)
    assert all(len(item["nodes"]) == 2 for item in workflows)
    assert all(item["meta"]["receipt_owner"] == "assistant" for item in workflows)
    assert all(item["meta"]["idempotency_owner"] == "assistant" for item in workflows)
    assert all(item["meta"]["retry_on_unknown"] is False for item in workflows)
    rendered = json.dumps(workflows, ensure_ascii=False)
    for denied in (
        "/approvals",
        "/orchestrator/",
        "executeCommand",
        "readWriteFile",
        "sqlite",
        "sendEmail",
        "googleCalendar",
    ):
        assert denied not in rendered


def test_each_workflow_has_exact_trigger_timeout_scope_and_no_retry() -> None:
    for workflow in AutomationWorkflow:
        artifact = build_workflow(workflow)
        policy = AUTOMATION_POLICIES[workflow]
        trigger, request = artifact["nodes"]
        body = request["parameters"]["jsonBody"]

        assert artifact["settings"]["executionTimeout"] == policy.timeout_seconds + 2
        assert request["parameters"]["options"]["timeout"] == policy.timeout_seconds * 1000
        assert "retryOnFail" not in request
        assert request["parameters"]["url"] == (
            "=http://127.0.0.1:8000/secretary/automation/triggers"
        )
        assert request["credentials"]["httpHeaderAuth"]["id"] == ASSISTANT_CREDENTIAL_ID
        assert f'"workflow": {json.dumps(workflow.value)}' in body
        assert f'"trigger_kind": {json.dumps(policy.trigger_kind.value)}' in body
        if policy.trigger_kind.value == "schedule":
            assert trigger["type"] == "n8n-nodes-base.scheduleTrigger"
            assert "event_id" not in body
        else:
            assert trigger["type"] == "n8n-nodes-base.executeWorkflowTrigger"
            assert '"event_id": $json.event_id' in body
            assert '"execution_id": $json.execution_id' in body


@pytest.mark.parametrize(
    "base_url",
    ["https://127.0.0.1:8000", "http://localhost:8000", "http://127.0.0.1:8000/x"],
)
def test_phase33_rejects_non_exact_loopback_origin(base_url: str) -> None:
    with pytest.raises(ValueError, match="^assistant_base_url_invalid$"):
        build_workflows(assistant_base_url=base_url)
