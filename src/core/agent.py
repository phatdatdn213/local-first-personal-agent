"""Agent ReAct loop."""

from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from typing import Any

from src.config.rules_loader import RulesLoader
from src.config.settings import Settings
from src.core.approval import (
    PendingAction,
    PolicyOutcome,
    RiskLevel,
    ToolExecutionPolicy,
)
from src.core.context import ContextBuilder
from src.core.execution import (
    ExecutionAuthorization,
    execution_arguments_fingerprint,
    execution_authorization,
)
from src.core.observability import (
    EventTimer,
    current_context,
    emit_event,
    operation_context,
)
from src.core.types import (
    AgentInteractionResult,
    AgentState,
    AgentStep,
    DataClassification,
    Message,
    Role,
    SessionMode,
    ToolCall,
    ToolResult,
)
from src.llm.factory import create_llm_provider
from src.llm.provider import LLMProvider
from src.llm.resilience import ProviderError
from src.memory.session import SessionMemory
from src.mcp.adapter import register_mcp_tools
from src.mcp.client import MCPClientManager
from src.skills.loader import SkillLoader
from src.tools.registry import (
    ToolRegistry,
    create_default_registry,
    create_mcp_manager,
    create_services,
)
from src.tools.base import Tool
from src.tools.validation import ToolArgumentValidationError


