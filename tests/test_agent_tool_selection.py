"""Unit tests for Agent tool visibility and route narrowing."""

from __future__ import annotations

from typing import Any

from src.core.agent_tool_selection import (
    eligible_tools_for_session,
    route_eligible_tools,
)
from src.core.approval import RiskLevel
from src.core.routing_runtime import RoutingRunState
from src.core.tool_routing import ToolRouter
from src.core.types import AgentState, DataClassification, SessionMode, ToolResult
from src.tools.base import Tool


class SelectionTool(Tool):
    description = "Synthetic selection tool"
    parameters = {
        "type": "object",
        "properties": {},
        "required": [],
        "additionalProperties": False,
    }

    def __init__(
        self,
        name: str,
        *,
        risk: RiskLevel = RiskLevel.READ_ONLY,
        classification: DataClassification = DataClassification.LOCAL_ONLY,
        fallback: bool = True,
        explicit_only: bool = False,
        external_transfer: bool = False,
    ) -> None:
        self.name = name
        self.risk_level = risk
        self.output_classification = classification
        self.routing_fallback_enabled = fallback
        self.explicit_routing_only = explicit_only
        self.external_data_transfer = external_transfer

    async def execute(self, **kwargs: Any) -> ToolResult:
        return ToolResult(success=True, output="ok")


def _empty_router() -> ToolRouter:
    return ToolRouter(
        routes=(),
        ambiguity_rules=(),
        transitions=(),
        precedence_rules=(),
    )


def test_session_filter_keeps_only_tools_safe_for_each_data_boundary() -> None:
    local = SelectionTool("local")
    public = SelectionTool(
        "public",
        risk=RiskLevel.EXTERNAL,
        classification=DataClassification.PUBLIC,
        external_transfer=True,
    )

    assert eligible_tools_for_session(
        [local, public],
        session_mode=SessionMode.LOCAL_ASSISTANT,
    ) == [local]
    assert eligible_tools_for_session(
        [local, public],
        session_mode=SessionMode.PUBLIC_RESEARCH,
    ) == [public]


def test_malformed_routing_metadata_fails_closed() -> None:
    malformed = SelectionTool("malformed")
    setattr(malformed, "routing_fallback_enabled", "yes")

    assert (
        eligible_tools_for_session(
            [malformed],
            session_mode=SessionMode.LOCAL_ASSISTANT,
        )
        == []
    )


def test_fallback_route_excludes_opted_out_tool() -> None:
    general = SelectionTool("general")
    opted_out = SelectionTool("opted_out", fallback=False)
    routing = RoutingRunState()
    routing.begin("ordinary unmatched request")

    tools, decision = route_eligible_tools(
        [general, opted_out],
        routing_enabled=True,
        router=_empty_router(),
        routing=routing,
        state=AgentState(),
    )

    assert tools == [general]
    assert decision.source == "fallback"
    assert decision.tool_names == ("general",)


def test_disabled_routing_hides_explicit_only_authority_tool() -> None:
    general = SelectionTool("general")
    authority = SelectionTool("authority", explicit_only=True)

    tools, decision = route_eligible_tools(
        [general, authority],
        routing_enabled=False,
        router=_empty_router(),
        routing=RoutingRunState(),
        state=AgentState(),
    )

    assert tools == [general]
    assert decision.source == "disabled"
    assert decision.tool_names == ("general",)
