"""Agent ReAct loop."""

from __future__ import annotations

import asyncio
import uuid
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from typing import Any

from src.config.rules_loader import RulesLoader
from src.config.settings import Settings
from src.core.approval_finalization import (
    ApprovalContract,
    ApprovalResolution,
    finalize_approval,
    resolve_approval_contract,
)
from src.core.approval import (
    PendingAction,
    PolicyOutcome,
    RiskLevel,
    ToolExecutionPolicy,
)
from src.core.approval_presentation import format_approval_request
from src.core.agent_tool_selection import (
    eligible_tools_for_session,
    route_eligible_tools,
)
from src.core.context import ContextBuilder
from src.core.execution import (
    ExecutionAuthorization,
    execution_arguments_fingerprint,
)
from src.core.observability import (
    EventTimer,
    current_context,
    emit_event,
    operation_context,
)
from src.core.response_finalization import (
    ResponseFinalizationStatus,
    resolve_read_response_contract,
)
from src.core.routing_runtime import RoutingRunState
from src.core.run_safety import RunSafetyGuard
from src.core.tool_executor import ToolExecutor
from src.core.tool_routing import (
    DEFAULT_TOOL_ROUTES,
    RoutingDecision,
    ToolRouter,
)
from src.core.tool_schema_routing import (
    RoutingToolTrace,
    constrain_schema_bound_decision,
    materialize_routing_tool_call_bindings,
    resolve_read_file_arguments,
    specialize_tool_schema,
    tool_call_batch_matches_advertised_schemas,
)
from src.core.types import (
    AgentInteractionResult,
    AgentState,
    AgentStep,
    DataClassification,
    Message,
    Role,
    SessionMode,
    ToolBatchRejectionCode,
    ToolCall,
    ToolResult,
)
from src.core.write_proposal import resolve_exact_write_approval_proposal
from src.delegation import AgentConnectorRegistry
from src.delegation.gateway import DelegationGateway
from src.delegation.tool import build_delegation_routes, build_delegation_tools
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
    create_tailnet_chat_registry,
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
        tool_router: ToolRouter | None = None,
        delegation_gateway: DelegationGateway | None = None,
        owns_delegation_gateway: bool | None = None,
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
        self._tool_router = tool_router or ToolRouter()
        self._delegation_gateway = delegation_gateway
        self._owns_delegation_gateway = (
            delegation_gateway is not None
            if owns_delegation_gateway is None
            else owns_delegation_gateway
        )
        self._routing = RoutingRunState()
        self._run_id: str | None = None
        self._last_trace_id = ""
        self._run_safety = RunSafetyGuard()
        self._tool_executor = ToolExecutor(tools, settings, self._run_safety)
        self._approval_finalization_contracts: dict[str, ApprovalContract] = {}
        self._code_owned_approval_ids: set[str] = set()

    async def _build_system_prompt(self, user_input: str) -> str:
        if self.session_mode == SessionMode.PUBLIC_RESEARCH:
            return await self._context.build_system_prompt(
                user_input,
                include_local_context=False,
            )
        return await self._context.build_system_prompt(user_input)

    def _get_messages_for_llm(
        self,
        routing_decision: RoutingDecision | None = None,
    ) -> list[Message]:
        system_prompt = self._last_system_prompt
        if routing_decision is not None and routing_decision.model_instruction:
            system_prompt += (
                "\n\n## Runtime routing (code-owned)\n" + routing_decision.model_instruction
            )
            if self._routing.correction_count:
                system_prompt += (
                    "\nPhản hồi trước chưa thực hiện tool call bắt buộc. "
                    "Hãy gọi tool ngay ở lượt này; không trả lời bằng lời thay thế."
                )
        system = Message(role=Role.SYSTEM, content=system_prompt)
        return [system, *self._memory.get_messages()]

    def _get_eligible_tools_for_llm(self) -> list[Tool]:
        return eligible_tools_for_session(
            self._tools.list_tools(),
            session_mode=self.session_mode,
        )

    def _route_eligible_tools(
        self,
        eligible_tools: list[Tool],
    ) -> tuple[list[Tool], RoutingDecision]:
        return route_eligible_tools(
            eligible_tools,
            routing_enabled=self._settings.tool_routing_enabled,
            router=self._tool_router,
            routing=self._routing,
            state=self._state,
        )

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

    async def stage_mentor_todo_approvals(
        self,
        tool_calls: tuple[ToolCall, ...],
    ) -> AgentInteractionResult:
        """Stage a bounded add_todo batch without entering the model loop."""

        async with self._run_lock:
            async with self._runtime_gate:
                return self._stage_code_owned_approvals_unlocked(
                    tool_calls,
                    allowed_tool_names=frozenset({"add_todo"}),
                    maximum=8,
                    error_prefix="mentor_todo",
                )

    async def stage_project_approval(self, tool_call: ToolCall) -> AgentInteractionResult:
        """Stage exactly one dashboard-owned Project action without model use."""

        async with self._run_lock:
            async with self._runtime_gate:
                return self._stage_code_owned_approvals_unlocked(
                    (tool_call,),
                    allowed_tool_names=frozenset(
                        {
                            "create_project",
                            "update_project",
                            "change_project_status",
                            "change_project_data_class",
                            "create_project_milestone",
                            "change_project_milestone_status",
                            "link_todo_to_project",
                        }
                    ),
                    maximum=1,
                    error_prefix="project_action",
                )

    async def stage_activity_approval(self, tool_call: ToolCall) -> AgentInteractionResult:
        """Stage exactly one dashboard-owned Activity write without model use."""

        async with self._run_lock:
            async with self._runtime_gate:
                return self._stage_code_owned_approvals_unlocked(
                    (tool_call,),
                    allowed_tool_names=frozenset(
                        {
                            "record_focus_session",
                            "set_daily_focus_target",
                            "clear_daily_focus_target",
                        }
                    ),
                    maximum=1,
                    error_prefix="activity_action",
                )

    async def stage_inbox_approval(self, tool_call: ToolCall) -> AgentInteractionResult:
        """Stage exactly one dashboard-owned Local Inbox write without model use."""

        async with self._run_lock:
            async with self._runtime_gate:
                return self._stage_code_owned_approvals_unlocked(
                    (tool_call,),
                    allowed_tool_names=frozenset(
                        {
                            "capture_inbox_item",
                            "review_inbox_item",
                            "archive_inbox_item",
                            "convert_inbox_to_todo",
                            "convert_inbox_to_note",
                            "link_inbox_to_project",
                        }
                    ),
                    maximum=1,
                    error_prefix="inbox_action",
                )

    def _stage_code_owned_approvals_unlocked(
        self,
        tool_calls: tuple[ToolCall, ...],
        *,
        allowed_tool_names: frozenset[str],
        maximum: int,
        error_prefix: str,
    ) -> AgentInteractionResult:
        run_id = uuid.uuid4().hex
        self._run_id = run_id
        with operation_context(run_id=run_id, session_ref=self._session_ref) as trace:
            if self._pending_actions:
                raise ValueError("pending_approval_exists")
            if not 1 <= len(tool_calls) <= maximum:
                raise ValueError(f"{error_prefix}_batch_invalid")

            prepared: list[tuple[ToolCall, Tool, Any]] = []
            for tool_call in tool_calls:
                if (
                    not isinstance(tool_call, ToolCall)
                    or tool_call.name not in allowed_tool_names
                    or tool_call.parse_error is not None
                ):
                    raise ValueError(f"{error_prefix}_tool_invalid")
                tool = self._tools.get(tool_call.name)
                if tool is None:
                    raise ValueError(f"{error_prefix}_tool_unavailable")
                try:
                    arguments = tool.validate_arguments(tool_call.arguments)
                except ToolArgumentValidationError as error:
                    raise ValueError(f"{error_prefix}_arguments_invalid") from error
                decision = self._execution_policy.evaluate(
                    tool,
                    arguments,
                    context_classification=DataClassification.LOCAL_ONLY,
                    origin="interactive",
                    session_mode=SessionMode.LOCAL_ASSISTANT,
                )
                if (
                    decision.outcome is not PolicyOutcome.REQUIRE_APPROVAL
                    or decision.risk is not RiskLevel.LOCAL_WRITE
                ):
                    raise ValueError(f"{error_prefix}_policy_rejected")
                prepared.append(
                    (
                        ToolCall(
                            id=tool_call.id,
                            name=tool_call.name,
                            arguments=arguments,
                        ),
                        tool,
                        decision,
                    )
                )

            prepared_calls = [item[0] for item in prepared]
            self._run_safety.reset()
            if not self._run_safety.reserve_tool_call_ids(prepared_calls):
                raise ValueError(f"{error_prefix}_call_id_invalid")
            for prepared_call, tool, _decision in prepared:
                if not self._run_safety.reserve_side_effect(tool, prepared_call.arguments):
                    self._run_safety.reset()
                    raise ValueError(f"{error_prefix}_duplicate")

            self._state = AgentState()
            self._session_mode = SessionMode.LOCAL_ASSISTANT
            self._context_classification = DataClassification.LOCAL_ONLY
            self._origin = "interactive"
            actions = [
                PendingAction.create(prepared_call, decision, "interactive")
                for prepared_call, _tool, decision in prepared
            ]
            for action in actions:
                self._pending_actions[action.id] = action
                self._code_owned_approval_ids.add(action.id)
            self._sync_pending_state()
            emit_event(
                "agent.code_owned_approval.staged",
                tool=actions[0].tool_call.name if len(actions) == 1 else "bounded_batch",
                count=len(actions),
            )
            return self._snapshot(self._format_pending_actions(), trace.trace_id)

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
                "Hãy cho phép hoặc từ chối các hành động đang chờ trước khi gửi yêu cầu mới."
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
        self._routing.begin(user_input)
        self._memory.add_user(user_input)
        self._origin = origin
        self._run_safety.reset()
        self._approval_finalization_contracts.clear()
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

    def _request_routing_correction(self) -> bool:
        if not self._routing.request_correction(self._settings.tool_routing_max_corrections):
            return False
        emit_event(
            "agent.tool_routing.correction",
            status="degraded",
            step=self._state.step_count,
        )
        return True

    def _finish_routing_failure(self) -> str:
        fallback = (
            "Model không thực hiện tool call bắt buộc sau bước hiệu chỉnh; "
            "chưa có hành động mới được thực thi."
        )
        self._memory.add_assistant(fallback)
        self._state.finished = True
        return fallback

    async def _continue_run(self) -> str:
        while True:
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
            # ``agent_max_steps`` bounds LLM turns. A deterministic continuation
            # may use its own smaller budget, but it must never execute after no
            # LLM turn remains to consume the result and finish the response.
            if self._state.step_count >= self._settings.agent_max_steps:
                break
            try:
                eligible_tools = self._get_eligible_tools_for_llm()
                routed_tools, routing_decision = self._route_eligible_tools(eligible_tools)
                routing_traces = self._routing.all_tool_traces(self._state)
                routing_decision = constrain_schema_bound_decision(
                    routing_decision,
                    user_input=self._routing.user_input,
                    traces=routing_traces,
                    max_tool_retries=(self._settings.tool_routing_max_tool_retries),
                )
                selected_names = frozenset(routing_decision.tool_names)
                routed_tools = [tool for tool in eligible_tools if tool.name in selected_names]
                self._routing.sync_decision(routing_decision)
                routed_schemas = [
                    specialize_tool_schema(
                        tool.name,
                        tool.to_schema(),
                        routing_decision,
                        user_input=self._routing.user_input,
                        traces=routing_traces,
                    )
                    for tool in routed_tools
                ]
                tool_schemas: list[dict[str, Any]] | None = routed_schemas or None
                advertised_tool_names = frozenset(
                    schema["function"]["name"] for schema in (tool_schemas or [])
                )
                code_owned = await self._maybe_stage_deterministic_exact_write(
                    decision=routing_decision,
                    traces=routing_traces,
                    routed_tools=routed_tools,
                    tool_schemas=tool_schemas,
                )
                if not code_owned:
                    code_owned = await self._maybe_execute_deterministic_read_transition(
                        decision=routing_decision,
                        traces=routing_traces,
                        routed_tools=routed_tools,
                        tool_schemas=tool_schemas,
                    )
            except Exception as error:
                emit_event(
                    "agent.tool_routing.error",
                    status="error",
                    error_type=type(error).__name__,
                )
                return self._finish_with_error(error)
            if code_owned:
                if self._pending_actions:
                    self._sync_pending_state()
                    return self._format_pending_actions()
                finalized = self._maybe_finalize_read_response(routing_decision)
                if finalized is not None:
                    return finalized
                continue

            self._state.step_count += 1
            timer = EventTimer()
            emit_event("agent.llm.start", step=self._state.step_count)
            try:
                messages = self._get_messages_for_llm(routing_decision)
                text, tool_calls = await self._llm.chat(
                    messages,
                    tools=tool_schemas,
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
                if not self._run_safety.batch_is_bounded(
                    tool_calls,
                    max_tool_calls_per_turn=(self._settings.agent_max_tool_calls_per_turn),
                ):
                    self._record_tool_batch_rejection(
                        ToolBatchRejectionCode.BATCH_LIMIT,
                        count=len(tool_calls),
                    )
                    fallback = (
                        "Model đề xuất quá nhiều hành động trong một lượt; chưa có tool nào chạy."
                    )
                    self._memory.add_assistant(fallback)
                    self._state.finished = True
                    return fallback
                provider_tool_calls = tool_calls
                tool_calls = materialize_routing_tool_call_bindings(
                    tool_calls,
                    tool_schemas,
                    routing_decision,
                    user_input=self._routing.user_input,
                    traces=routing_traces,
                    recover_fully_bound_calls=(
                        self._settings.deterministic_tool_argument_recovery_enabled
                    ),
                )
                repaired_count = sum(
                    original.arguments != materialized.arguments
                    or (original.parse_error is not None and materialized.parse_error is None)
                    for original, materialized in zip(
                        provider_tool_calls,
                        tool_calls,
                        strict=True,
                    )
                )
                if repaired_count:
                    emit_event(
                        "agent.tool_routing.arguments_repaired",
                        status="ok",
                        count=repaired_count,
                        parse_recovered=sum(
                            original.parse_error is not None and materialized.parse_error is None
                            for original, materialized in zip(
                                provider_tool_calls,
                                tool_calls,
                                strict=True,
                            )
                        ),
                    )
                if not self._run_safety.batch_is_bounded(
                    tool_calls,
                    max_tool_calls_per_turn=(self._settings.agent_max_tool_calls_per_turn),
                ):
                    self._record_tool_batch_rejection(
                        ToolBatchRejectionCode.BATCH_LIMIT,
                        count=len(tool_calls),
                    )
                    fallback = (
                        "Model đề xuất quá nhiều hành động trong một lượt; chưa có tool nào chạy."
                    )
                    self._memory.add_assistant(fallback)
                    self._state.finished = True
                    return fallback
                if not self._run_safety.reserve_tool_call_ids(tool_calls):
                    self._record_tool_batch_rejection(
                        ToolBatchRejectionCode.INVALID_OR_DUPLICATE_ID,
                        count=len(tool_calls),
                    )
                    fallback = (
                        "Model trả về định danh tool-call không hợp lệ hoặc bị lặp; "
                        "chưa có tool nào chạy."
                    )
                    self._memory.add_assistant(fallback)
                    self._state.finished = True
                    return fallback
                violates_snapshot = any(
                    tool_call.name not in advertised_tool_names for tool_call in tool_calls
                ) or not tool_call_batch_matches_advertised_schemas(
                    tool_calls,
                    tool_schemas,
                )
                if violates_snapshot:
                    self._record_tool_batch_rejection(
                        ToolBatchRejectionCode.SCHEMA_SNAPSHOT,
                        count=len(tool_calls),
                    )
                    self._record_assistant_tool_calls(text, tool_calls)
                    for tool_call in tool_calls:
                        await self._handle_tool_call(
                            tool_call,
                            execution_allowed=False,
                        )
                    if routing_decision.requires_tool_call:
                        if self._request_routing_correction():
                            continue
                        return self._finish_routing_failure()
                    continue
                self._record_assistant_tool_calls(text, tool_calls)

                for tc in tool_calls:
                    await self._handle_tool_call(
                        tc,
                        routing_decision=routing_decision,
                        batch_size=len(tool_calls),
                    )

                if self._pending_actions:
                    self._sync_pending_state()
                    return self._format_pending_actions()
                finalized = self._maybe_finalize_read_response(routing_decision)
                if finalized is not None:
                    return finalized
                continue

            if routing_decision.requires_tool_call:
                if self._request_routing_correction():
                    continue
                return self._finish_routing_failure()

            if text:
                self._memory.add_assistant(text)
                self._state.finished = True
                return text

        fallback = "Tôi đã hết số bước xử lý. Vui lòng thử lại với câu hỏi đơn giản hơn."
        self._memory.add_assistant(fallback)
        self._state.finished = True
        return fallback

    def _maybe_finalize_read_response(
        self,
        decision: RoutingDecision,
    ) -> str | None:
        """Finish a narrow scalar-read contract without another model turn."""

        if (
            not self._settings.tool_routing_enabled
            or not self._settings.deterministic_response_finalization_enabled
            or self._pending_actions
        ):
            return None
        traces = self._routing.all_tool_traces(self._state)
        if not traces or traces[-1].tool_name != "read_file" or traces[-1].success is not True:
            # A failed read must remain eligible for the bounded retry route.
            return None

        result = resolve_read_response_contract(
            user_input=self._routing.user_input,
            decision=decision,
            traces=traces,
        )
        if result.status is ResponseFinalizationStatus.NOT_APPLICABLE:
            return None

        if result.status is ResponseFinalizationStatus.READY:
            response = result.value
            if response is None:
                raise RuntimeError("Deterministic response READY thiếu value.")
            event_status = "ok"
        else:
            responses = {
                ResponseFinalizationStatus.MISSING: (
                    "Không tìm thấy đúng trường được yêu cầu trong kết quả đọc; "
                    "không suy đoán giá trị."
                ),
                ResponseFinalizationStatus.AMBIGUOUS: (
                    "Kết quả đọc có nhiều giá trị phù hợp; không tự chọn giá trị."
                ),
                ResponseFinalizationStatus.TRUNCATED: (
                    "Kết quả đọc chưa đầy đủ nên không thể trả về giá trị an toàn."
                ),
                ResponseFinalizationStatus.INVALID: (
                    "Yêu cầu hoặc kết quả đọc không đáp ứng response contract an toàn."
                ),
            }
            response = responses.get(
                result.status,
                "Không thể hoàn tất response contract an toàn.",
            )
            event_status = "rejected"

        emit_event(
            "agent.response_finalization",
            status=event_status,
            outcome=result.status.value,
        )
        self._memory.add_assistant(response)
        self._state.finished = True
        return response

    def _record_assistant_tool_calls(
        self,
        text: str | None,
        tool_calls: list[ToolCall],
    ) -> None:
        """Record one complete model/code-owned tool-call cycle boundary."""

        self._state.steps.append(AgentStep(thought=text))
        self._memory.add_assistant_tool_calls(text, tool_calls)

    async def _maybe_stage_deterministic_exact_write(
        self,
        *,
        decision: RoutingDecision,
        traces: tuple[RoutingToolTrace, ...],
        routed_tools: list[Tool],
        tool_schemas: list[dict[str, Any]] | None,
    ) -> bool:
        """Stage one exact dashboard write through normal policy and approval."""

        if (
            not self._settings.tool_routing_enabled
            or not self._settings.deterministic_exact_write_approval_enabled
            or self._origin != "interactive"
            or self.session_mode is not SessionMode.LOCAL_ASSISTANT
        ):
            return False
        proposal = resolve_exact_write_approval_proposal(
            user_input=self._routing.user_input,
            decision=decision,
            traces=traces,
            tool_schemas=tool_schemas,
        )
        if proposal is None:
            return False
        if len(routed_tools) != 1 or routed_tools[0].name != proposal.tool_name:
            return False
        tool = routed_tools[0]
        arguments = proposal.arguments
        if (
            tool.risk_level is not RiskLevel.LOCAL_WRITE
            or tool.risk_for(arguments) is not RiskLevel.LOCAL_WRITE
            or tool.output_classification is not DataClassification.LOCAL_ONLY
            or tool.sends_data_external(arguments) is not False
        ):
            return False

        tool_call = ToolCall(
            id=f"route-write-{uuid.uuid4().hex}",
            name=proposal.tool_name,
            arguments=arguments,
        )
        if (
            not self._run_safety.batch_is_bounded(
                [tool_call],
                max_tool_calls_per_turn=(self._settings.agent_max_tool_calls_per_turn),
            )
            or not self._run_safety.reserve_tool_call_ids([tool_call])
            or not tool_call_batch_matches_advertised_schemas(
                [tool_call],
                tool_schemas,
            )
        ):
            raise RuntimeError("Deterministic write proposal không qua validation.")

        self._record_assistant_tool_calls(None, [tool_call])
        emit_event(
            "agent.tool_routing.code_owned_write",
            tool=tool_call.name,
            status="staged",
        )
        await self._handle_tool_call(
            tool_call,
            routing_decision=decision,
            batch_size=1,
        )
        emit_event(
            "agent.tool_routing.code_owned_write",
            tool=tool_call.name,
            status=("pending" if self._pending_actions else "completed"),
        )
        return True

    async def _maybe_execute_deterministic_read_transition(
        self,
        *,
        decision: RoutingDecision,
        traces: tuple[RoutingToolTrace, ...],
        routed_tools: list[Tool],
        tool_schemas: list[dict[str, Any]] | None,
    ) -> bool:
        """Execute only an exact, read-only continuation already owned by code."""

        if (
            not self._settings.tool_routing_enabled
            or not self._settings.deterministic_read_transitions_enabled
            or decision.source
            not in {
                "transition:search_then_read",
                "transition:retry_read",
            }
            or decision.tool_names != ("read_file",)
            or not decision.requires_tool_call
        ):
            return False
        arguments = resolve_read_file_arguments(
            decision,
            user_input=self._routing.user_input,
            traces=traces,
        )
        if arguments is None:
            return False
        if len(routed_tools) != 1 or routed_tools[0].name != "read_file":
            raise RuntimeError("Deterministic read transition thiếu đúng một read_file.")
        tool = routed_tools[0]
        if (
            tool.risk_level != RiskLevel.READ_ONLY
            or tool.risk_for(arguments) != RiskLevel.READ_ONLY
            or tool.sends_data_external(arguments) is not False
        ):
            return False
        max_code_owned_calls = 1 + self._settings.tool_routing_max_tool_retries
        if not self._run_safety.can_execute_code_owned_read(max_code_owned_calls):
            raise RuntimeError("Deterministic read transition vượt execution budget.")

        tool_call = ToolCall(
            id=f"route-read-{uuid.uuid4().hex}",
            name="read_file",
            arguments=arguments,
        )
        if (
            not self._run_safety.batch_is_bounded(
                [tool_call],
                max_tool_calls_per_turn=(self._settings.agent_max_tool_calls_per_turn),
            )
            or not self._run_safety.reserve_tool_call_ids([tool_call])
            or not tool_call_batch_matches_advertised_schemas(
                [tool_call],
                tool_schemas,
            )
        ):
            raise RuntimeError("Deterministic read transition không qua validation.")

        self._run_safety.record_code_owned_read()
        self._record_assistant_tool_calls(None, [tool_call])
        emit_event(
            "agent.tool_routing.code_owned_read",
            tool="read_file",
            status="started",
        )
        await self._handle_tool_call(tool_call)
        emit_event(
            "agent.tool_routing.code_owned_read",
            tool="read_file",
            status=("pending" if self._pending_actions else "completed"),
        )
        return True

    def _record_tool_batch_rejection(
        self,
        code: ToolBatchRejectionCode,
        *,
        count: int,
    ) -> None:
        self._state.tool_batch_rejections.append(code)
        emit_event(
            "agent.tool_batch.rejected",
            status="rejected",
            count=count,
        )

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

    async def _handle_tool_call(
        self,
        tool_call: ToolCall,
        *,
        execution_allowed: bool = True,
        routing_decision: RoutingDecision | None = None,
        batch_size: int = 0,
    ) -> None:
        if tool_call.parse_error:
            self._record_tool_result(
                tool_call,
                ToolResult(success=False, output="", error=tool_call.parse_error),
                routing_eligible=execution_allowed,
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
                routing_eligible=execution_allowed,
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
                routing_eligible=execution_allowed,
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
                routing_eligible=execution_allowed,
            )
            return
        if not execution_allowed:
            reason = (
                decision.reason
                if decision.outcome == PolicyOutcome.DENY
                else ("Toàn bộ batch bị từ chối vì có tool không khả dụng ở bước hiện tại.")
            )
            self._record_tool_result(
                tool_call,
                ToolResult(success=False, output="", error=reason),
                routing_eligible=False,
            )
            return
        if decision.risk != RiskLevel.READ_ONLY:
            try:
                receipt_reserved = self._run_safety.reserve_side_effect(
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
                    routing_eligible=execution_allowed,
                )
                return
            if not receipt_reserved:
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
                    routing_eligible=execution_allowed,
                )
                return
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
                routing_eligible=execution_allowed,
            )
            return
        if decision.outcome == PolicyOutcome.REQUIRE_APPROVAL:
            action = PendingAction.create(tool_call, decision, self._origin)
            self._pending_actions[action.id] = action
            if routing_decision is not None:
                contract = resolve_approval_contract(
                    user_input=self._routing.user_input,
                    decision=routing_decision,
                    tool_call=action.tool_call,
                    batch_size=batch_size,
                    policy_risk=action.risk,
                    declared_risk=tool.risk_level,
                    output_classification=tool.output_classification,
                    origin=action.origin,
                    session_mode=self.session_mode,
                )
                if contract is not None:
                    self._approval_finalization_contracts[action.id] = contract
            emit_event(
                "agent.approval.requested",
                action_id=action.id,
                tool=tool_call.name,
                risk=action.risk.value,
            )
            return

        tool_result = await self._tool_executor.execute(
            tool_call,
            risk=decision.risk,
        )
        self._record_tool_result(
            tool_call,
            tool_result,
            routing_eligible=execution_allowed,
        )

    def _record_tool_result(
        self,
        tool_call: ToolCall,
        tool_result: ToolResult,
        *,
        routing_eligible: bool = True,
    ) -> None:
        self._memory.add_tool_result(
            tool_call.id,
            tool_call.name,
            tool_result.to_model_content(tool_call.name),
        )
        self._state.steps.append(
            AgentStep(
                tool_call=tool_call,
                tool_result=tool_result,
                routing_eligible=routing_eligible,
            )
        )
        if tool_result.classification == DataClassification.LOCAL_ONLY:
            self._context_classification = DataClassification.LOCAL_ONLY

    def _record_approval_result(
        self,
        action: PendingAction,
        result: ToolResult,
    ) -> None:
        if action.id not in self._code_owned_approval_ids:
            self._record_tool_result(action.tool_call, result)
            return
        self._state.steps.append(
            AgentStep(
                tool_call=action.tool_call,
                tool_result=result,
            )
        )
        if result.classification == DataClassification.LOCAL_ONLY:
            self._context_classification = DataClassification.LOCAL_ONLY

    def _sync_pending_state(self) -> None:
        self._state.pending_action_ids = list(self._pending_actions)

    def _format_pending_actions(self, prefix: str = "") -> str:
        return format_approval_request(
            [
                (action.presentation, action.allow_always)
                for action in self._pending_actions.values()
            ],
            prefix=prefix,
        )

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
            return "Yêu cầu xác nhận không tồn tại hoặc đã được xử lý."
        tool = self._tools.get(action.tool_call.name)
        if tool is None:
            self._pending_actions.pop(action_id, None)
            result = ToolResult(
                success=False,
                output="",
                error="Chức năng cần dùng không còn khả dụng.",
            )
            self._record_approval_result(action, result)
            return await self._resume_after_resolution(
                action=action,
                result=result,
                resolution=ApprovalResolution.APPROVED,
            )
        if self._is_expired(action):
            self._pending_actions.pop(action_id, None)
            emit_event(
                "agent.approval.expired",
                action_id=action_id,
                tool=action.tool_call.name,
            )
            result = ToolResult(
                success=False,
                output="",
                error="Yêu cầu xác nhận đã hết hạn.",
            )
            self._record_approval_result(action, result)
            return await self._resume_after_resolution(
                action=action,
                result=result,
                resolution=ApprovalResolution.APPROVED,
            )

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
            result = ToolResult(
                success=False,
                output="",
                error="Không thể kiểm tra lại quy tắc an toàn; hành động đã bị hủy.",
            )
            self._record_approval_result(action, result)
            return await self._resume_after_resolution(
                action=action,
                result=result,
                resolution=ApprovalResolution.APPROVED,
            )
        if decision.outcome == PolicyOutcome.DENY:
            self._pending_actions.pop(action_id, None)
            result = ToolResult(
                success=False,
                output="",
                error=decision.reason,
            )
            self._record_approval_result(action, result)
            return await self._resume_after_resolution(
                action=action,
                result=result,
                resolution=ApprovalResolution.APPROVED,
            )

        if decision.risk != action.risk or decision.scope != action.scope:
            self._pending_actions.pop(action_id, None)
            result = ToolResult(
                success=False,
                output="",
                error="Mức tác động hoặc phạm vi đã thay đổi; hành động cũ bị hủy.",
            )
            self._record_approval_result(action, result)
            return await self._resume_after_resolution(
                action=action,
                result=result,
                resolution=ApprovalResolution.APPROVED,
            )

        if always_allow:
            persistent_unchanged = (
                action.allow_always
                and decision.allow_always
                and action.persistent_scope == decision.persistent_scope
                and action.policy_revision == decision.policy_revision
            )
            if not persistent_unchanged:
                return self._format_pending_actions(
                    "Không thể cấp quyền tự động lâu dài cho hành động này. "
                    "Hãy cho phép một lần hoặc từ chối."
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
        result = await self._tool_executor.execute(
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
                    raise ValueError("Yêu cầu xác nhận không có phạm vi lâu dài hợp lệ.")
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
                    "\nHành động đã được thực hiện, nhưng quyền tự động không được lưu; "
                    "lần sau bạn vẫn cần xác nhận."
                )
            else:
                emit_event(
                    "agent.approval.grant_persisted",
                    tool=action.tool_call.name,
                    status="ok",
                )
        self._record_approval_result(action, result)
        return await self._resume_after_resolution(
            action=action,
            result=result,
            resolution=ApprovalResolution.APPROVED,
        )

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
            return "Yêu cầu xác nhận không tồn tại hoặc đã được xử lý."
        emit_event(
            "agent.approval.resolved",
            action_id=action_id,
            tool=action.tool_call.name,
            outcome="rejected",
        )
        self._routing.record_rejected_tool(action.tool_call.name)
        result = ToolResult(
            success=False,
            output="",
            error="Người dùng đã từ chối hành động.",
        )
        self._record_approval_result(action, result)
        return await self._resume_after_resolution(
            action=action,
            result=result,
            resolution=ApprovalResolution.REJECTED,
        )

    async def _resume_after_resolution(
        self,
        *,
        action: PendingAction,
        result: ToolResult,
        resolution: ApprovalResolution,
    ) -> str:
        code_owned = action.id in self._code_owned_approval_ids
        self._code_owned_approval_ids.discard(action.id)
        contract = self._approval_finalization_contracts.pop(action.id, None)
        self._sync_pending_state()
        if self._pending_actions:
            return self._format_pending_actions()
        if code_owned:
            self._state.finished = True
            if resolution is ApprovalResolution.REJECTED:
                if action.tool_call.name in {
                    "create_project",
                    "update_project",
                    "change_project_status",
                    "change_project_data_class",
                    "create_project_milestone",
                    "change_project_milestone_status",
                    "link_todo_to_project",
                }:
                    response = "Đã từ chối thay đổi Project. Dữ liệu không bị thay đổi."
                elif action.tool_call.name in {
                    "capture_inbox_item",
                    "review_inbox_item",
                    "archive_inbox_item",
                    "convert_inbox_to_todo",
                    "convert_inbox_to_note",
                    "link_inbox_to_project",
                }:
                    response = "Đã từ chối thay đổi Local Inbox. Dữ liệu không bị thay đổi."
                else:
                    response = "Đã từ chối đề xuất Todo. Dữ liệu không bị thay đổi."
            elif result.success:
                response = result.output or "Đã tạo Todo sau khi được phê duyệt."
            else:
                response = result.error or "Không thể tạo Todo đã phê duyệt."
            emit_event(
                "agent.code_owned_approval.resolved",
                tool=action.tool_call.name,
                status=(
                    "rejected"
                    if resolution is ApprovalResolution.REJECTED
                    else ("ok" if result.success else "failed")
                ),
            )
            return response
        if self._settings.deterministic_approval_finalization_enabled and contract is not None:
            try:
                finalization = finalize_approval(
                    contract,
                    resolution=resolution,
                    result=result,
                )
            except (TypeError, ValueError) as error:
                emit_event(
                    "agent.approval_finalization",
                    tool=action.tool_call.name,
                    status="error",
                    error_type=type(error).__name__,
                )
            else:
                response = finalization.response
                event_status = (
                    "rejected"
                    if resolution is ApprovalResolution.REJECTED
                    else ("ok" if result.success else "failed")
                )
                emit_event(
                    "agent.approval_finalization",
                    tool=action.tool_call.name,
                    status=event_status,
                    outcome=resolution.value,
                )
                self._memory.add_assistant(response)
                self._state.finished = True
                return response
        return await self._continue_run()

    @property
    def tools_registry(self) -> ToolRegistry:
        return self._tools

    async def close(self) -> None:
        async with self._run_lock:
            async with self._runtime_gate:
                self._pending_actions.clear()
                self._run_safety.reset()
                self._routing.clear()
                self._approval_finalization_contracts.clear()
                self._code_owned_approval_ids.clear()
                close_failures = 0
                if self._mcp_manager and self._owns_mcp_manager:
                    try:
                        await self._mcp_manager.disconnect_all()
                    except Exception:
                        close_failures += 1
                if self._delegation_gateway and self._owns_delegation_gateway:
                    try:
                        await self._delegation_gateway.close()
                    except Exception:
                        close_failures += 1
                if close_failures:
                    raise RuntimeError(f"Không thể đóng an toàn {close_failures} runtime resource.")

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
            tool_router=self._tool_router,
            delegation_gateway=self._delegation_gateway,
            owns_delegation_gateway=False,
        )

    @property
    def state(self) -> AgentState:
        return self._state

    async def clear_memory(self) -> None:
        async with self._run_lock:
            self._memory.clear()
            self._pending_actions.clear()
            self._context_classification = self.session_mode.baseline_classification
            self._routing.clear()
            self._run_safety.reset()
            self._approval_finalization_contracts.clear()
            self._code_owned_approval_ids.clear()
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


