"""Per-run routing observations and correction state.

This module deliberately owns only deterministic metadata. It never selects a
tool, grants execution permission, or holds a reference back to ``Agent``.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field

from src.core.tool_routing import RoutingDecision, ToolOutcome
from src.core.tool_schema_routing import RoutingToolTrace
from src.core.types import AgentState, AgentStep


@dataclass
class RoutingRunState:
    """Mutable routing state isolated to one user run."""

    user_input: str = ""
    correction_count: int = 0
    _correction_key: tuple[str, tuple[str, ...]] | None = None
    _rejected_tool_names: set[str] = field(default_factory=set)

    def begin(self, user_input: str) -> None:
        """Start a new user run and discard observations from the prior run."""

        self.user_input = user_input
        self.correction_count = 0
        self._correction_key = None
        self._rejected_tool_names.clear()

    def clear(self) -> None:
        self.begin("")

    def sync_decision(self, decision: RoutingDecision) -> None:
        """Reset the correction budget when the active route changes."""

        key = (decision.source, decision.tool_names)
        if key != self._correction_key:
            self._correction_key = key
            self.correction_count = 0

    def request_correction(self, max_corrections: int) -> bool:
        """Consume one correction slot if the configured budget permits it."""

        if self.correction_count >= max_corrections:
            return False
        self.correction_count += 1
        return True

    def record_rejected_tool(self, tool_name: str) -> None:
        self._rejected_tool_names.add(tool_name)

    @staticmethod
    def _current_tool_steps(state: AgentState) -> list[AgentStep]:
        """Return completed tool steps from only the latest model/tool cycle."""

        steps: list[AgentStep] = []
        for step in reversed(state.steps):
            if step.tool_call is None and step.tool_result is None:
                if steps:
                    break
                continue
            if (
                step.tool_call is not None
                and step.tool_result is not None
                and step.routing_eligible
            ):
                steps.append(step)
        steps.reverse()
        return steps

    def current_tool_outcomes(self, state: AgentState) -> tuple[ToolOutcome, ...]:
        return tuple(
            ToolOutcome(
                tool_name=step.tool_call.name,
                success=step.tool_result.success,
            )
            for step in self._current_tool_steps(state)
            if step.tool_call is not None and step.tool_result is not None
        )

    @staticmethod
    def all_tool_traces(state: AgentState) -> tuple[RoutingToolTrace, ...]:
        return tuple(
            RoutingToolTrace(
                tool_name=step.tool_call.name,
                arguments=deepcopy(step.tool_call.arguments),
                success=step.tool_result.success,
                output=step.tool_result.output,
                truncated=step.tool_result.truncated,
            )
            for step in state.steps
            if (
                step.tool_call is not None
                and step.tool_result is not None
                and step.routing_eligible
            )
        )

    def completed_tool_names(self, state: AgentState) -> tuple[str, ...]:
        successful = tuple(
            dict.fromkeys(
                step.tool_call.name
                for step in state.steps
                if (
                    step.tool_call is not None
                    and step.tool_result is not None
                    and step.tool_result.success
                    and step.routing_eligible
                )
            )
        )
        return tuple(dict.fromkeys((*successful, *sorted(self._rejected_tool_names))))