class Agent:
    APPROVAL_TTL = timedelta(minutes=5)

    def __init__(
        self,
        llm: LLMProvider,
        tools: ToolRegistry,
        memory: SessionMemory,
        context: ContextBuilder,
        settings: Settings,
        mcp_manager: MCPClientManager | None = None,
        execution_policy: ToolExecutionPolicy | None = None,
        runtime_gate: asyncio.Lock | None = None,
        owns_mcp_manager: bool | None = None,
        session_ref: str = "local",
    ) -> None:
        self._llm = llm
        self._tools = tools
        self._memory = memory
        self._context = context
        self._settings = settings
        self._mcp_manager = mcp_manager
        self._owns_mcp_manager = (
            mcp_manager is not None if owns_mcp_manager is None else owns_mcp_manager
        )
        self._execution_policy = execution_policy or ToolExecutionPolicy()
        self._state = AgentState()
        self._last_system_prompt = ""
        self._pending_actions: dict[str, PendingAction] = {}
        self._session_mode: SessionMode | None = None
        self._context_classification = DataClassification.LOCAL_ONLY
        self._origin = "interactive"
        self._run_lock = asyncio.Lock()
        self._runtime_gate = runtime_gate or asyncio.Lock()
        self._session_ref = session_ref
        self._run_id: str | None = None
        self._last_trace_id = ""
        self._run_tool_call_ids: set[str] = set()
        self._run_side_effect_reservations: set[str] = set()
        self._run_side_effect_executions: set[str] = set()

    async def _build_system_prompt(self, user_input: str) -> str:
        if self.session_mode == SessionMode.PUBLIC_RESEARCH:
            return await self._context.build_system_prompt(
                user_input,
                include_local_context=False,
            )
        return await self._context.build_system_prompt(user_input)

    def _get_messages_for_llm(self) -> list[Message]:
        system = Message(role=Role.SYSTEM, content=self._last_system_prompt)
        return [system, *self._memory.get_messages()]

    def _get_tool_schemas_for_llm(self) -> list[dict[str, Any]] | None:
        tools = self._tools.list_tools()
        if self.session_mode == SessionMode.PUBLIC_RESEARCH:
            tools = [
                tool for tool in tools if tool.output_classification == DataClassification.PUBLIC
            ]
        schemas = [tool.to_schema() for tool in tools]
        return schemas or None

    async def run(
        self,
        user_input: str,
        origin: str = "interactive",
        *,
        session_mode: SessionMode = SessionMode.LOCAL_ASSISTANT,
    ) -> str:
        return (
            await self.run_result(
                user_input,
                origin,
                session_mode=session_mode,
            )
        ).response

    async def run_result(
        self,
        user_input: str,
        origin: str = "interactive",
        *,
        session_mode: SessionMode = SessionMode.LOCAL_ASSISTANT,
    ) -> AgentInteractionResult:
        async with self._run_lock:
            async with self._runtime_gate:
                if not self._pending_actions:
                    self._run_id = uuid.uuid4().hex
                run_id = self._run_id or uuid.uuid4().hex
                self._run_id = run_id
                with operation_context(run_id=run_id, session_ref=self._session_ref) as trace:
                    emit_event(
                        "agent.run.start",
                        origin=origin,
                        requested_mode=(
                            session_mode.value
                            if isinstance(session_mode, SessionMode)
                            else "invalid"
                        ),
                    )
                    response = await self._start_run(user_input, origin, session_mode)
                    result = self._snapshot(response, trace.trace_id)
                    emit_event(
                        "agent.run.end",
                        finished=result.finished,
                        status="ok",
                    )
                    return result

    def _snapshot(self, response: str, trace_id: str) -> AgentInteractionResult:
        self._last_trace_id = trace_id
        return AgentInteractionResult(
            response=response,
            finished=self._state.finished,
            pending_approvals=tuple(deepcopy(self.pending_approvals)),
            run_id=self._run_id or "",
            trace_id=trace_id,
            session_mode=self.session_mode,
            effective_classification=self._context_classification,
        )

    async def _start_run(
        self,
        user_input: str,
        origin: str,
        session_mode: SessionMode,
    ) -> str:
        if self._pending_actions:
            return self._format_pending_actions(
                "Hãy phê duyệt hoặc từ chối các hành động đang chờ trước khi gửi yêu cầu mới."
            )
        self._state = AgentState()
        if not isinstance(session_mode, SessionMode):
            self._state.finished = True
            return "Session mode không hợp lệ; yêu cầu chưa được xử lý."
        if not isinstance(user_input, str):
            self._state.finished = True
            return "Yêu cầu phải là text."
        if len(user_input) > self._settings.agent_max_input_chars:
            self._state.finished = True
            return "Yêu cầu vượt quá giới hạn kích thước của phiên."
        if self._session_mode is None:
            self._session_mode = session_mode
            self._context_classification = session_mode.baseline_classification
        elif self._session_mode != session_mode:
            self._state.finished = True
            return (
                "Không thể đổi session mode trong cùng hội thoại. "
                "Hãy tạo phiên mới để chuyển giữa local assistant và public research."
            )
        if self.session_mode == SessionMode.LOCAL_ASSISTANT and not self._settings.llm_is_local:
            self._state.finished = True
            emit_event(
                "agent.input.remote_blocked",
                requested_mode=self.session_mode.value,
                status="rejected",
            )
            return (
                "Dữ liệu local-only không được gửi tới model remote. "
                "Hãy dùng Ollama local hoặc tạo phiên public research mới "
                "cho dữ liệu đã xác nhận là công khai."
            )
        self._memory.add_user(user_input)
        self._origin = origin
        self._reset_run_replay_guard()
        timer = EventTimer()
        emit_event("agent.context.start")
        try:
            self._last_system_prompt = await self._build_system_prompt(user_input)
        except Exception as error:
            emit_event(
                "agent.context.end",
                status="error",
                duration_ms=timer.elapsed_ms,
                error_type=type(error).__name__,
            )
            return self._finish_with_error(error)
        emit_event(
            "agent.context.end",
            status="ok",
            duration_ms=timer.elapsed_ms,
        )
        return await self._continue_run()

    async def _continue_run(self) -> str:
        while self._state.step_count < self._settings.agent_max_steps:
            if (
                not self._settings.llm_is_local
                and self._context_classification == DataClassification.LOCAL_ONLY
            ):
                emit_event(
                    "agent.context.remote_blocked",
                    requested_mode=self.session_mode.value,
                    status="rejected",
                )
                fallback = (
                    "Phiên đã nhận dữ liệu local-only và được dừng trước khi gọi model remote."
                )
                self._memory.add_assistant(fallback)
                self._state.finished = True
                return fallback
            self._state.step_count += 1
            messages = self._get_messages_for_llm()
            timer = EventTimer()
            emit_event("agent.llm.start", step=self._state.step_count)
            try:
                text, tool_calls = await self._llm.chat(
                    messages,
                    tools=self._get_tool_schemas_for_llm(),
                )
            except Exception as error:
                emit_event(
                    "agent.llm.end",
                    status="error",
                    step=self._state.step_count,
                    duration_ms=timer.elapsed_ms,
                    error_type=type(error).__name__,
                    attempt=getattr(error, "attempts", None),
                )
                return self._finish_with_error(error)
            emit_event(
                "agent.llm.end",
                status="ok",
                step=self._state.step_count,
                duration_ms=timer.elapsed_ms,
                count=len(tool_calls),
            )

            if tool_calls:
                if not self._tool_call_batch_is_bounded(tool_calls):
                    emit_event(
                        "agent.tool_batch.rejected",
                        status="rejected",
                        count=len(tool_calls),
                    )
                    fallback = (
                        "Model đề xuất quá nhiều hành động trong một lượt; chưa có tool nào chạy."
                    )
                    self._memory.add_assistant(fallback)
                    self._state.finished = True
                    return fallback
                if not self._reserve_tool_call_ids(tool_calls):
                    emit_event(
                        "agent.tool_batch.rejected",
                        status="rejected",
                        count=len(tool_calls),
                    )
                    fallback = (
                        "Model trả về định danh tool-call không hợp lệ hoặc bị lặp; "
                        "chưa có tool nào chạy."
                    )
                    self._memory.add_assistant(fallback)
                    self._state.finished = True
                    return fallback
                step = AgentStep(thought=text)
                self._state.steps.append(step)
                self._memory.add_assistant_tool_calls(text, tool_calls)

                for tc in tool_calls:
                    await self._handle_tool_call(tc)

                if self._pending_actions:
                    self._sync_pending_state()
                    return self._format_pending_actions()
                continue

            if text:
                self._memory.add_assistant(text)
                self._state.finished = True
                return text

        fallback = "Tôi đã hết số bước xử lý. Vui lòng thử lại với câu hỏi đơn giản hơn."
        self._memory.add_assistant(fallback)
        return fallback

    def _tool_call_batch_is_bounded(self, tool_calls: list[ToolCall]) -> bool:
        if len(tool_calls) > self._settings.agent_max_tool_calls_per_turn:
            return False
        try:
            total_bytes = sum(
                len(
                    json.dumps(
                        tool_call.arguments,
                        ensure_ascii=False,
                        allow_nan=False,
                        separators=(",", ":"),
                    ).encode("utf-8")
                )
                for tool_call in tool_calls
            )
        except (TypeError, ValueError):
            return False
        return total_bytes <= 64 * 1024

    def _reserve_tool_call_ids(self, tool_calls: list[ToolCall]) -> bool:
        if any(
            not isinstance(tool_call.id, str)
            or not 1 <= len(tool_call.id) <= 128
            or not isinstance(tool_call.name, str)
            or not 1 <= len(tool_call.name) <= 128
            or not isinstance(tool_call.arguments, dict)
            for tool_call in tool_calls
        ):
            return False
        call_ids = [tool_call.id for tool_call in tool_calls]
        if len(call_ids) != len(set(call_ids)):
            return False
        if any(call_id in self._run_tool_call_ids for call_id in call_ids):
            return False
        self._run_tool_call_ids.update(call_ids)
        return True

    def _side_effect_fingerprint(
        self,
        tool: Tool,
        arguments: dict[str, Any],
    ) -> str:
        guarded_arguments = tool.replay_guard_arguments(deepcopy(arguments))
        if not isinstance(guarded_arguments, dict):
            raise ValueError("Replay guard arguments phải là object.")
        canonical = json.dumps(
            {"tool": tool.name, "arguments": guarded_arguments},
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return hashlib.sha256(canonical).hexdigest()

    def _reset_run_replay_guard(self) -> None:
        self._run_tool_call_ids.clear()
        self._run_side_effect_reservations.clear()
        self._run_side_effect_executions.clear()

    def _finish_with_error(self, error: Exception) -> str:
        context = current_context()
        trace_id = context.trace_id if context else "unavailable"
        if isinstance(error, ProviderError):
            fallback = f"{error.safe_message} Trace: {trace_id}."
        else:
            fallback = f"Không thể hoàn tất yêu cầu do lỗi nội bộ. Trace: {trace_id}."
        self._memory.add_assistant(fallback)
        self._state.finished = True
        return fallback

    async def _handle_tool_call(self, tool_call: ToolCall) -> None:
        if tool_call.parse_error:
            self._record_tool_result(
                tool_call,
                ToolResult(success=False, output="", error=tool_call.parse_error),
            )
            return
        tool = self._tools.get(tool_call.name)
        if tool is None:
            self._record_tool_result(
                tool_call,
                ToolResult(
                    success=False,
                    output="",
                    error=f"Tool '{tool_call.name}' không tồn tại",
                ),
            )
            return

        try:
            validated_arguments = tool.validate_arguments(tool_call.arguments)
        except ToolArgumentValidationError:
            emit_event(
                "agent.tool.validation_rejected",
                tool=tool_call.name,
                status="rejected",
            )
            self._record_tool_result(
                tool_call,
                ToolResult(
                    success=False,
                    output="",
                    error="Tool arguments không hợp lệ theo schema.",
                ),
            )
            return
        tool_call = ToolCall(
            id=tool_call.id,
            name=tool_call.name,
            arguments=validated_arguments,
            parse_error=None,
        )
        try:
            decision = self._execution_policy.evaluate(
                tool,
                tool_call.arguments,
                context_classification=self._context_classification,
                origin=self._origin,
                session_mode=self.session_mode,
            )
        except Exception as error:
            emit_event(
                "agent.tool.policy_error",
                tool=tool_call.name,
                status="error",
                error_type=type(error).__name__,
            )
            self._record_tool_result(
                tool_call,
                ToolResult(
                    success=False,
                    output="",
                    error="Không thể đánh giá policy an toàn cho tool.",
                ),
            )
            return
        if decision.risk != RiskLevel.READ_ONLY:
            try:
                fingerprint = self._side_effect_fingerprint(
                    tool,
                    tool_call.arguments,
                )
            except (TypeError, ValueError):
                self._record_tool_result(
                    tool_call,
                    ToolResult(
                        success=False,
                        output="",
                        error="Không thể tạo replay receipt an toàn cho side effect.",
                    ),
                )
                return
            if fingerprint in self._run_side_effect_reservations:
                emit_event(
                    "agent.tool.replay_rejected",
                    tool=tool_call.name,
                    risk=decision.risk.value,
                    status="rejected",
                )
                self._record_tool_result(
                    tool_call,
                    ToolResult(
                        success=False,
                        output="",
                        error="Side effect trùng trong cùng run đã bị chặn.",
                    ),
                )
                return
            self._run_side_effect_reservations.add(fingerprint)
        emit_event(
            "agent.tool.policy",
            tool=tool_call.name,
            risk=decision.risk.value,
            outcome=decision.outcome.value,
        )
        if decision.outcome == PolicyOutcome.DENY:
            self._record_tool_result(
                tool_call,
                ToolResult(success=False, output="", error=decision.reason),
            )
            return
        if decision.outcome == PolicyOutcome.REQUIRE_APPROVAL:
            action = PendingAction.create(tool_call, decision, self._origin)
            self._pending_actions[action.id] = action
            emit_event(
                "agent.approval.requested",
                action_id=action.id,
                tool=tool_call.name,
                risk=action.risk.value,
            )
            return

        tool_result = await self._execute_tool(tool_call, risk=decision.risk)
        self._record_tool_result(tool_call, tool_result)

    async def _execute_tool(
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
                fingerprint = self._side_effect_fingerprint(
                    tool,
                    validated_arguments,
                )
                if (
                    fingerprint not in self._run_side_effect_reservations
                    or fingerprint in self._run_side_effect_executions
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
                # Consume before await. A timeout/error may occur after a tool
                # partially changed state, so this run must never retry it.
                self._run_side_effect_executions.add(fingerprint)
            async with asyncio.timeout(self._settings.tool_execution_timeout_seconds):
                with execution_authorization(authorization):
                    result = await tool.execute(**validated_arguments)
                if not isinstance(result, ToolResult):
                    raise TypeError("Tool phải trả về ToolResult.")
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
        if len(result.output) > self._settings.tool_result_max_chars:
            result.output = (
                result.output[: self._settings.tool_result_max_chars] + "\n[output truncated]"
            )
        if result.error and len(result.error) > self._settings.tool_result_max_chars:
            result.error = "Tool thực thi thất bại."
        if not isinstance(result.classification, DataClassification):
            result.classification = DataClassification.LOCAL_ONLY
        if (
            result.success
            and result.classification == DataClassification.PUBLIC
            and tool.output_classification != DataClassification.PUBLIC
        ):
            result.classification = tool.output_classification
        return result

    def _record_tool_result(self, tool_call: ToolCall, tool_result: ToolResult) -> None:
        result_output = tool_result.output if tool_result.success else (tool_result.error or "Lỗi")
        self._memory.add_tool_result(
            tool_call.id,
            tool_call.name,
            result_output,
        )
        self._state.steps.append(AgentStep(tool_call=tool_call, tool_result=tool_result))
        if tool_result.classification == DataClassification.LOCAL_ONLY:
            self._context_classification = DataClassification.LOCAL_ONLY

    def _sync_pending_state(self) -> None:
        self._state.pending_action_ids = list(self._pending_actions)

    def _format_pending_actions(self, prefix: str = "") -> str:
        lines = [prefix] if prefix else []
        lines.append("Cần phê duyệt trước khi thực thi:")
        for action in self._pending_actions.values():
            persistent = (
                f" persistent={action.persistent_scope}@rev{action.policy_revision}"
                if action.allow_always
                else ""
            )
            lines.append(
                f"- `{action.id}` — {action.tool_call.name} "
                f"[{action.risk.value}/{action.scope}{persistent}] "
                f"args={action.tool_call.arguments}"
            )
        if any(action.allow_always for action in self._pending_actions.values()):
            lines.append("Chọn: approve once, always allow (chỉ action đã opt-in), hoặc reject.")
        else:
            lines.append("Chọn: approve once hoặc reject.")
        return "\n".join(lines)

    def _is_expired(self, action: PendingAction) -> bool:
        created_at = datetime.fromisoformat(action.created_at)
        return datetime.now(timezone.utc) - created_at > self.APPROVAL_TTL

    async def approve(self, action_id: str, always_allow: bool = False) -> str:
        return (await self.approve_result(action_id, always_allow)).response

    async def approve_result(
        self,
        action_id: str,
        always_allow: bool = False,
    ) -> AgentInteractionResult:
        async with self._run_lock:
            async with self._runtime_gate:
                run_id = self._run_id or uuid.uuid4().hex
                self._run_id = run_id
                with operation_context(run_id=run_id, session_ref=self._session_ref) as trace:
                    response = await self._approve_unlocked(action_id, always_allow)
                    return self._snapshot(response, trace.trace_id)

    async def _approve_unlocked(self, action_id: str, always_allow: bool) -> str:
        action = self._pending_actions.get(action_id)
        if action is None:
            return "Approval không tồn tại hoặc đã được xử lý."
        tool = self._tools.get(action.tool_call.name)
        if tool is None:
            self._pending_actions.pop(action_id, None)
            self._record_tool_result(
                action.tool_call,
                ToolResult(success=False, output="", error="Tool không còn khả dụng."),
            )
            return await self._resume_after_resolution()
        if self._is_expired(action):
            self._pending_actions.pop(action_id, None)
            emit_event(
                "agent.approval.expired",
                action_id=action_id,
                tool=action.tool_call.name,
            )
            self._record_tool_result(
                action.tool_call,
                ToolResult(success=False, output="", error="Approval đã hết hạn."),
            )
            return await self._resume_after_resolution()

        try:
            decision = self._execution_policy.evaluate(
                tool,
                action.tool_call.arguments,
                context_classification=self._context_classification,
                origin=action.origin,
                session_mode=self.session_mode,
            )
        except Exception as error:
            self._pending_actions.pop(action_id, None)
            emit_event(
                "agent.approval.revalidation_failed",
                tool=action.tool_call.name,
                status="error",
                error_type=type(error).__name__,
            )
            self._record_tool_result(
                action.tool_call,
                ToolResult(
                    success=False,
                    output="",
                    error="Không thể xác nhận lại policy; action cũ bị hủy.",
                ),
            )
            return await self._resume_after_resolution()
        if decision.outcome == PolicyOutcome.DENY:
            self._pending_actions.pop(action_id, None)
            self._record_tool_result(
                action.tool_call,
                ToolResult(success=False, output="", error=decision.reason),
            )
            return await self._resume_after_resolution()

        if decision.risk != action.risk or decision.scope != action.scope:
            self._pending_actions.pop(action_id, None)
            self._record_tool_result(
                action.tool_call,
                ToolResult(
                    success=False,
                    output="",
                    error="Risk hoặc approval scope đã thay đổi; action cũ bị hủy.",
                ),
            )
            return await self._resume_after_resolution()

        if always_allow:
            persistent_unchanged = (
                action.allow_always
                and decision.allow_always
                and action.persistent_scope == decision.persistent_scope
                and action.policy_revision == decision.policy_revision
            )
            if not persistent_unchanged:
                return self._format_pending_actions(
                    "Tool/scope này không hỗ trợ always allow; hãy approve once hoặc reject."
                )

        # Consume before execute so the same action ID cannot be replayed.
        self._pending_actions.pop(action_id, None)
        emit_event(
            "agent.approval.resolved",
            action_id=action_id,
            tool=action.tool_call.name,
            outcome="approved",
            persistent=always_allow,
        )
        result = await self._execute_tool(
            action.tool_call,
            risk=decision.risk,
            authorization=ExecutionAuthorization(
                approval_id=action.id,
                risk=action.risk,
                origin=action.origin,
                tool_name=action.tool_call.name,
                session_mode=self.session_mode,
                context_classification=self._context_classification,
                arguments_fingerprint=execution_arguments_fingerprint(
                    action.tool_call.name,
                    action.tool_call.arguments,
                ),
            ),
        )
        if always_allow and result.success:
            try:
                if action.persistent_scope is None or action.policy_revision is None:
                    raise ValueError("Approval không có persistent scope/revision hợp lệ.")
                self._execution_policy.grant_always(
                    tool,
                    action.tool_call.arguments,
                    approved_scope=action.persistent_scope,
                    approved_revision=action.policy_revision,
                    origin=action.origin,
                )
            except Exception:
                emit_event(
                    "agent.approval.grant_persist_failed",
                    tool=action.tool_call.name,
                    status="error",
                )
                result.output += (
                    "\nAction đã thực thi, nhưng policy always allow không được lưu; "
                    "lần sau vẫn cần phê duyệt."
                )
            else:
                emit_event(
                    "agent.approval.grant_persisted",
                    tool=action.tool_call.name,
                    status="ok",
                )
        self._record_tool_result(action.tool_call, result)
        return await self._resume_after_resolution()

    async def reject(self, action_id: str) -> str:
        return (await self.reject_result(action_id)).response

    async def reject_result(self, action_id: str) -> AgentInteractionResult:
        async with self._run_lock:
            async with self._runtime_gate:
                run_id = self._run_id or uuid.uuid4().hex
                self._run_id = run_id
                with operation_context(run_id=run_id, session_ref=self._session_ref) as trace:
                    response = await self._reject_unlocked(action_id)
                    return self._snapshot(response, trace.trace_id)

    async def _reject_unlocked(self, action_id: str) -> str:
        action = self._pending_actions.pop(action_id, None)
        if action is None:
            return "Approval không tồn tại hoặc đã được xử lý."
        emit_event(
            "agent.approval.resolved",
            action_id=action_id,
            tool=action.tool_call.name,
            outcome="rejected",
        )
        self._record_tool_result(
            action.tool_call,
            ToolResult(
                success=False,
                output="",
                error="Người dùng đã từ chối hành động.",
            ),
        )
        return await self._resume_after_resolution()

    async def _resume_after_resolution(self) -> str:
        self._sync_pending_state()
        if self._pending_actions:
            return self._format_pending_actions()
        return await self._continue_run()

    @property
    def tools_registry(self) -> ToolRegistry:
        return self._tools

    async def close(self) -> None:
        async with self._run_lock:
            async with self._runtime_gate:
                self._pending_actions.clear()
                self._reset_run_replay_guard()
                if self._mcp_manager and self._owns_mcp_manager:
                    await self._mcp_manager.disconnect_all()

    def fork_session(self, session_ref: str) -> Agent:
        """Share runtime resources while isolating all conversation state."""

        return Agent(
            llm=self._llm,
            tools=self._tools,
            memory=SessionMemory(
                max_messages=self._settings.session_max_messages,
                max_chars=self._settings.session_max_chars,
            ),
            context=self._context,
            settings=self._settings,
            mcp_manager=self._mcp_manager,
            execution_policy=self._execution_policy,
            runtime_gate=self._runtime_gate,
            owns_mcp_manager=False,
            session_ref=session_ref,
        )

    @property
    def state(self) -> AgentState:
        return self._state

    async def clear_memory(self) -> None:
        async with self._run_lock:
            self._memory.clear()
            self._pending_actions.clear()
            self._context_classification = self.session_mode.baseline_classification
            self._reset_run_replay_guard()
            self._sync_pending_state()

    @property
    def session_mode(self) -> SessionMode:
        return self._session_mode or SessionMode.LOCAL_ASSISTANT

    @property
    def effective_classification(self) -> DataClassification:
        return self._context_classification

    @property
    def pending_approvals(self) -> list[dict[str, Any]]:
        return [action.to_public_dict() for action in self._pending_actions.values()]

    async def pending_approvals_snapshot(self) -> list[dict[str, Any]]:
        async with self._run_lock:
            return deepcopy(self.pending_approvals)

    @property
    def approval_grants(self) -> list[dict[str, str | int]]:
        return [
            {
                "tool": grant.tool_name,
                "scope": grant.scope,
                "risk": grant.risk,
                "origin": grant.origin,
                "policy_revision": grant.policy_revision,
            }
            for grant in self._execution_policy.list_grants()
        ]

    def revoke_approval_grant(self, tool_name: str, scope: str) -> bool:
        return self._execution_policy.revoke(tool_name, scope)

    @property
    def last_trace_id(self) -> str:
        return self._last_trace_id


async def create_agent(settings: Settings | None = None) -> Agent:
    settings = settings or Settings()
    store, profile_store, long_term = create_services(settings)

    llm = create_llm_provider(settings)
    tools = create_default_registry(settings, store, long_term, profile_store)

    mcp_manager = await create_mcp_manager(settings)
    if mcp_manager.tools:
        try:
            register_mcp_tools(tools, mcp_manager)
        except Exception:
            await mcp_manager.disconnect_all()
            raise

    memory = SessionMemory(
        max_messages=settings.session_max_messages,
        max_chars=settings.session_max_chars,
    )
    context = ContextBuilder(
        settings=settings,
        profile_store=profile_store,
        long_term=long_term,
        rules_loader=RulesLoader(settings.rules_dir),
        skill_loader=SkillLoader(settings.skills_dir),
    )

    return Agent(
        llm=llm,
        tools=tools,
        memory=memory,
        context=context,
        settings=settings,
        mcp_manager=mcp_manager,
        execution_policy=ToolExecutionPolicy(
            settings.approval_grants_path,
            remote_model=not settings.llm_is_local,
        ),
    )
