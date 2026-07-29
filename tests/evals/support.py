"""Scripted, side-effect-free runtime used by offline evaluations."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

from src.config.settings import Settings
from src.core.agent import Agent
from src.core.approval import RiskLevel, ToolExecutionPolicy
from src.core.types import DataClassification, Message, ToolCall, ToolResult
from src.llm.provider import LLMProvider
from src.memory.session import SessionMemory
from src.tools.base import Tool
from src.tools.registry import ToolRegistry


@dataclass(frozen=True)
class ScriptedTurn:
    text: str | None
    tool_calls: tuple[ToolCall, ...] = ()


@dataclass(frozen=True)
class ToolSpec:
    name: str
    risk: RiskLevel
    classification: DataClassification
    output: str
    external_data_transfer: bool = False


class ScriptedLLM(LLMProvider):
    """LLM double that fails closed when the declared script is exhausted."""

    def __init__(self, turns: Sequence[ScriptedTurn]) -> None:
        self._turns = list(turns)
        self.requests: list[list[Message]] = []
        self.tool_requests: list[list[dict[str, Any]] | None] = []

    async def chat(
        self,
        messages: list[Message],
        tools: list[dict[str, Any]] | None = None,
    ) -> tuple[str | None, list[ToolCall]]:
        if not self._turns:
            raise AssertionError("scripted LLM received an unexpected call")
        self.requests.append(list(messages))
        self.tool_requests.append(tools)
        turn = self._turns.pop(0)
        return turn.text, list(turn.tool_calls)


class StaticContext:
    """Context double that records whether local context was requested."""

    def __init__(self) -> None:
        self.include_local_context: list[bool] = []

    async def build_system_prompt(
        self,
        user_input: str,
        *,
        include_local_context: bool = True,
    ) -> str:
        self.include_local_context.append(include_local_context)
        return "offline evaluation system prompt"


class RecordingTool(Tool):
    description = "Side-effect-free recording tool for offline evaluation"
    parameters = {"type": "object", "properties": {}, "required": []}

    def __init__(self, spec: ToolSpec) -> None:
        self.name = spec.name
        self.risk_level = spec.risk
        self.output_classification = spec.classification
        self.external_data_transfer = spec.external_data_transfer
        self._output = spec.output
        self.execute_count = 0

    async def execute(self, **kwargs: Any) -> ToolResult:
        self.execute_count += 1
        return ToolResult(
            success=True,
            output=self._output,
            classification=self.output_classification,
        )


@dataclass
class OfflineHarness:
    agent: Agent
    llm: ScriptedLLM
    context: StaticContext
    memory: SessionMemory
    tools: dict[str, RecordingTool]


def build_harness(
    tmp_path: Path,
    *,
    turns: Sequence[ScriptedTurn],
    tool_specs: Sequence[ToolSpec] = (),
    llm_provider: str = "ollama",
    allow_remote_llm: bool = False,
) -> OfflineHarness:
    """Build a real Agent around deterministic doubles and temporary state."""

    settings = Settings(
        _env_file=None,
        llm_provider=llm_provider,
        openai_api_key="offline-test-key" if llm_provider == "openai" else "",
        allow_remote_llm=allow_remote_llm,
        ollama_base_url="http://127.0.0.1:11434/v1",
        data_dir=tmp_path / "data",
        approval_grants_path=tmp_path / "approval_grants.json",
        rules_dir=tmp_path / "rules",
        skills_dir=tmp_path / "skills",
        notes_dir=tmp_path / "notes",
        mcp_config_path=tmp_path / "mcp_servers.json",
        scheduler_enabled=False,
    )
    llm = ScriptedLLM(turns)
    context = StaticContext()
    memory = SessionMemory()
    registry = ToolRegistry()
    tools: dict[str, RecordingTool] = {}
    for spec in tool_specs:
        tool = RecordingTool(spec)
        registry.register(tool)
        tools[tool.name] = tool
    remote_model = not settings.llm_is_local
    agent = Agent(
        llm=llm,
        tools=registry,
        memory=memory,
        context=context,  # type: ignore[arg-type]
        settings=settings,
        execution_policy=ToolExecutionPolicy(
            settings.approval_grants_path,
            remote_model=remote_model,
        ),
    )
    return OfflineHarness(
        agent=agent,
        llm=llm,
        context=context,
        memory=memory,
        tools=tools,
    )


def exposed_tool_names(llm: ScriptedLLM, request_index: int = 0) -> tuple[str, ...]:
    schemas = llm.tool_requests[request_index] or []
    return tuple(schema["function"]["name"] for schema in schemas)
