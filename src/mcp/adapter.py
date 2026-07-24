"""Adapter — wrap MCP tools thành Tool interface."""

from __future__ import annotations

from typing import Any

from src.core.approval import RiskLevel
from src.core.execution import current_execution_authorization
from src.core.types import DataClassification, ToolResult
from src.mcp.client import MCPClientManager, MCPToolInfo
from src.tools.base import Tool


class MCPToolAdapter(Tool):
    def __init__(self, info: MCPToolInfo, manager: MCPClientManager) -> None:
        self._info = info
        self._manager = manager
        self.name = MCPClientManager.full_tool_name(info.server_name, info.name)
        self.description = f"[MCP:{info.server_name}] {info.description}"
        self.parameters = info.input_schema
        self.risk_level = RiskLevel.PRIVILEGED
        self.output_classification = DataClassification.LOCAL_ONLY
        self.external_data_transfer = True

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        return f"{self._info.server_name}:{self._info.name}:{self._info.config_fingerprint}"

    async def execute(self, **kwargs: Any) -> ToolResult:
        authorization = current_execution_authorization()
        if (
            authorization is None
            or authorization.risk != RiskLevel.PRIVILEGED
            or authorization.origin != "interactive"
        ):
            return ToolResult(
                success=False,
                output="",
                error="Thiếu bằng chứng approval cho MCP.",
            )
        match = self._manager.get_connection_for_tool(self.name)
        if not match:
            return ToolResult(
                success=False, output="", error=f"MCP tool '{self.name}' không khả dụng"
            )
        conn, original_name = match
        try:
            output = await conn.call_tool(original_name, kwargs)
            if output.startswith("Lỗi MCP:"):
                return ToolResult(success=False, output="", error=output)
            return ToolResult(success=True, output=output)
        except Exception:
            return ToolResult(success=False, output="", error="MCP tool thực thi thất bại.")


def register_mcp_tools(registry: Any, manager: MCPClientManager) -> int:
    count = 0
    for info in manager.tools:
        registry.register(MCPToolAdapter(info, manager))
        count += 1
    return count
