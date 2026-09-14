"""Read-only MCP facade that preserves schemas and annotations over n8n.

n8n 2.37's MCP Trigger omits MCP tool annotations from ``tools/list``.  This
facade keeps n8n in the execution path while advertising the exact, bounded
read-only contract required by ChatGPT and forwarding each call once.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Awaitable, Callable
from typing import Annotated, Any, Literal, Sequence

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import TextContent, ToolAnnotations
from pydantic import Field

from src.core.context_exchange import WorkResultV1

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
    r"phase29-context-exchange|personal-os-work-result)$"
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
        tool.fn_metadata.arg_model.model_config["hide_input_in_errors"] = True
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


def create_personal_os_result_server(
    endpoint: str,
    authorization: str,
    profile: SecretaryConnectionProfile,
    *,
    expected_profile_fingerprint: object,
) -> FastMCP:
    endpoint = _validate_endpoint(endpoint, expected_path="personal-os-work-result")
    authorization = _validate_authorization(authorization)
    if profile.scope is not SecretaryActivationScope.PERSONAL_OS_RESULT:
        raise ValueError("secretary_connection_scope_invalid")
    profile.require_fingerprint(expected_profile_fingerprint)

    async def forward(payload: WorkResultV1) -> str:
        raw = await _call_n8n(
            endpoint,
            authorization,
            "secretary_stage_personal_os_work_result",
            {"payload": payload.model_dump()},
        )
        # Fail closed on transport output drift; never forward raw note/error content.
        try:
            value = json.loads(raw)
            if (
                not isinstance(value, dict)
                or set(value) != {"state", "session_id", "action_id"}
                or value["state"] != "PREPARED"
                or not isinstance(value["session_id"], str)
                or not re.fullmatch(
                    r"remote-knowledge-session-[A-Za-z0-9_-]{24}", value["session_id"]
                )
                or not isinstance(value["action_id"], str)
                or not re.fullmatch(r"remote-knowledge-action-[0-9a-f]{32}", value["action_id"])
            ):
                raise ValueError
        except (ValueError, TypeError):
            raise ToolError("personal_os_transport_response_denied") from None
        return json.dumps(value, separators=(",", ":"))

    return _personal_os_result_catalog(forward, provisioning=False)


def _personal_os_result_catalog(
    handler: Callable[[WorkResultV1], Awaitable[str]], *, provisioning: bool
) -> FastMCP:
    """Share one tool contract across discovery and fully bound execution."""
    server = FastMCP(
        name="secretary-personal-os-result",
        instructions=(
            "Provisioning only. Tool discovery is available; every business call is denied."
            if provisioning
            else "Receive one ordinary T11 proposal. No approval, note reads, egress, retry or specialist execution."
        ),
    )

    @server.tool(annotations=_STAGED_PROPOSAL, structured_output=False)
    async def secretary_stage_personal_os_work_result(payload: WorkResultV1) -> str:
        """Create a pending Personal OS T11 proposal for local user review.

        Use when the user requests a proposal for an explicitly allowed note and
        section. This writes a pending approval and receipt, not the note itself.
        The user must review the exact diff and approve separately in the local
        Assistant before any note change. Requires the current source identity,
        version and read time supplied by an authorized local read; never guess
        these fields. Returns only PREPARED, session_id and action_id. Does not
        read or export note content, approve actions or run specialists. No retry.
        """
        return await handler(payload)

    _forbid_extra_arguments(server, ("secretary_stage_personal_os_work_result",))
    return server


def create_personal_os_provisioning_server() -> FastMCP:
    """Expose metadata without an app ID, credentials, stores or transport.

    Tunnel identity/access is configured on tunnel-client. This factory cannot
    promote itself to execution mode; restart with a fully bound profile later.
    """

    async def deny(payload: WorkResultV1) -> str:
        raise ToolError("personal_os_provisioning_execution_denied")

    return _personal_os_result_catalog(deny, provisioning=True)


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
    if mode == "personal_os_provisioning":
        create_personal_os_provisioning_server().run(transport="stdio")
        return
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
    if mode == SecretaryActivationScope.PERSONAL_OS_RESULT.value:
        profile = _connection_profile_from_environment()
        create_personal_os_result_server(
            os.environ.get(N8N_URL_ENV, "http://127.0.0.1:5678/mcp/personal-os-work-result"),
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
