from __future__ import annotations

import json

import pytest

from scripts.phase27_n8n_workflow import (
    ASSISTANT_BASE_URL,
    ASSISTANT_CREDENTIAL_ID,
    CONTEXT_TOOLS,
    MCP_CREDENTIAL_ID,
    PHASE27_MCP_WEBHOOK_ID,
    PHASE28_READ_MCP_WEBHOOK_ID,
    PHASE29_CONTEXT_MCP_WEBHOOK_ID,
    TOOLS,
    build_workflow,
)
from src.core.secretary_contract import SECRETARY_TOOL_SPECS, SecretaryToolKind


def test_phase27_workflow_exposes_exact_tools_without_approval_or_dangerous_nodes() -> None:
    workflow = build_workflow()
    expected = {spec.name for spec in SECRETARY_TOOL_SPECS}
    tool_nodes = workflow["nodes"][1:]

    assert workflow["active"] is False
    assert workflow["nodes"][0]["webhookId"] == PHASE27_MCP_WEBHOOK_ID
    assert workflow["settings"]["executionTimeout"] == 10
    assert workflow["settings"]["saveDataErrorExecution"] == "none"
    assert workflow["settings"]["saveDataSuccessExecution"] == "none"
    assert {node["parameters"]["name"] for node in tool_nodes} == expected
    assert len(tool_nodes) == len(TOOLS) == 11
    assert all("approve" not in node["parameters"]["name"] for node in tool_nodes)
    assert all(node["type"] == "@n8n/n8n-nodes-langchain.toolWorkflow" for node in tool_nodes)
    rendered = json.dumps(workflow, ensure_ascii=False)
    for denied in (
        "executeCommand",
        "readWriteFile",
        "write_sql",
        "write_obsidian",
        "OPENAI_API_KEY",
        "api_key=",
    ):
        assert denied not in rendered
    assert ASSISTANT_CREDENTIAL_ID in rendered
    assert MCP_CREDENTIAL_ID in rendered


def test_each_inline_workflow_has_fixed_loopback_http_and_no_retry() -> None:
    for tool_node in build_workflow()["nodes"][1:]:
        embedded = json.loads(tool_node["parameters"]["workflowJson"])
        types = [node["type"] for node in embedded["nodes"]]
        assert types == [
            "n8n-nodes-base.executeWorkflowTrigger",
            "n8n-nodes-base.httpRequest",
        ]
        request = embedded["nodes"][1]
        parameters = request["parameters"]
        assert parameters["url"].startswith(f"={ASSISTANT_BASE_URL}/secretary/")
        assert parameters["options"]["timeout"] == 5000
        assert parameters["options"]["redirect"]["redirect"]["followRedirects"] is False
        assert parameters["options"]["response"]["response"]["neverError"] is False
        assert "retryOnFail" not in request
        assert request["credentials"]["httpHeaderAuth"]["id"] == ASSISTANT_CREDENTIAL_ID


def test_input_schemas_are_bounded_classified_and_fail_closed() -> None:
    for node in build_workflow()["nodes"][1:]:
        schema = json.loads(node["parameters"]["inputSchema"])
        assert schema["additionalProperties"] is False
        assert "data_class" in schema["required"]
        assert schema["properties"]["data_class"]["enum"] == [
            "company",
            "personal",
            "public",
            "local_only",
        ]
        if node["parameters"]["name"].startswith("secretary_stage_"):
            assert "client_request_id" in schema["required"]
            assert schema["properties"]["client_request_id"]["pattern"] == "^[0-9a-f]{32}$"


def test_phase28_read_only_workflow_exposes_only_exact_read_tools() -> None:
    workflow = build_workflow(
        read_only=True,
        assistant_base_url="http://127.0.0.1:8765",
    )
    expected = {spec.name for spec in SECRETARY_TOOL_SPECS if spec.kind is SecretaryToolKind.READ}
    tool_nodes = workflow["nodes"][1:]
    rendered = json.dumps(workflow, ensure_ascii=False)

    assert workflow["id"] == "phase28-secretary-read-mcp"
    assert workflow["active"] is False
    assert workflow["meta"] == {
        "phase": "28.1",
        "tool_scope": "read_only",
        "credential_values_in_definition": False,
        "activation_requires_separate_approval": True,
    }
    assert workflow["nodes"][0]["parameters"]["path"] == "phase28-secretary-read"
    assert workflow["nodes"][0]["webhookId"] == PHASE28_READ_MCP_WEBHOOK_ID
    assert {node["parameters"]["name"] for node in tool_nodes} == expected
    assert len(tool_nodes) == len(expected) == 6
    assert "secretary_stage_" not in rendered
    assert "proposal" not in workflow["nodes"][0]["parameters"]["instructions"].lower()
    assert "approve" not in rendered.lower()
    for node in tool_nodes:
        assert node["typeVersion"] == 1.3
        embedded = json.loads(node["parameters"]["workflowJson"])
        assert embedded["nodes"][1]["parameters"]["url"].startswith(
            "=http://127.0.0.1:8765/secretary/"
        )
        rendered_embedded = json.dumps(embedded, ensure_ascii=False)
        assert "$json.query" in rendered_embedded


