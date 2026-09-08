from __future__ import annotations

from typing import Any

import pytest
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import TextContent

from src.core.secretary_activation import (
    SecretaryActivationScope,
    SecretaryConnectionProfile,
)
from src.mcp.servers import secretary_n8n


def _text_output(result: Any) -> str:
    content = result if isinstance(result, list) else result.content or []
    return "\n".join(block.text for block in content if isinstance(block, TextContent))


def _staged_profile() -> SecretaryConnectionProfile:
    return SecretaryConnectionProfile(
        account_alias="company-pro",
        profile_name="phase28-company-pro",
        tunnel_id="tunnel_" + "a" * 32,
        app_id="asdk_app_" + "b" * 32,
        organization_id="org-Synthetic123456",
        workspace_id="11111111-2222-4333-8444-555555555555",
        scope=SecretaryActivationScope.STAGED_WORK_RESULT,
    )


def _context_profile() -> SecretaryConnectionProfile:
    profile = _staged_profile()
    return SecretaryConnectionProfile(
        account_alias=profile.account_alias,
        profile_name="phase29-company-pro",
        tunnel_id=profile.tunnel_id,
        app_id=profile.app_id,
        organization_id=profile.organization_id,
        workspace_id=profile.workspace_id,
        scope=SecretaryActivationScope.CONTEXT_EXCHANGE,
    )


@pytest.mark.asyncio
async def test_secretary_n8n_server_advertises_exact_safe_read_contract() -> None:
    server = secretary_n8n.create_server(
        secretary_n8n.DEFAULT_N8N_URL,
        "Bearer synthetic-not-a-secret",
    )

    tools = await server.list_tools()

    assert {tool.name for tool in tools} == {
        "secretary_get_today",
        "secretary_search_memory",
        "secretary_get_project_context",
        "secretary_get_todos",
        "secretary_get_note",
        "secretary_get_recent_work_results",
    }
    assert all(tool.annotations is not None for tool in tools)
    assert all(tool.annotations.readOnlyHint is True for tool in tools if tool.annotations)
    assert all(tool.annotations.destructiveHint is False for tool in tools if tool.annotations)
    assert all(tool.annotations.openWorldHint is False for tool in tools if tool.annotations)
    todos = next(tool for tool in tools if tool.name == "secretary_get_todos")
    assert all(tool.inputSchema["additionalProperties"] is False for tool in tools)
    assert todos.inputSchema["required"] == ["data_class"]
    assert todos.inputSchema["properties"]["limit"]["maximum"] == 50
    assert todos.inputSchema["properties"]["offset"]["minimum"] == 0


@pytest.mark.asyncio
async def test_secretary_n8n_server_forwards_one_exact_todo_call(monkeypatch) -> None:
    calls: list[tuple[str, str, str, dict[str, Any]]] = []

    async def fake_call(
        endpoint: str,
        authorization: str,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> str:
        calls.append((endpoint, authorization, tool_name, arguments))
        return "PHASE28_N8N_READ_OK"

    monkeypatch.setattr(secretary_n8n, "_call_n8n", fake_call)
    server = secretary_n8n.create_server(
        secretary_n8n.DEFAULT_N8N_URL,
        "Bearer synthetic-not-a-secret",
    )

    result = await server.call_tool(
        "secretary_get_todos",
        {"data_class": "personal", "status": "active", "limit": 5, "offset": 0},
    )

    assert _text_output(result) == "PHASE28_N8N_READ_OK"
    assert calls == [
        (
            secretary_n8n.DEFAULT_N8N_URL,
            "Bearer synthetic-not-a-secret",
            "secretary_get_todos",
            {"data_class": "personal", "status": "active", "limit": 5, "offset": 0},
        )
    ]


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://127.0.0.1:5680/mcp/phase28-secretary-read",
        "http://localhost:5680/mcp/phase28-secretary-read",
        "http://127.0.0.1:0/mcp/phase28-secretary-read",
        "http://127.0.0.1:5680/mcp/other",
    ],
)
def test_secretary_n8n_server_rejects_non_exact_loopback_endpoint(endpoint: str) -> None:
    with pytest.raises(ValueError, match="^secretary_n8n_url_invalid$"):
        secretary_n8n.create_server(endpoint, "Bearer synthetic-not-a-secret")


@pytest.mark.parametrize("authorization", ["", "synthetic", "Bearer ", "Bearer ok\nno"])
def test_secretary_n8n_server_rejects_invalid_authorization(authorization: str) -> None:
    with pytest.raises(ValueError, match="^secretary_n8n_authorization_invalid$"):
        secretary_n8n.create_server(secretary_n8n.DEFAULT_N8N_URL, authorization)


