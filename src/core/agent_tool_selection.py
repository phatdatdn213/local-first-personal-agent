"""Session-safe tool visibility and deterministic route narrowing for Agent."""

from __future__ import annotations

from dataclasses import replace

from src.core.approval import RiskLevel, tool_allows_session_mode
from src.core.routing_runtime import RoutingRunState
from src.core.tool_routing import (
    RoutingDecision,
    ToolRouter,
    without_completed_tools,
)
from src.core.types import AgentState, DataClassification, SessionMode
from src.tools.base import Tool


def eligible_tools_for_session(
    tools: list[Tool],
    *,
    session_mode: SessionMode,
) -> list[Tool]:
    """Filter model-visible tools at the session and data-egress boundary."""

    eligible = [
        tool
        for tool in tools
        if tool_allows_session_mode(tool, session_mode)
        and type(getattr(tool, "routing_fallback_enabled", None)) is bool
        and type(getattr(tool, "explicit_routing_only", None)) is bool
    ]
    if session_mode is SessionMode.PUBLIC_RESEARCH:
        return [
            tool for tool in eligible if tool.output_classification is DataClassification.PUBLIC
        ]
    return [
        tool
        for tool in eligible
        if tool.risk_level is not RiskLevel.EXTERNAL and tool.sends_data_external({}) is False
    ]


def route_eligible_tools(
    eligible_tools: list[Tool],
    *,
    routing_enabled: bool,
    router: ToolRouter,
    routing: RoutingRunState,
    state: AgentState,
) -> tuple[list[Tool], RoutingDecision]:
    """Narrow a pre-filtered tool list without granting execution authority."""

    if not routing_enabled:
        visible = [tool for tool in eligible_tools if tool.explicit_routing_only is False]
        decision = RoutingDecision(
            tool_names=tuple(tool.name for tool in visible),
            source="disabled",
        )
        return visible, decision

    decision = router.select(
        routing.user_input,
        [tool.name for tool in eligible_tools],
        outcomes=routing.current_tool_outcomes(state),
    )
    decision = without_completed_tools(
        decision,
        routing.completed_tool_names(state),
    )
    if decision.source == "fallback":
        fallback_names = frozenset(
            tool.name for tool in eligible_tools if tool.routing_fallback_enabled is True
        )
        selected_tool_names = tuple(
            tool_name for tool_name in decision.tool_names if tool_name in fallback_names
        )
        decision = replace(
            decision,
            tool_names=selected_tool_names,
            planned_tool_names=tuple(
                tool_name
                for tool_name in decision.planned_tool_names
                if tool_name in fallback_names
            ),
            requires_tool_call=(decision.requires_tool_call and bool(selected_tool_names)),
        )
    selected_names = frozenset(decision.tool_names)
    return (
        [tool for tool in eligible_tools if tool.name in selected_names],
        decision,
    )