def test_phase28_work_result_workflow_exposes_one_proposal_without_approval() -> None:
    workflow = build_workflow(work_result_only=True)

    assert workflow["id"] == "phase28-secretary-work-result-mcp"
    assert workflow["active"] is False
    assert workflow["meta"] == {
        "phase": "28.2",
        "tool_scope": "staged_work_result",
        "credential_values_in_definition": False,
        "activation_requires_separate_approval": True,
    }
    assert workflow["nodes"][0]["parameters"]["path"] == "phase28-secretary-work-result"
    tools = workflow["nodes"][1:]
    assert [node["parameters"]["name"] for node in tools] == ["secretary_stage_work_result"]
    assert {node["parameters"]["name"] for node in tools} == {"secretary_stage_work_result"}
    assert all("approve" not in node["parameters"]["name"] for node in tools)
    schema = json.loads(tools[0]["parameters"]["inputSchema"])
    assert schema["required"] == ["client_request_id", "data_class", "execution_id"]
    assert schema["additionalProperties"] is False
    assert tools[0]["typeVersion"] == 1.3
    embedded = json.loads(tools[0]["parameters"]["workflowJson"])
    request = embedded["nodes"][1]["parameters"]
    assert request["contentType"] == "json"
    assert request["specifyBody"] == "json"
    assert "rawContentType" not in request


def test_phase28_workflow_scope_flags_are_mutually_exclusive() -> None:
    with pytest.raises(ValueError, match="^workflow_scope_conflict$"):
        build_workflow(read_only=True, work_result_only=True)


def test_phase29_context_workflow_exposes_only_preview_and_one_shot_consume() -> None:
    workflow = build_workflow(context_exchange_only=True)
    tools = workflow["nodes"][1:]
    rendered = json.dumps(workflow, ensure_ascii=False)

    assert workflow["id"] == "phase29-context-exchange-mcp"
    assert workflow["active"] is False
    assert workflow["nodes"][0]["webhookId"] == PHASE29_CONTEXT_MCP_WEBHOOK_ID
    assert workflow["nodes"][0]["parameters"]["path"] == "phase29-context-exchange"
    assert workflow["meta"] == {
        "phase": "29",
        "tool_scope": "context_exchange",
        "credential_values_in_definition": False,
        "activation_requires_separate_approval": True,
    }
    assert [node["parameters"]["name"] for node in tools] == [
        "secretary_stage_context_package",
        "secretary_consume_context_package",
    ]
    assert len(tools) == len(CONTEXT_TOOLS) == 2
    assert "assistant.db" not in rendered
    assert "file_path" not in rendered
    assert "approve" not in " ".join(node["parameters"]["name"] for node in tools)
    stage_schema = json.loads(tools[0]["parameters"]["inputSchema"])
    assert "data_class" not in stage_schema["required"]
    assert stage_schema["properties"]["caller_data_class"]["enum"] == [
        "company",
        "personal",
        "public",
        "local_only",
    ]
    assert stage_schema["properties"]["destination"]["const"] == "chatgpt"
    assert stage_schema["additionalProperties"] is False
    consume_schema = json.loads(tools[1]["parameters"]["inputSchema"])
    assert consume_schema["required"] == [
        "client_request_id",
        "expected_package_fingerprint",
    ]
    for node in tools:
        embedded = json.loads(node["parameters"]["workflowJson"])
        request = embedded["nodes"][1]["parameters"]
        assert request["url"].startswith("=http://127.0.0.1:8000/secretary/context-packages/")
        assert request["contentType"] == "json"
        assert "retryOnFail" not in embedded["nodes"][1]


def test_phase29_context_scope_is_mutually_exclusive_with_older_scopes() -> None:
    with pytest.raises(ValueError, match="^workflow_scope_conflict$"):
        build_workflow(read_only=True, context_exchange_only=True)
    with pytest.raises(ValueError, match="^workflow_scope_conflict$"):
        build_workflow(work_result_only=True, context_exchange_only=True)


@pytest.mark.parametrize(
    "base_url",
    [
        "https://127.0.0.1:8765",
        "http://localhost:8765",
        "http://127.0.0.1:0",
        "http://127.0.0.1:65536",
        "http://127.0.0.1:8765/path",
        "http://127.0.0.1:8765?query=value",
    ],
)
def test_assistant_base_url_rejects_non_exact_loopback_origin(base_url: str) -> None:
    with pytest.raises(ValueError, match="^assistant_base_url_invalid$"):
        build_workflow(read_only=True, assistant_base_url=base_url)
