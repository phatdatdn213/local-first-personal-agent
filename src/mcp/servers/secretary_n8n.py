"""Read-only MCP facade that preserves schemas and annotations over n8n.

n8n 2.37's MCP Trigger omits MCP tool annotations from ``tools/list``.  This
facade keeps n8n in the execution path while advertising the exact, bounded
read-only contract required by ChatGPT and forwarding each call once.
"""

from __future__ import annotations

import json
import os
import re
from typing import Annotated, Any, Literal, Sequence

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import TextContent, ToolAnnotations
from pydantic import Field

from src.core.secretary_activation import (
    SecretaryActivationScope,
    SecretaryConnectionProfile,
)

N8N_URL_ENV = "SECRETARY_N8N_MCP_URL"
N8N_AUTH_ENV = "SECRETARY_N8N_MCP_AUTHORIZATION"
MODE_ENV = "SECRETARY_N8N_MODE"
DEFAULT_N8N_URL = "http://127.0.0.1:5680/mcp/phase28-secretary-read"
STAGED_WORK_RESULT_N8N_URL = "http://127.0.0.1:5680/mcp/phase28-secretary-work-result"
CONTEXT_EXCHANGE_N8N_URL = "http://127.0.0.1:5680/mcp/phase29-context-exchange"
_N8N_URL = re.compile(
    r"^http://127\.0\.0\.1:(?P<port>\d{1,5})/mcp/"
    r"(?P<path>phase28-secretary-read|phase28-secretary-work-result|"
    r"phase29-context-exchange)$"
)
_READ_ONLY = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=False,
)
_STAGED_PROPOSAL = ToolAnnotations(
    readOnlyHint=False,
    destructiveHint=False,
    idempotentHint=False,
    openWorldHint=False,
)
DataClass = Literal["company", "personal", "public", "local_only"]


def _forbid_extra_arguments(server: FastMCP, tool_names: Sequence[str]) -> None:
    """Make advertised and runtime schemas reject undeclared MCP arguments."""

    for tool_name in tool_names:
        tool = server._tool_manager.get_tool(tool_name)
        if tool is None:
            raise RuntimeError("secretary_mcp_tool_registration_failed")
        tool.fn_metadata.arg_model.model_config["extra"] = "forbid"
        tool.fn_metadata.arg_model.model_rebuild(force=True)
        tool.parameters = tool.fn_metadata.arg_model.model_json_schema(by_alias=True)


def _validate_endpoint(value: str, *, expected_path: str) -> str:
    match = _N8N_URL.fullmatch(value)
    if (
        match is None
        or not 1 <= int(match.group("port")) <= 65_535
        or match.group("path") != expected_path
    ):
        raise ValueError("secretary_n8n_url_invalid")
    return value


def _validate_authorization(value: str) -> str:
    if not value.startswith("Bearer ") or len(value) <= len("Bearer ") or "\n" in value:
        raise ValueError("secretary_n8n_authorization_invalid")
    return value


async def _call_n8n(
    endpoint: str,
    authorization: str,
    tool_name: str,
    arguments: dict[str, Any],
) -> str:
    """Forward one call to n8n without fallback or retry."""

    try:
        async with streamablehttp_client(
            endpoint,
            headers={"Authorization": authorization},
            timeout=10,
            sse_read_timeout=10,
        ) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.call_tool(tool_name, arguments=arguments)
    except Exception as exc:
        raise ToolError("Không thể gọi n8n Secretary tool.") from exc

    if result.isError:
        raise ToolError("n8n Secretary tool trả về lỗi.")
    text = "\n".join(block.text for block in result.content or [] if isinstance(block, TextContent))
    if text:
        return text
    if result.structuredContent is not None:
        return json.dumps(result.structuredContent, ensure_ascii=False, separators=(",", ":"))
    raise ToolError("n8n Secretary tool không trả về dữ liệu.")


