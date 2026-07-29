"""Validated tool execution with bounded output and replay receipts."""

from __future__ import annotations

import asyncio

from src.config.settings import Settings
from src.core.approval import RiskLevel
from src.core.execution import ExecutionAuthorization, execution_authorization
from src.core.observability import EventTimer, emit_event
from src.core.run_safety import RunSafetyGuard
from src.core.types import DataClassification, ToolCall, ToolResult
from src.tools.registry import ToolRegistry
from src.tools.validation import ToolArgumentValidationError


class ToolExecutor:
    """Execute one already-authorized tool call without owning orchestration."""

    def __init__(
        self,
        tools: ToolRegistry,
        settings: Settings,
        run_safety: RunSafetyGuard,
    ) -> None:
        self._tools = tools
        self._settings = settings
        self._run_safety = run_safety

    async def execute(
        self,
        tool_call: ToolCall,
        *,
        risk: RiskLevel,
        authorization: ExecutionAuthorization | None = None,
    ) -> ToolResult:
        tool = self._tools.get(tool_call.name)
        if tool is None:
            return ToolResult(success=False, output="", error="Tool không còn khả dụng.")
        timer = EventTimer()
        emit_event("agent.tool.start", tool=tool_call.name)
        try:
            validated_arguments = tool.validate_arguments(tool_call.arguments)
            if risk != RiskLevel.READ_ONLY:
                if not self._run_safety.consume_side_effect(
                    tool,
                    validated_arguments,
                ):
                    emit_event(
                        "agent.tool.replay_rejected",
                        tool=tool_call.name,
                        risk=risk.value,
                        status="rejected",
                    )
                    emit_event(
                        "agent.tool.end",
                        tool=tool_call.name,
                        status="rejected",
                        duration_ms=timer.elapsed_ms,
                    )
                    return ToolResult(
                        success=False,
                        output="",
                        error="Side effect không có receipt hợp lệ hoặc đã được xử lý.",
                    )
            async with asyncio.timeout(self._settings.tool_execution_timeout_seconds):
                with execution_authorization(authorization):
                    result = await tool.execute(**validated_arguments)
                if not isinstance(result, ToolResult):
                    raise TypeError("Tool phải trả về ToolResult.")
                if (
                    not isinstance(result.success, bool)
                    or not isinstance(result.output, str)
                    or (result.error is not None and not isinstance(result.error, str))
                    or not isinstance(result.truncated, bool)
                ):
                    raise TypeError("ToolResult không hợp lệ.")
        except ToolArgumentValidationError:
            result = ToolResult(
                success=False,
                output="",
                error="Tool arguments không hợp lệ theo schema.",
            )
            emit_event(
                "agent.tool.end",
                tool=tool_call.name,
                status="rejected",
                duration_ms=timer.elapsed_ms,
            )
        except Exception as error:
            result = ToolResult(
                success=False,
                output="",
                error="Tool thực thi thất bại.",
            )
            emit_event(
                "agent.tool.end",
                tool=tool_call.name,
                status="error",
                duration_ms=timer.elapsed_ms,
                error_type=type(error).__name__,
            )
            return result
        emit_event(
            "agent.tool.end",
            tool=tool_call.name,
            status="ok" if result.success else "failed",
            duration_ms=timer.elapsed_ms,
        )
        if result.success:
            if len(result.output) > self._settings.tool_result_max_chars:
                result.output = (
                    result.output[: self._settings.tool_result_max_chars] + "\n[output truncated]"
                )
                result.truncated = True
        elif result.error and len(result.error) > self._settings.tool_result_max_chars:
            result.error = "Tool thực thi thất bại."
            result.truncated = True
        if not isinstance(result.classification, DataClassification):
            result.classification = DataClassification.LOCAL_ONLY
        if (
            result.success
            and result.classification == DataClassification.PUBLIC
            and tool.output_classification != DataClassification.PUBLIC
        ):
            result.classification = tool.output_classification
        return result