@pytest.mark.asyncio
async def test_staged_server_advertises_and_forwards_only_work_result(monkeypatch) -> None:
    calls: list[tuple[str, str, str, dict[str, Any]]] = []

    async def fake_call(
        endpoint: str,
        authorization: str,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> str:
        calls.append((endpoint, authorization, tool_name, arguments))
        return '{"session_id":"synthetic","pending_approval":{"id":"preview"}}'

    monkeypatch.setattr(secretary_n8n, "_call_n8n", fake_call)
    profile = _staged_profile()
    server = secretary_n8n.create_staged_work_result_server(
        secretary_n8n.STAGED_WORK_RESULT_N8N_URL,
        "Bearer synthetic-not-a-secret",
        profile,
        expected_profile_fingerprint=profile.fingerprint,
    )

    tools = await server.list_tools()
    result = await server.call_tool(
        "secretary_stage_work_result",
        {
            "client_request_id": "c" * 32,
            "execution_id": "d" * 32,
            "data_class": "company",
        },
    )

    assert [tool.name for tool in tools] == ["secretary_stage_work_result"]
    annotations = tools[0].annotations
    assert annotations is not None
    assert annotations.readOnlyHint is False
    assert annotations.destructiveHint is False
    assert annotations.idempotentHint is False
    assert annotations.openWorldHint is False
    assert tools[0].inputSchema["additionalProperties"] is False
    assert _text_output(result).startswith('{"session_id":"synthetic"')
    assert calls == [
        (
            secretary_n8n.STAGED_WORK_RESULT_N8N_URL,
            "Bearer synthetic-not-a-secret",
            "secretary_stage_work_result",
            {
                "client_request_id": "c" * 32,
                "data_class": "company",
                "execution_id": "d" * 32,
            },
        )
    ]
    with pytest.raises(ToolError, match="Extra inputs are not permitted"):
        await server.call_tool(
            "secretary_stage_work_result",
            {
                "client_request_id": "e" * 32,
                "execution_id": "f" * 32,
                "data_class": "company",
                "approve": True,
            },
        )


def test_staged_server_rejects_wrong_scope_fingerprint_and_endpoint() -> None:
    staged = _staged_profile()
    read_only = SecretaryConnectionProfile(
        account_alias=staged.account_alias,
        profile_name=staged.profile_name,
        tunnel_id=staged.tunnel_id,
        app_id=staged.app_id,
        organization_id=staged.organization_id,
        workspace_id=staged.workspace_id,
        scope=SecretaryActivationScope.READ_ONLY,
    )

    with pytest.raises(ValueError, match="^secretary_connection_scope_invalid$"):
        secretary_n8n.create_staged_work_result_server(
            secretary_n8n.STAGED_WORK_RESULT_N8N_URL,
            "Bearer synthetic-not-a-secret",
            read_only,
            expected_profile_fingerprint=read_only.fingerprint,
        )
    with pytest.raises(ValueError, match="^secretary_connection_fingerprint_mismatch$"):
        secretary_n8n.create_staged_work_result_server(
            secretary_n8n.STAGED_WORK_RESULT_N8N_URL,
            "Bearer synthetic-not-a-secret",
            staged,
            expected_profile_fingerprint="0" * 64,
        )
    with pytest.raises(ValueError, match="^secretary_n8n_url_invalid$"):
        secretary_n8n.create_staged_work_result_server(
            secretary_n8n.DEFAULT_N8N_URL,
            "Bearer synthetic-not-a-secret",
            staged,
            expected_profile_fingerprint=staged.fingerprint,
        )


@pytest.mark.asyncio
async def test_context_server_exposes_only_preview_and_consume_through_n8n(monkeypatch) -> None:
    calls: list[tuple[str, str, str, dict[str, Any]]] = []

    async def fake_call(
        endpoint: str,
        authorization: str,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> str:
        calls.append((endpoint, authorization, tool_name, arguments))
        return '{"synthetic":true}'

    monkeypatch.setattr(secretary_n8n, "_call_n8n", fake_call)
    profile = _context_profile()
    server = secretary_n8n.create_context_exchange_server(
        secretary_n8n.CONTEXT_EXCHANGE_N8N_URL,
        "Bearer synthetic-not-a-secret",
        profile,
        expected_profile_fingerprint=profile.fingerprint,
    )

    tools = await server.list_tools()
    assert [tool.name for tool in tools] == [
        "secretary_stage_context_package",
        "secretary_consume_context_package",
    ]
    assert all(tool.inputSchema["additionalProperties"] is False for tool in tools)
    assert all(tool.annotations is not None for tool in tools)
    assert all(tool.annotations.readOnlyHint is False for tool in tools if tool.annotations)
    await server.call_tool(
        "secretary_stage_context_package",
        {
            "client_request_id": "1" * 32,
            "source_id": "todo:1",
            "purpose": "Synthetic bounded summary",
            "requested_fields": ["title"],
            "destination": "chatgpt",
            "caller_data_class": "public",
        },
    )
    await server.call_tool(
        "secretary_consume_context_package",
        {
            "client_request_id": "1" * 32,
            "expected_package_fingerprint": "2" * 64,
        },
    )

    assert [call[2] for call in calls] == [
        "secretary_stage_context_package",
        "secretary_consume_context_package",
    ]
    assert all(call[0] == secretary_n8n.CONTEXT_EXCHANGE_N8N_URL for call in calls)


def test_context_server_rejects_wrong_scope_and_endpoint() -> None:
    staged = _staged_profile()
    context = _context_profile()
    with pytest.raises(ValueError, match="^secretary_connection_scope_invalid$"):
        secretary_n8n.create_context_exchange_server(
            secretary_n8n.CONTEXT_EXCHANGE_N8N_URL,
            "Bearer synthetic-not-a-secret",
            staged,
            expected_profile_fingerprint=staged.fingerprint,
        )
    with pytest.raises(ValueError, match="^secretary_n8n_url_invalid$"):
        secretary_n8n.create_context_exchange_server(
            secretary_n8n.DEFAULT_N8N_URL,
            "Bearer synthetic-not-a-secret",
            context,
            expected_profile_fingerprint=context.fingerprint,
        )
