"""Focused contracts for Agent's per-run collaborators."""

from __future__ import annotations

from typing import Any

from src.core.approval import RiskLevel
from src.core.routing_runtime import RoutingRunState
from src.core.run_safety import RunSafetyGuard
from src.core.tool_routing import RoutingDecision
from src.core.types import AgentState, AgentStep, ToolCall, ToolResult
from src.tools.base import Tool


class ReplayNormalizedTool(Tool):
    name = "replay_normalized"
    description = "Exercise replay receipt normalization"
    parameters = {
        "type": "object",
        "properties": {
            "notify": {
                "type": "boolean",
                "default": False,
            }
        },
        "required": [],
    }
    risk_level = RiskLevel.LOCAL_WRITE

    async def execute(self, **kwargs: Any) -> ToolResult:
        return ToolResult(success=True, output="ok")


def _completed_step(
    call_id: str,
    tool_name: str,
    *,
    success: bool,
    routing_eligible: bool = True,
) -> AgentStep:
    return AgentStep(
        tool_call=ToolCall(
            id=call_id,
            name=tool_name,
            arguments={"call_id": call_id},
        ),
        tool_result=ToolResult(success=success, output=call_id),
        routing_eligible=routing_eligible,
    )


def test_routing_run_state_observes_latest_cycle_and_all_safe_traces() -> None:
    state = AgentState(
        steps=[
            AgentStep(thought="first cycle"),
            _completed_step("old", "search_local_files", success=True),
            AgentStep(thought="second cycle"),
            _completed_step("current", "read_file", success=False),
            _completed_step(
                "ignored",
                "unadvertised",
                success=True,
                routing_eligible=False,
            ),
        ]
    )
    routing = RoutingRunState()
    routing.record_rejected_tool("save_memory")

    outcomes = routing.current_tool_outcomes(state)
    traces = routing.all_tool_traces(state)

    assert [(outcome.tool_name, outcome.success) for outcome in outcomes] == [("read_file", False)]
    assert [trace.tool_name for trace in traces] == [
        "search_local_files",
        "read_file",
    ]
    assert routing.completed_tool_names(state) == (
        "search_local_files",
        "save_memory",
    )

    old_call = state.steps[1].tool_call
    assert old_call is not None
    old_call.arguments["mutated"] = True
    assert traces[0].arguments == {"call_id": "old"}


def test_routing_run_state_scopes_corrections_and_rejections_to_one_run() -> None:
    routing = RoutingRunState()
    first = RoutingDecision(tool_names=("read_file",), source="intent")
    second = RoutingDecision(tool_names=("get_time",), source="intent")

    routing.begin("read it")
    routing.sync_decision(first)
    assert routing.request_correction(1) is True
    assert routing.request_correction(1) is False

    routing.sync_decision(first)
    assert routing.correction_count == 1
    routing.sync_decision(second)
    assert routing.correction_count == 0

    routing.record_rejected_tool("read_file")
    routing.begin("what time is it")
    assert routing.user_input == "what time is it"
    assert routing.completed_tool_names(AgentState()) == ()


def test_run_safety_bounds_batches_and_reserves_call_ids_once() -> None:
    safety = RunSafetyGuard(max_argument_bytes=16)
    call = ToolCall(id="call-1", name="echo", arguments={"x": "ok"})

    assert safety.batch_is_bounded([call], max_tool_calls_per_turn=1) is True
    assert safety.batch_is_bounded([call], max_tool_calls_per_turn=0) is False
    assert (
        safety.batch_is_bounded(
            [ToolCall(id="large", name="echo", arguments={"x": "x" * 32})],
            max_tool_calls_per_turn=1,
        )
        is False
    )
    assert safety.reserve_tool_call_ids([call]) is True
    assert safety.reserve_tool_call_ids([call]) is False

    safety.reset()
    assert safety.reserve_tool_call_ids([call]) is True


def test_run_safety_normalizes_and_consumes_side_effect_receipts_once() -> None:
    safety = RunSafetyGuard()
    tool = ReplayNormalizedTool()

    assert safety.reserve_side_effect(tool, {}) is True
    assert safety.reserve_side_effect(tool, {"notify": False}) is False
    assert safety.consume_side_effect(tool, {"notify": False}) is True
    assert safety.consume_side_effect(tool, {}) is False

    safety.reset()
    assert safety.reserve_side_effect(tool, {}) is True
    assert safety.consume_side_effect(tool, {}) is True


def test_run_safety_tracks_code_owned_read_budget() -> None:
    safety = RunSafetyGuard()

    assert safety.can_execute_code_owned_read(1) is True
    safety.record_code_owned_read()
    assert safety.can_execute_code_owned_read(1) is False

    safety.reset()
    assert safety.can_execute_code_owned_read(1) is True
