"""Core types for the agent framework."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Role(str, Enum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


class DataClassification(str, Enum):
    """Classification attached to data moving through the agent."""

    PUBLIC = "public"
    LOCAL_ONLY = "local_only"


class SessionMode(str, Enum):
    """Fixed trust boundary for one conversation session."""

    LOCAL_ASSISTANT = "local_assistant"
    PUBLIC_RESEARCH = "public_research"

    @property
    def baseline_classification(self) -> DataClassification:
        if self is SessionMode.PUBLIC_RESEARCH:
            return DataClassification.PUBLIC
        return DataClassification.LOCAL_ONLY


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]
    parse_error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        import json

        return {
            "id": self.id,
            "type": "function",
            "function": {
                "name": self.name,
                "arguments": json.dumps(self.arguments, ensure_ascii=False),
            },
        }


@dataclass
class Message:
    role: Role
    content: str | None
    tool_call_id: str | None = None
    name: str | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"role": self.role.value, "content": self.content}
        if self.tool_call_id:
            d["tool_call_id"] = self.tool_call_id
        if self.tool_calls:
            d["tool_calls"] = [tc.to_dict() for tc in self.tool_calls]
        return d


@dataclass
class ToolResult:
    success: bool
    output: str
    error: str | None = None
    classification: DataClassification = DataClassification.PUBLIC


@dataclass
class AgentStep:
    thought: str | None = None
    tool_call: ToolCall | None = None
    tool_result: ToolResult | None = None
    final_answer: str | None = None


@dataclass
class AgentState:
    messages: list[Message] = field(default_factory=list)
    steps: list[AgentStep] = field(default_factory=list)
    step_count: int = 0
    finished: bool = False
    pending_action_ids: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class AgentInteractionResult:
    """Immutable-enough response snapshot captured while the session is locked."""

    response: str
    finished: bool
    pending_approvals: tuple[dict[str, Any], ...]
    run_id: str
    trace_id: str
    session_mode: SessionMode
    effective_classification: DataClassification
