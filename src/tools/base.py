"""Tool base interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from copy import deepcopy
from typing import Any

from src.core.approval import RiskLevel
from src.core.types import DataClassification, SessionMode, ToolResult
from src.tools.validation import validate_tool_arguments


class Tool(ABC):
    name: str
    description: str
    parameters: dict[str, Any]
    risk_level = RiskLevel.UNKNOWN
    # New tools fail closed in public sessions until their output is reviewed.
    output_classification = DataClassification.LOCAL_ONLY
    external_data_transfer = False
    # Tools are available in both trust modes by default. A narrower, immutable
    # allowlist lets a tool opt into only the mode whose data-flow contract it
    # implements. Runtime validation treats malformed metadata as unavailable.
    allowed_session_modes: frozenset[SessionMode] = frozenset(
        {
            SessionMode.LOCAL_ASSISTANT,
            SessionMode.PUBLIC_RESEARCH,
        }
    )
    # Unmatched requests advertise only general-purpose tools. Specialized
    # tools can opt out while remaining available through an explicit/intent
    # route. This must be an exact bool at runtime.
    routing_fallback_enabled: bool = True
    # Some authority-bearing tools must disappear entirely when deterministic
    # routing is disabled; merely opting out of fallback is not sufficient in
    # that mode. This must also remain an exact bool.
    explicit_routing_only: bool = False
    # Persistent approval is deliberately opt-in. A tool must declare a
    # positive policy revision, a finite set of static scopes and return one of
    # those scopes from persistent_approval_scope().
    persistent_approval_revision: int | None = None
    persistent_approval_scopes: frozenset[str] = frozenset()

    @abstractmethod
    async def execute(self, **kwargs: Any) -> ToolResult: ...

    def risk_for(self, arguments: dict[str, Any]) -> RiskLevel:
        return self.risk_level

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        return "default"

    def persistent_approval_scope(self, arguments: dict[str, Any]) -> str | None:
        return None

    def replay_guard_arguments(self, arguments: dict[str, Any]) -> dict[str, Any]:
        """Normalize schema defaults used only for per-run replay detection."""

        normalized = deepcopy(arguments)
        properties = self.parameters.get("properties", {})
        if isinstance(properties, dict):
            for name, schema in properties.items():
                if (
                    isinstance(name, str)
                    and name not in normalized
                    and isinstance(schema, dict)
                    and "default" in schema
                ):
                    normalized[name] = deepcopy(schema["default"])
        return normalized

    def sends_data_external(self, arguments: dict[str, Any]) -> bool:
        return self.external_data_transfer

    def validate_arguments(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return validate_tool_arguments(self.parameters, arguments)

    def to_schema(self) -> dict[str, Any]:
        from src.llm.openai import OpenAIProvider

        parameters = deepcopy(self.parameters)
        parameters.setdefault("additionalProperties", False)
        return OpenAIProvider.build_tool_schema(self.name, self.description, parameters)
