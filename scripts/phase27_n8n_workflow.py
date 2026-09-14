#!/usr/bin/env python3
"""Build the inactive Phase 27 n8n MCP workflow without reading secrets.

The generated definition contains credential *references* only.  It is safe to
review and import, but must not be activated until both referenced credentials
exist and the separate activation gate has been approved.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any


ASSISTANT_CREDENTIAL_ID = "PHASE27_ASSISTANT_API_CREDENTIAL_ID"
MCP_CREDENTIAL_ID = "PHASE27_MCP_INBOUND_CREDENTIAL_ID"
PHASE27_MCP_WEBHOOK_ID = "00000000-0000-4000-8000-000000002700"
PHASE28_READ_MCP_WEBHOOK_ID = "00000000-0000-4000-8000-000000002801"
PHASE28_WORK_RESULT_MCP_WEBHOOK_ID = "00000000-0000-4000-8000-000000002802"
PHASE29_CONTEXT_MCP_WEBHOOK_ID = "00000000-0000-4000-8000-000000002900"
ASSISTANT_BASE_URL = "http://127.0.0.1:8000"
DATA_CLASSES = ["company", "personal", "public", "local_only"]
_LOOPBACK_BASE_URL = re.compile(r"^http://127\.0\.0\.1:(\d{1,5})$")


TOOLS: tuple[dict[str, Any], ...] = (
    {
        "name": "secretary_get_today",
        "kind": "read",
        "method": "GET",
        "path": "/secretary/today",
        "properties": {
            "data_class": {"type": "string", "enum": DATA_CLASSES},
            "date": {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"},
            "timezone": {"type": "string", "maxLength": 64},
        },
        "required": ["data_class"],
        "query": ["date", "timezone"],
    },
    {
        "name": "secretary_search_memory",
        "kind": "read",
        "method": "POST",
        "path": "/secretary/memory/search",
        "properties": {
            "data_class": {"type": "string", "enum": DATA_CLASSES},
            "query": {"type": "string", "minLength": 1, "maxLength": 500},
            "limit": {"type": "integer", "minimum": 1, "maximum": 20},
        },
        "required": ["data_class", "query"],
        "body": ["query", "limit"],
    },
    {
        "name": "secretary_get_project_context",
        "kind": "read",
        "method": "GET",
        "path": "/secretary/projects/{{$json.project_id}}",
        "properties": {
            "data_class": {"type": "string", "enum": DATA_CLASSES},
            "project_id": {"type": "integer", "minimum": 1},
            "item_limit": {"type": "integer", "minimum": 1, "maximum": 50},
        },
        "required": ["data_class", "project_id"],
        "query": ["item_limit"],
    },
    {
        "name": "secretary_get_todos",
        "kind": "read",
        "method": "GET",
        "path": "/secretary/todos",
        "properties": {
            "data_class": {"type": "string", "enum": DATA_CLASSES},
            "status": {
                "type": "string",
                "enum": ["active", "completed", "archived", "all"],
            },
            "limit": {"type": "integer", "minimum": 1, "maximum": 50},
            "offset": {"type": "integer", "minimum": 0, "maximum": 10_000},
        },
        "required": ["data_class"],
        "query": ["status", "limit", "offset"],
    },
    {
        "name": "secretary_get_note",
        "kind": "read",
        "method": "GET",
        "path": "/secretary/notes/{{$json.slug}}",
        "properties": {
            "data_class": {"type": "string", "enum": DATA_CLASSES},
            "slug": {"type": "string", "pattern": r"^[\w-]{1,120}$"},
        },
        "required": ["data_class", "slug"],
    },
    {
        "name": "secretary_get_recent_work_results",
        "kind": "read",
        "method": "GET",
        "path": "/secretary/work-results",
        "properties": {
            "data_class": {"type": "string", "enum": DATA_CLASSES},
            "state": {
                "type": "string",
                "enum": ["completed", "failed", "needs_review"],
            },
            "limit": {"type": "integer", "minimum": 1, "maximum": 20},
            "offset": {"type": "integer", "minimum": 0, "maximum": 10_000},
        },
        "required": ["data_class"],
        "query": ["state", "limit", "offset"],
    },
    {
        "name": "secretary_stage_capture",
        "kind": "proposal",
        "method": "POST",
        "path": "/secretary/proposals/capture",
        "properties": {
            "client_request_id": {"type": "string", "pattern": "^[0-9a-f]{32}$"},
            "data_class": {"type": "string", "enum": DATA_CLASSES},
            "input_type": {"type": "string", "const": "text"},
            "content": {"type": "string", "minLength": 1, "maxLength": 1200},
        },
        "required": ["client_request_id", "data_class", "content"],
        "body": ["client_request_id", "data_class", "input_type", "content"],
    },
    {
        "name": "secretary_stage_todo",
        "kind": "proposal",
        "method": "POST",
        "path": "/secretary/proposals/todo",
        "properties": {
            "client_request_id": {"type": "string", "pattern": "^[0-9a-f]{32}$"},
            "data_class": {"type": "string", "enum": DATA_CLASSES},
            "title": {"type": "string", "minLength": 1, "maxLength": 256},
            "description": {"type": "string", "maxLength": 4000},
            "due_at": {"type": ["string", "null"], "maxLength": 64},
        },
        "required": ["client_request_id", "data_class", "title"],
        "body": ["client_request_id", "data_class", "title", "description", "due_at"],
    },
    {
        "name": "secretary_stage_project",
        "kind": "proposal",
        "method": "POST",
        "path": "/secretary/proposals/project",
        "properties": {
            "client_request_id": {"type": "string", "pattern": "^[0-9a-f]{32}$"},
            "data_class": {"type": "string", "enum": DATA_CLASSES},
            "title": {"type": "string", "minLength": 1, "maxLength": 256},
            "goal": {"type": "string", "minLength": 1, "maxLength": 1200},
            "description": {"type": "string", "maxLength": 4000},
            "due_at": {"type": ["string", "null"], "maxLength": 64},
        },
        "required": ["client_request_id", "data_class", "title", "goal"],
        "body": [
            "client_request_id",
            "data_class",
            "title",
            "goal",
            "description",
            "due_at",
        ],
    },
    {
        "name": "secretary_stage_note",
        "kind": "proposal",
        "method": "POST",
        "path": "/secretary/proposals/note",
        "properties": {
            "client_request_id": {"type": "string", "pattern": "^[0-9a-f]{32}$"},
            "data_class": {"type": "string", "enum": DATA_CLASSES},
            "title": {"type": "string", "minLength": 1, "maxLength": 256},
            "content": {"type": "string", "minLength": 1, "maxLength": 128_000},
            "tags": {
                "type": "array",
                "maxItems": 20,
                "uniqueItems": True,
                "items": {"type": "string", "minLength": 1, "maxLength": 80},
            },
        },
        "required": ["client_request_id", "data_class", "title", "content"],
        "body": ["client_request_id", "data_class", "title", "content", "tags"],
    },
    {
        "name": "secretary_stage_work_result",
        "kind": "proposal",
        "method": "POST",
        "path": "/secretary/proposals/work-result",
        "properties": {
            "client_request_id": {"type": "string", "pattern": "^[0-9a-f]{32}$"},
            "data_class": {"type": "string", "enum": DATA_CLASSES},
            "execution_id": {"type": "string", "pattern": "^[0-9a-f]{32}$"},
        },
        "required": ["client_request_id", "data_class", "execution_id"],
        "body": ["client_request_id", "data_class", "execution_id"],
    },
)

CONTEXT_TOOLS: tuple[dict[str, Any], ...] = (
    {
        "name": "secretary_stage_context_package",
        "kind": "proposal",
        "method": "POST",
        "path": "/secretary/context-packages/preview",
        "properties": {
            "client_request_id": {"type": "string", "pattern": "^[0-9a-f]{32}$"},
            "source_id": {
                "type": "string",
                "pattern": r"^(todo|project|note):[\w-]{1,120}$",
            },
            "purpose": {"type": "string", "minLength": 1, "maxLength": 500},
            "requested_fields": {
                "type": "array",
                "minItems": 1,
                "maxItems": 8,
                "uniqueItems": True,
                "items": {"type": "string", "maxLength": 32},
            },
            "destination": {"type": "string", "const": "chatgpt"},
            "caller_data_class": {"type": "string", "enum": DATA_CLASSES},
        },
        "required": [
            "client_request_id",
            "source_id",
            "purpose",
            "requested_fields",
            "destination",
        ],
        "body": [
            "client_request_id",
            "source_id",
            "purpose",
            "requested_fields",
            "destination",
            "caller_data_class",
        ],
    },
    {
        "name": "secretary_consume_context_package",
        "kind": "egress",
        "method": "POST",
        "path": "/secretary/context-packages/consume",
        "properties": {
            "client_request_id": {"type": "string", "pattern": "^[0-9a-f]{32}$"},
            "expected_package_fingerprint": {
                "type": "string",
                "pattern": "^[0-9a-f]{64}$",
            },
        },
        "required": ["client_request_id", "expected_package_fingerprint"],
        "body": ["client_request_id", "expected_package_fingerprint"],
    },
)


def _object_expression(fields: list[str]) -> str:
    pairs = ", ".join(f"{json.dumps(field)}: $json.query[{json.dumps(field)}]" for field in fields)
    return (
        "={{ JSON.stringify(Object.fromEntries(Object.entries({"
        + pairs
        + "}).filter(([, value]) => value !== undefined && value !== null && value !== ''))) }}"
    )


def _validate_assistant_base_url(value: str) -> str:
    match = _LOOPBACK_BASE_URL.fullmatch(value)
    if match is None or not 1 <= int(match.group(1)) <= 65_535:
        raise ValueError("assistant_base_url_invalid")
    return value


def _inline_workflow(tool: dict[str, Any], *, assistant_base_url: str) -> str:
    tool_path = tool["path"].replace("$json.", "$json.query.")
    parameters: dict[str, Any] = {
        "url": f"={assistant_base_url}{tool_path}",
        "authentication": "genericCredentialType",
        "genericAuthType": "httpHeaderAuth",
        "options": {
            "timeout": 5000,
            "redirect": {"redirect": {"followRedirects": False}},
            "response": {
                "response": {
                    "neverError": False,
                    "responseFormat": "json",
                }
            },
        },
    }
    if tool["method"] == "POST":
        parameters.update(
            {
                "method": "POST",
                "sendBody": True,
                "contentType": "json",
                "sendQuery": False,
                "specifyBody": "json",
                # ToolWorkflow v1 passes MCP arguments under the query envelope.
                "jsonBody": (
                    "={{ $json.query.payload }}"
                    if tool["name"] == "secretary_stage_personal_os_work_result"
                    else _object_expression(tool["body"])
                ),
            }
        )
    elif tool.get("query"):
        parameters.update(
            {
                "sendQuery": True,
                "specifyQuery": "json",
                "jsonQuery": _object_expression(tool["query"]),
            }
        )
    workflow = {
        "nodes": [
            {
                "parameters": {"inputSource": "passthrough"},
                "id": f"trigger-{tool['name']}",
                "name": "Tool Input",
                "type": "n8n-nodes-base.executeWorkflowTrigger",
                "typeVersion": 1.1,
                "position": [0, 0],
            },
            {
                "parameters": parameters,
                "id": f"http-{tool['name']}",
                "name": "Assistant API",
                "type": "n8n-nodes-base.httpRequest",
                "typeVersion": 4.2,
                "position": [260, 0],
                "credentials": {
                    "httpHeaderAuth": {
                        "id": ASSISTANT_CREDENTIAL_ID,
                        "name": "Phase 27 Assistant API Key",
                    }
                },
            },
        ],
        "connections": {
            "Tool Input": {"main": [[{"node": "Assistant API", "type": "main", "index": 0}]]}
        },
        "settings": {"executionOrder": "v1"},
    }
    return json.dumps(workflow, ensure_ascii=False, separators=(",", ":"))


def build_workflow(
    *,
    read_only: bool = False,
    work_result_only: bool = False,
    context_exchange_only: bool = False,
    personal_os_only: bool = False,
    assistant_base_url: str = ASSISTANT_BASE_URL,
) -> dict[str, Any]:
    if sum((read_only, work_result_only, context_exchange_only, personal_os_only)) > 1:
        raise ValueError("workflow_scope_conflict")
    assistant_base_url = _validate_assistant_base_url(assistant_base_url)
    personal_os_tool: dict[str, Any] = {}
    if personal_os_only:
        from src.core.context_exchange import WorkResultV1

        payload_schema = WorkResultV1.model_json_schema()
        definitions = payload_schema.pop("$defs")
        personal_os_tool = {
            "name": "secretary_stage_personal_os_work_result",
            "method": "POST",
            "kind": "proposal",
            "path": "/secretary/personal-os/work-results",
            "body": ["payload"],
            "properties": {"payload": payload_schema},
            "required": ["payload"],
            "input_schema": {
                "type": "object",
                "properties": {"payload": payload_schema},
                "required": ["payload"],
                "additionalProperties": False,
                "$defs": definitions,
            },
        }
    selected_tools = (
        (personal_os_tool,)
        if personal_os_only
        else CONTEXT_TOOLS
        if context_exchange_only
        else tuple(
            tool
            for tool in TOOLS
            if (
                (not read_only and not work_result_only)
                or (read_only and tool["kind"] == "read")
                or (work_result_only and tool["name"] == "secretary_stage_work_result")
            )
        )
    )
    if personal_os_only:
        workflow_id = "personal-os-work-result-mcp"
        workflow_name = "Personal OS - Ordinary T11 (inactive)"
        trigger_id = "personal-os-mcp-trigger"
        trigger_name = "Personal OS T11 MCP"
        trigger_path = "personal-os-work-result"
        webhook_id = "00000000-0000-4000-8000-000000003600"
        instructions = (
            "Receive one T11 proposal; no approval, note read, specialist, retry or fallback."
        )
        version_id = "00000000-0000-4000-8000-000000000360"
        phase = "personal-os-v1"
    elif context_exchange_only:
        workflow_id = "phase29-context-exchange-mcp"
        workflow_name = "Phase 29 - Governed Context Exchange MCP (inactive)"
        trigger_id = "phase29-context-mcp-trigger"
        trigger_name = "Phase 29 Governed Context Exchange MCP"
        trigger_path = "phase29-context-exchange"
        webhook_id = PHASE29_CONTEXT_MCP_WEBHOOK_ID
        instructions = (
            "Stage an exact backend-classified context preview, then consume only its "
            "approved one-shot receipt. No approval, declassification, SQL, filesystem, retry, "
            "or fallback authority."
        )
        version_id = "00000000-0000-4000-8000-000000000290"
        phase = "29"
    elif read_only:
        workflow_id = "phase28-secretary-read-mcp"
        workflow_name = "Phase 28.1 - Local Secretary Read MCP (inactive)"
        trigger_id = "phase28-read-mcp-trigger"
        trigger_name = "Phase 28.1 Secretary Read MCP"
        trigger_path = "phase28-secretary-read"
        webhook_id = PHASE28_READ_MCP_WEBHOOK_ID
        instructions = (
            "Exact local Secretary read tools only. Read-only; no mutation or approval authority."
        )
        version_id = "00000000-0000-4000-8000-000000000281"
        phase = "28.1"
    elif work_result_only:
        workflow_id = "phase28-secretary-work-result-mcp"
        workflow_name = "Phase 28.2 - Local Secretary Work Result MCP (inactive)"
        trigger_id = "phase28-work-result-mcp-trigger"
        trigger_name = "Phase 28.2 Secretary Work Result MCP"
        trigger_path = "phase28-secretary-work-result"
        webhook_id = PHASE28_WORK_RESULT_MCP_WEBHOOK_ID
        instructions = (
            "Stage exactly one work-result preview. No approval, canonical write, "
            "retry, fallback, or other proposal authority."
        )
        version_id = "00000000-0000-4000-8000-000000000282"
        phase = "28.2"
    else:
        workflow_id = "phase27-secretary-mcp"
        workflow_name = "Phase 27 - Local Secretary MCP (inactive)"
        trigger_id = "phase27-mcp-trigger"
        trigger_name = "Phase 27 Secretary MCP"
        trigger_path = "phase27-secretary"
        webhook_id = PHASE27_MCP_WEBHOOK_ID
        instructions = (
            "Exact local Secretary tools only. Proposal tools stage previews; "
            "this server has no approval tool and must not retry a timed-out write."
        )
        version_id = "00000000-0000-4000-8000-000000000027"
        phase = "27"

    nodes: list[dict[str, Any]] = [
        {
            "parameters": {
                "authentication": "headerAuth",
                "path": trigger_path,
                "instructions": instructions,
            },
            "id": trigger_id,
            "name": trigger_name,
            "type": "@n8n/n8n-nodes-langchain.mcpTrigger",
            "typeVersion": 2.1,
            "webhookId": webhook_id,
            "position": [0, 0],
            "credentials": {
                "httpHeaderAuth": {
                    "id": MCP_CREDENTIAL_ID,
                    "name": "Phase 27 MCP Inbound Auth",
                }
            },
        }
    ]
    connections: dict[str, Any] = {}
    for index, tool in enumerate(selected_tools):
        node_name = tool["name"]
        nodes.append(
            {
                "parameters": {
                    "name": node_name,
                    "description": (
                        "Read bounded canonical data."
                        if tool["method"] == "GET" or node_name == "secretary_search_memory"
                        else "Stage one exact preview; never approve or retry automatically."
                    ),
                    "source": "parameter",
                    "workflowJson": _inline_workflow(
                        tool,
                        assistant_base_url=assistant_base_url,
                    ),
                    "specifyInputSchema": True,
                    "schemaType": "manual",
                    "inputSchema": json.dumps(
                        tool.get(
                            "input_schema",
                            {
                                "type": "object",
                                "properties": tool["properties"],
                                "required": tool["required"],
                                "additionalProperties": False,
                            },
                        ),
                        ensure_ascii=False,
                        separators=(",", ":"),
                    ),
                },
                "id": f"tool-{node_name}",
                "name": node_name,
                "type": "@n8n/n8n-nodes-langchain.toolWorkflow",
                # v1.3 is the latest Tool Workflow implementation that honors
                # the explicit JSON Schema fields below.  v2.1 silently ignores
                # them and degrades every tool to a single free-form `input`
                # string, which breaks the deterministic Secretary contract.
                "typeVersion": 1.3,
                "position": [300 + (index % 2) * 320, -500 + (index // 2) * 180],
            }
        )
        connections[node_name] = {
            "ai_tool": [[{"node": trigger_name, "type": "ai_tool", "index": 0}]]
        }
    return {
        "id": workflow_id,
        "name": workflow_name,
        "nodes": nodes,
        "connections": connections,
        "active": False,
        "settings": {
            "executionOrder": "v1",
            "executionTimeout": 10,
            "saveDataErrorExecution": "none",
            "saveDataSuccessExecution": "none",
            "saveExecutionProgress": False,
            "saveManualExecutions": False,
        },
        "versionId": version_id,
        "meta": {
            "phase": phase,
            "tool_scope": (
                "personal_os_result"
                if personal_os_only
                else "context_exchange"
                if context_exchange_only
                else "read_only"
                if read_only
                else "staged_work_result"
                if work_result_only
                else "read_and_proposal"
            ),
            "credential_values_in_definition": False,
            "activation_requires_separate_approval": True,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--read-only",
        action="store_true",
        help="Generate the inactive Phase 28.1 six-tool read-only MCP workflow.",
    )
    parser.add_argument(
        "--work-result-only",
        action="store_true",
        help="Generate the inactive Phase 28.2 one-tool staged-work-result workflow.",
    )
    parser.add_argument(
        "--context-exchange-only",
        action="store_true",
        help="Generate the inactive Phase 29 two-tool governed context workflow.",
    )
    parser.add_argument("--personal-os-only", action="store_true")
    parser.add_argument(
        "--assistant-base-url",
        default=ASSISTANT_BASE_URL,
        help="Exact loopback Assistant API origin (default: %(default)s).",
    )
    args = parser.parse_args()
    rendered = (
        json.dumps(
            build_workflow(
                read_only=args.read_only,
                work_result_only=args.work_result_only,
                context_exchange_only=args.context_exchange_only,
                personal_os_only=args.personal_os_only,
                assistant_base_url=args.assistant_base_url,
            ),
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
