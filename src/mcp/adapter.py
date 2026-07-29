"""Adapter — wrap MCP tools thành Tool interface."""

from __future__ import annotations

import hashlib
from typing import Any

from src.core.approval import RiskLevel
from src.core.execution import current_execution_authorization
from src.core.types import DataClassification, SessionMode, ToolResult
from src.mcp.client import MCPClientManager, MCPToolInfo
from src.mcp.config import (
    BUILTIN_LOCAL_FILES_OPERATION,
    BUILTIN_LOCAL_FILES_PROFILE,
    BUILTIN_LOCAL_FILES_POLICY_REVISION,
    BUILTIN_LOCAL_FILES_TOOL,
    MCPPolicyBinding,
)
from src.tools.base import Tool

_SCOPE_COMPONENT_MAX_CHARS = 96


def _scope_component(value: str) -> str:
    """Render untrusted path labels without terminal/control injection."""

    rendered = "".join(
        character
        if character.isascii() and (character.isalnum() or character in "._-/ ")
        else f"%{ord(character):X};"
        for character in value
    )
    if len(rendered) <= _SCOPE_COMPONENT_MAX_CHARS:
        return rendered
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:10]
    visible_length = _SCOPE_COMPONENT_MAX_CHARS - len(digest) - 2
    prefix_length = visible_length // 2
    suffix_length = visible_length - prefix_length
    return f"{rendered[:prefix_length]}~{digest}~{rendered[-suffix_length:]}"


class MCPToolAdapter(Tool):
    def __init__(self, info: MCPToolInfo, manager: MCPClientManager) -> None:
        self._info = info
        self._manager = manager
        self.name = MCPClientManager.full_tool_name(info.server_name, info.name)
        self.description = f"[MCP:{info.server_name}] {info.description}"
        self.parameters = info.input_schema
        self.risk_level = RiskLevel.PRIVILEGED
        self.output_classification = DataClassification.LOCAL_ONLY
        # MCP stays external by default. Only a live, code-owned binding can
        # dynamically prove that this exact tool is local-only.
        self.external_data_transfer = True

    def _verified_binding(self) -> MCPPolicyBinding | None:
        verifier = getattr(self._manager, "verified_policy_binding", None)
        candidate = verifier(self._info) if callable(verifier) else None
        if not isinstance(candidate, MCPPolicyBinding):
            return None
        if (
            candidate != self._info.policy_binding
            or candidate.profile_id != BUILTIN_LOCAL_FILES_PROFILE
            or candidate.policy_revision != BUILTIN_LOCAL_FILES_POLICY_REVISION
            or candidate.operation != BUILTIN_LOCAL_FILES_OPERATION
            or candidate.config_fingerprint != self._info.config_fingerprint
            or self._info.name != BUILTIN_LOCAL_FILES_TOOL
        ):
            return None
        return candidate

    def sends_data_external(self, arguments: dict[str, Any]) -> bool:
        return self._verified_binding() is None

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        binding = self._verified_binding()
        if binding is None:
            return (
                f"{_scope_component(self._info.server_name)}:"
                f"{_scope_component(self._info.name)}:"
                f"{_scope_component(self._info.config_fingerprint)}"
            )

        target = (
            f"READ_FILE_ROOTS[{binding.read_root_index}]"
            f"({_scope_component(binding.read_root_name)})"
        )
        if binding.relative_subroot != ".":
            target += f"/{_scope_component(binding.relative_subroot)}"
        return (
            f"mcp:{binding.operation}@{target}:root_ref={binding.root_ref}:"
            f"policy={binding.profile_id}@rev{binding.policy_revision}:"
            f"config={binding.config_fingerprint}"
        )

    async def execute(self, **kwargs: Any) -> ToolResult:
        authorization = current_execution_authorization()
        if (
            authorization is None
            or authorization.risk != RiskLevel.PRIVILEGED
            or authorization.origin != "interactive"
            or not authorization.matches(self.name, kwargs)
            or authorization.session_mode != SessionMode.LOCAL_ASSISTANT
            or authorization.context_classification != DataClassification.LOCAL_ONLY
        ):
            return ToolResult(
                success=False,
                output="",
                error="Thiếu bằng chứng approval cho MCP.",
                classification=DataClassification.LOCAL_ONLY,
            )
        if self._info.policy_binding is not None and self._verified_binding() is None:
            return ToolResult(
                success=False,
                output="",
                error="MCP permission binding đã thay đổi; cần tạo approval mới.",
                classification=DataClassification.LOCAL_ONLY,
            )
        match = self._manager.get_connection_for_tool(self.name)
        if not match:
            return ToolResult(
                success=False,
                output="",
                error=f"MCP tool '{self.name}' không khả dụng",
                classification=DataClassification.LOCAL_ONLY,
            )
        conn, original_name = match
        try:
            output = await conn.call_tool(original_name, kwargs)
            if output.startswith("Lỗi MCP:"):
                return ToolResult(
                    success=False,
                    output="",
                    error=output,
                    classification=DataClassification.LOCAL_ONLY,
                )
            return ToolResult(
                success=True,
                output=output,
                classification=DataClassification.LOCAL_ONLY,
            )
        except Exception:
            return ToolResult(
                success=False,
                output="",
                error="MCP tool thực thi thất bại.",
                classification=DataClassification.LOCAL_ONLY,
            )


def register_mcp_tools(registry: Any, manager: MCPClientManager) -> int:
    count = 0
    for info in manager.tools:
        registry.register(MCPToolAdapter(info, manager))
        count += 1
    return count