async def create_agent(
    settings: Settings | None = None,
    *,
    connector_registry: AgentConnectorRegistry | None = None,
    tailnet_local_chat: bool = False,
) -> Agent:
    settings = settings or Settings()
    store, profile_store, long_term = create_services(settings)

    llm = create_llm_provider(settings)
    tools = (
        create_tailnet_chat_registry(settings, store)
        if tailnet_local_chat
        else create_default_registry(settings, store, long_term, profile_store)
    )

    mcp_manager = None if tailnet_local_chat else await create_mcp_manager(settings)
    if mcp_manager is not None and mcp_manager.tools:
        try:
            register_mcp_tools(tools, mcp_manager)
        except Exception:
            await mcp_manager.disconnect_all()
            raise

    delegation_gateway: DelegationGateway | None = None
    tool_router: ToolRouter | None = None
    try:
        if not tailnet_local_chat and connector_registry is not None:
            delegation_gateway = DelegationGateway(connector_registry)
            for delegation_tool in build_delegation_tools(delegation_gateway):
                tools.register(delegation_tool)
            tool_router = ToolRouter(
                routes=(
                    *DEFAULT_TOOL_ROUTES,
                    *build_delegation_routes(delegation_gateway),
                )
            )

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
            tailnet_local_chat=tailnet_local_chat,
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
                allow_persistent=not tailnet_local_chat,
            ),
            tool_router=tool_router,
            delegation_gateway=delegation_gateway,
        )
    except Exception:
        cleanup_failures = 0
        if delegation_gateway is not None:
            try:
                await delegation_gateway.close()
            except Exception:
                cleanup_failures += 1
        if mcp_manager is not None:
            try:
                await mcp_manager.disconnect_all()
            except Exception:
                cleanup_failures += 1
        if cleanup_failures:
            emit_event(
                "agent.connector_setup_cleanup",
                status="error",
                count=cleanup_failures,
            )
        raise