def create_server(endpoint: str, authorization: str) -> FastMCP:
    endpoint = _validate_endpoint(endpoint, expected_path="phase28-secretary-read")
    authorization = _validate_authorization(authorization)
    server = FastMCP(
        name="secretary-n8n-readonly",
        instructions=(
            "Exact bounded Secretary reads through n8n only. "
            "No mutation, approval, retry, fallback, or external-world authority."
        ),
    )

    @server.tool(
        description="Read the bounded canonical daily Secretary view through n8n.",
        annotations=_READ_ONLY,
        structured_output=False,
    )
    async def secretary_get_today(
        data_class: DataClass,
        date: Annotated[str | None, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")] = None,
        timezone: Annotated[str | None, Field(max_length=64)] = None,
    ) -> str:
        return await _call_n8n(
            endpoint,
            authorization,
            "secretary_get_today",
            {"data_class": data_class, "date": date, "timezone": timezone},
        )

    @server.tool(
        description="Search bounded canonical memory through n8n.",
        annotations=_READ_ONLY,
        structured_output=False,
    )
    async def secretary_search_memory(
        data_class: DataClass,
        query: Annotated[str, Field(min_length=1, max_length=500)],
        limit: Annotated[int | None, Field(ge=1, le=20)] = None,
    ) -> str:
        return await _call_n8n(
            endpoint,
            authorization,
            "secretary_search_memory",
            {"data_class": data_class, "query": query, "limit": limit},
        )

    @server.tool(
        description="Read one bounded canonical project context through n8n.",
        annotations=_READ_ONLY,
        structured_output=False,
    )
    async def secretary_get_project_context(
        data_class: DataClass,
        project_id: Annotated[int, Field(ge=1)],
        item_limit: Annotated[int | None, Field(ge=1, le=50)] = None,
    ) -> str:
        return await _call_n8n(
            endpoint,
            authorization,
            "secretary_get_project_context",
            {
                "data_class": data_class,
                "project_id": project_id,
                "item_limit": item_limit,
            },
        )

    @server.tool(
        description="Read bounded canonical todos through n8n.",
        annotations=_READ_ONLY,
        structured_output=False,
    )
    async def secretary_get_todos(
        data_class: DataClass,
        status: Literal["active", "completed", "archived", "all"] = "active",
        limit: Annotated[int, Field(ge=1, le=50)] = 20,
        offset: Annotated[int, Field(ge=0, le=10_000)] = 0,
    ) -> str:
        return await _call_n8n(
            endpoint,
            authorization,
            "secretary_get_todos",
            {
                "data_class": data_class,
                "status": status,
                "limit": limit,
                "offset": offset,
            },
        )

    @server.tool(
        description="Read one bounded canonical note through n8n.",
        annotations=_READ_ONLY,
        structured_output=False,
    )
    async def secretary_get_note(
        data_class: DataClass,
        slug: Annotated[str, Field(pattern=r"^[\w-]{1,120}$")],
    ) -> str:
        return await _call_n8n(
            endpoint,
            authorization,
            "secretary_get_note",
            {"data_class": data_class, "slug": slug},
        )

    @server.tool(
        description="Read bounded canonical recent work results through n8n.",
        annotations=_READ_ONLY,
        structured_output=False,
    )
    async def secretary_get_recent_work_results(
        data_class: DataClass,
        state: Literal["completed", "failed", "needs_review"] = "completed",
        limit: Annotated[int, Field(ge=1, le=20)] = 20,
        offset: Annotated[int, Field(ge=0, le=10_000)] = 0,
    ) -> str:
        return await _call_n8n(
            endpoint,
            authorization,
            "secretary_get_recent_work_results",
            {
                "data_class": data_class,
                "state": state,
                "limit": limit,
                "offset": offset,
            },
        )

    _forbid_extra_arguments(
        server,
        (
            "secretary_get_today",
            "secretary_search_memory",
            "secretary_get_project_context",
            "secretary_get_todos",
            "secretary_get_note",
            "secretary_get_recent_work_results",
        ),
    )
    return server


def create_staged_work_result_server(
    endpoint: str,
    authorization: str,
    profile: SecretaryConnectionProfile,
    *,
    expected_profile_fingerprint: object,
) -> FastMCP:
    """Expose one proposal tool after exact account/profile confirmation."""

    endpoint = _validate_endpoint(
        endpoint,
        expected_path="phase28-secretary-work-result",
    )
    authorization = _validate_authorization(authorization)
    if profile.scope is not SecretaryActivationScope.STAGED_WORK_RESULT:
        raise ValueError("secretary_connection_scope_invalid")
    profile.require_fingerprint(expected_profile_fingerprint)
    server = FastMCP(
        name="secretary-n8n-staged-work-result",
        instructions=(
            "Stage one bounded company work-result preview through n8n. "
            "No approval, canonical write, retry, fallback, or other proposal authority."
        ),
    )

    @server.tool(
        description=("Stage one company work result for a separate human preview and approval."),
        annotations=_STAGED_PROPOSAL,
        structured_output=False,
    )
    async def secretary_stage_work_result(
        client_request_id: Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")],
        execution_id: Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")],
        data_class: Literal["company"],
    ) -> str:
        return await _call_n8n(
            endpoint,
            authorization,
            "secretary_stage_work_result",
            {
                "client_request_id": client_request_id,
                "data_class": data_class,
                "execution_id": execution_id,
            },
        )

    _forbid_extra_arguments(server, ("secretary_stage_work_result",))
    return server


def create_context_exchange_server(
    endpoint: str,
    authorization: str,
    profile: SecretaryConnectionProfile,
    *,
    expected_profile_fingerprint: object,
) -> FastMCP:
    """Expose only preview and one-shot consume; approval remains Assistant-owned."""

    endpoint = _validate_endpoint(endpoint, expected_path="phase29-context-exchange")
    authorization = _validate_authorization(authorization)
    if profile.scope is not SecretaryActivationScope.CONTEXT_EXCHANGE:
        raise ValueError("secretary_connection_scope_invalid")
    profile.require_fingerprint(expected_profile_fingerprint)
    server = FastMCP(
        name="secretary-n8n-context-exchange",
        instructions=(
            "Backend-classified Context Package exchange through n8n. "
            "Caller labels are advisory. No approval, declassification, storage, retry, "
            "fallback, or arbitrary source authority."
        ),
    )

    @server.tool(
        description=(
            "Stage one bounded source for a separate human egress preview. "
            "This call does not send source content."
        ),
        annotations=_STAGED_PROPOSAL,
        structured_output=False,
    )
    async def secretary_stage_context_package(
        client_request_id: Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")],
        source_id: Annotated[
            str,
            Field(pattern=r"^(todo|project|note):[\w-]{1,120}$"),
        ],
        purpose: Annotated[str, Field(min_length=1, max_length=500)],
        requested_fields: Annotated[list[str], Field(min_length=1, max_length=8)],
        destination: Literal["chatgpt"],
        caller_data_class: DataClass | None = None,
    ) -> str:
        return await _call_n8n(
            endpoint,
            authorization,
            "secretary_stage_context_package",
            {
                "client_request_id": client_request_id,
                "source_id": source_id,
                "purpose": purpose,
                "requested_fields": requested_fields,
                "destination": destination,
                "caller_data_class": caller_data_class,
            },
        )

    @server.tool(
        description=(
            "Consume one exact backend receipt after separate screen approval. "
            "The receipt and package cannot be replayed or altered."
        ),
        annotations=_STAGED_PROPOSAL,
        structured_output=False,
    )
    async def secretary_consume_context_package(
        client_request_id: Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")],
        expected_package_fingerprint: Annotated[
            str,
            Field(pattern=r"^[0-9a-f]{64}$"),
        ],
    ) -> str:
        return await _call_n8n(
            endpoint,
            authorization,
            "secretary_consume_context_package",
            {
                "client_request_id": client_request_id,
                "expected_package_fingerprint": expected_package_fingerprint,
            },
        )

    _forbid_extra_arguments(
        server,
        (
            "secretary_stage_context_package",
            "secretary_consume_context_package",
        ),
    )
    return server


def _connection_profile_from_environment() -> SecretaryConnectionProfile:
    try:
        scope = SecretaryActivationScope(os.environ["SECRETARY_OPENAI_SCOPE"])
        return SecretaryConnectionProfile(
            account_alias=os.environ["SECRETARY_OPENAI_ACCOUNT_ALIAS"],
            profile_name=os.environ["SECRETARY_OPENAI_PROFILE_NAME"],
            tunnel_id=os.environ["SECRETARY_OPENAI_TUNNEL_ID"],
            app_id=os.environ["SECRETARY_OPENAI_APP_ID"],
            organization_id=os.environ["SECRETARY_OPENAI_ORGANIZATION_ID"],
            workspace_id=os.environ["SECRETARY_OPENAI_WORKSPACE_ID"],
            scope=scope,
        )
    except (KeyError, ValueError) as exc:
        raise ValueError("secretary_connection_environment_invalid") from exc


def main(argv: Sequence[str] | None = None) -> None:
    if argv:
        raise ValueError("secretary_n8n_does_not_accept_arguments")
    mode = os.environ.get(MODE_ENV, SecretaryActivationScope.READ_ONLY.value)
    authorization = os.environ.get(N8N_AUTH_ENV, "")
    if mode == SecretaryActivationScope.READ_ONLY.value:
        endpoint = os.environ.get(N8N_URL_ENV, DEFAULT_N8N_URL)
        create_server(endpoint, authorization).run(transport="stdio")
        return
    if mode == SecretaryActivationScope.STAGED_WORK_RESULT.value:
        endpoint = os.environ.get(N8N_URL_ENV, STAGED_WORK_RESULT_N8N_URL)
        profile = _connection_profile_from_environment()
        create_staged_work_result_server(
            endpoint,
            authorization,
            profile,
            expected_profile_fingerprint=os.environ.get("SECRETARY_OPENAI_PROFILE_FINGERPRINT"),
        ).run(transport="stdio")
        return
    if mode == SecretaryActivationScope.CONTEXT_EXCHANGE.value:
        endpoint = os.environ.get(N8N_URL_ENV, CONTEXT_EXCHANGE_N8N_URL)
        profile = _connection_profile_from_environment()
        create_context_exchange_server(
            endpoint,
            authorization,
            profile,
            expected_profile_fingerprint=os.environ.get("SECRETARY_OPENAI_PROFILE_FINGERPRINT"),
        ).run(transport="stdio")
        return
    raise ValueError("secretary_n8n_mode_invalid")


if __name__ == "__main__":
    main()
