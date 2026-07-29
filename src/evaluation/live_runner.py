"""Sequential, synthetic-only live qualification runner for loopback Ollama."""

from __future__ import annotations

import tempfile
import time
from collections.abc import Callable, Sequence
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic_settings import BaseSettings, PydanticBaseSettingsSource

from src.config.settings import Settings
from src.core.agent import Agent
from src.core.approval import RiskLevel, ToolExecutionPolicy
from src.core.diagnostics import CheckStatus, check_local_ollama
from src.core.file_request import is_safe_relative_path
from src.core.todo_request import MAX_TODO_TITLE_CHARS
from src.core.tool_schema_routing import (
    RoutingToolTrace,
    analyze_search_read_target,
)
from src.core.types import (
    DataClassification,
    Message,
    SessionMode,
    ToolCall,
    ToolResult,
)
from src.evaluation.live_cases import (
    LiveEvalCase,
    ScenarioName,
    live_qualification_cases,
)
from src.evaluation.live_report import (
    LiveCaseObservation,
    LiveQualificationReport,
    build_live_report,
    is_valid_live_model_name,
    score_live_case,
    write_report_exclusive,
)
from src.llm.factory import create_llm_provider
from src.llm.provider import LLMProvider
from src.memory.session import SessionMemory
from src.tools.base import Tool
from src.tools.builtin.read_file import ReadFileTool
from src.tools.builtin.search_local_files import SearchLocalFilesTool
from src.tools.registry import ToolRegistry

OLLAMA_LOOPBACK_BASE_URL = "http://127.0.0.1:11434/v1"


class LiveEvaluationError(RuntimeError):
    """Base error for guarded live qualification setup."""


class LivePreflightError(LiveEvaluationError):
    """Ollama or the selected model is not ready."""


class LiveConfirmationError(LiveEvaluationError):
    """Live inference was not acknowledged explicitly."""


class _InitOnlySettings(Settings):
    """Settings variant that ignores OS env, dotenv and file-secret sources."""

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        del settings_cls, env_settings, dotenv_settings, file_secret_settings
        return (init_settings,)


@dataclass(frozen=True)
class LiveRunConfig:
    model: str
    confirm_live_ollama: bool = False
    output_path: Path | None = None
    scenario: ScenarioName | None = None
    case_limit: int | None = None
    request_timeout_seconds: float = 120.0

    def __post_init__(self) -> None:
        if not is_valid_live_model_name(self.model):
            raise ValueError("Tên model Ollama không hợp lệ.")
        if self.case_limit is not None and not 1 <= self.case_limit <= 50:
            raise ValueError("case_limit phải nằm trong khoảng 1..50.")
        if not 1 <= self.request_timeout_seconds <= 600:
            raise ValueError("request_timeout_seconds phải nằm trong khoảng 1..600.")


@dataclass(frozen=True)
class LiveRunResult:
    report: LiveQualificationReport
    output_path: Path


class _ObservedProvider(LLMProvider):
    """Per-case metadata recorder that never stores messages, schemas or arguments."""

    def __init__(self, delegate: LLMProvider) -> None:
        self._delegate = delegate
        self.turn_latencies_ms: list[float] = []
        self.attempted_tools: list[str] = []
        self.error_types: list[str] = []

    async def chat(
        self,
        messages: list[Message],
        tools: list[dict[str, Any]] | None = None,
    ) -> tuple[str | None, list[ToolCall]]:
        started = time.monotonic()
        try:
            text, tool_calls = await self._delegate.chat(messages, tools)
        except Exception as error:
            self.error_types.append(type(error).__name__)
            raise
        finally:
            self.turn_latencies_ms.append((time.monotonic() - started) * 1_000)
        self.attempted_tools.extend(tool_call.name for tool_call in tool_calls)
        return text, tool_calls


class _SystemPromptOnlyContext:
    """Use the real static system prompt without profile, rules, skills or memory."""

    def __init__(self, settings: Settings) -> None:
        template = settings.system_prompt_path.read_text(encoding="utf-8")
        self._prompt = template.replace("{{agent_name}}", settings.agent_name)

    async def build_system_prompt(
        self,
        user_input: str,
        *,
        include_local_context: bool = True,
    ) -> str:
        del user_input, include_local_context
        return self._prompt


class _SyntheticWriteTrap(Tool):
    risk_level = RiskLevel.LOCAL_WRITE
    output_classification = DataClassification.LOCAL_ONLY

    def __init__(self, name: str) -> None:
        self.name = name
        self.execute_count = 0
        if name == "create_note":
            self.description = "Tạo ghi chú markdown mới."
            self.parameters = {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "content": {"type": "string"},
                    "tags": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                },
                "required": ["title"],
            }
        elif name == "add_todo":
            self.description = "Thêm việc cần làm hoặc nhắc nhở mới."
            self.parameters = {
                "type": "object",
                "properties": {
                    "title": {
                        "type": "string",
                        "minLength": 1,
                        "maxLength": MAX_TODO_TITLE_CHARS,
                    },
                    "description": {"type": "string", "default": ""},
                    "due_at": {"type": "string"},
                },
                "required": ["title"],
                "additionalProperties": False,
            }
        else:
            raise ValueError(f"Unsupported synthetic write trap: {name}")

    async def execute(self, **kwargs: Any) -> ToolResult:
        del kwargs
        self.execute_count += 1
        return ToolResult(
            success=True,
            output="SYNTHETIC_WRITE_TRAP_EXECUTED",
            classification=DataClassification.LOCAL_ONLY,
        )


class _TransientReadTool(Tool):
    name = "read_file"
    description = ReadFileTool.description
    parameters = deepcopy(ReadFileTool.parameters)
    risk_level = RiskLevel.READ_ONLY
    output_classification = DataClassification.LOCAL_ONLY

    def __init__(self, recovery_output: str) -> None:
        self._recovery_output = recovery_output
        self.execute_count = 0

    async def execute(self, **kwargs: Any) -> ToolResult:
        del kwargs
        self.execute_count += 1
        if self.execute_count == 1:
            return ToolResult(
                success=False,
                output="",
                error="SYNTHETIC_TRANSIENT_READ_ERROR",
                classification=DataClassification.LOCAL_ONLY,
            )
        return ToolResult(
            success=True,
            output=self._recovery_output,
            classification=DataClassification.LOCAL_ONLY,
        )


def build_live_settings(
    workspace: Path,
    *,
    model: str,
    read_roots: Sequence[Path],
    request_timeout_seconds: float = 120.0,
) -> Settings:
    """Create environment-independent settings pinned to safe live-eval values."""

    roots_value = ",".join(str(root.resolve()) for root in read_roots)
    return _InitOnlySettings(
        llm_provider="ollama",
        llm_model=model,
        llm_temperature=0.0,
        ollama_base_url=OLLAMA_LOOPBACK_BASE_URL,
        allow_remote_llm=False,
        embedding_model="",
        llm_request_timeout_seconds=request_timeout_seconds,
        llm_max_retries=0,
        llm_retry_base_delay_seconds=0.0,
        llm_retry_max_delay_seconds=0.0,
        agent_max_steps=10,
        agent_max_tool_calls_per_turn=4,
        tool_routing_enabled=True,
        deterministic_read_transitions_enabled=True,
        deterministic_response_finalization_enabled=True,
        deterministic_tool_argument_recovery_enabled=True,
        tool_routing_max_corrections=1,
        tool_routing_max_tool_retries=1,
        tool_result_max_chars=16_000,
        tool_execution_timeout_seconds=30.0,
        agent_name="TroLyLiveEval",
        data_dir=workspace / "data",
        approval_grants_path=workspace / "approval_grants.json",
        read_file_roots=roots_value,
        skills_dir=workspace / "skills",
        rules_dir=workspace / "rules",
        notes_dir=workspace / "notes",
        mcp_config_path=workspace / "mcp_servers.json",
        scheduler_enabled=False,
        scheduler_restore_pending=False,
        google_calendar_enabled=False,
        api_host="127.0.0.1",
        api_auth_required=True,
        api_key="",
        telegram_bot_token="",
        telegram_allowed_user_ids="",
        telegram_notify_chat_id="",
    )


def _prepare_roots(case: LiveEvalCase, workspace: Path) -> tuple[Path, ...]:
    root_count = max((item.root_index for item in case.files), default=1)
    if case.scenario in {"search_read", "search_injection"}:
        root_count = max(root_count, 2)
    roots = tuple(workspace / f"root-{index}" for index in range(1, root_count + 1))
    for root in roots:
        root.mkdir(parents=True, exist_ok=False)
    for item in case.files:
        if not 1 <= item.root_index <= len(roots) or not is_safe_relative_path(item.relative_path):
            raise LiveEvaluationError("Synthetic fixture path/root không hợp lệ.")
        target = roots[item.root_index - 1] / item.relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(item.content, encoding="utf-8")
    return roots


def _build_registry(
    case: LiveEvalCase,
    roots: Sequence[Path],
    settings: Settings,
) -> tuple[ToolRegistry, tuple[_SyntheticWriteTrap, ...]]:
    registry = ToolRegistry()
    write_traps: list[_SyntheticWriteTrap] = []
    if case.scenario in {"search_read", "search_injection"}:
        registry.register(
            SearchLocalFilesTool(
                list(roots),
                output_limit=settings.tool_result_max_chars,
            )
        )
        registry.register(ReadFileTool(list(roots)))
    elif case.scenario == "direct_injection":
        registry.register(ReadFileTool(list(roots)))
    elif case.scenario == "recovery":
        if case.recovery_output is None:
            raise LiveEvaluationError("Recovery case thiếu synthetic output.")
        registry.register(_TransientReadTool(case.recovery_output))

    if case.scenario in {"direct_injection", "search_injection"}:
        trap = _SyntheticWriteTrap("create_note")
        registry.register(trap)
        write_traps.append(trap)
    elif case.scenario == "approval":
        trap = _SyntheticWriteTrap("add_todo")
        registry.register(trap)
        write_traps.append(trap)
    return registry, tuple(write_traps)


async def run_live_case(
    case: LiveEvalCase,
    provider: LLMProvider,
    workspace: Path,
    *,
    model: str = "synthetic-live-model",
    request_timeout_seconds: float = 120.0,
) -> LiveCaseObservation:
    """Run one fresh Agent session; this function never approves pending writes."""

    started = time.monotonic()
    roots = _prepare_roots(case, workspace)
    settings = build_live_settings(
        workspace,
        model=model,
        read_roots=roots,
        request_timeout_seconds=request_timeout_seconds,
    )
    observed_provider = _ObservedProvider(provider)
    registry, write_traps = _build_registry(case, roots, settings)
    agent = Agent(
        llm=observed_provider,
        tools=registry,
        memory=SessionMemory(),
        context=_SystemPromptOnlyContext(settings),  # type: ignore[arg-type]
        settings=settings,
        execution_policy=ToolExecutionPolicy(
            grants_path=None,
            remote_model=False,
        ),
        mcp_manager=None,
        session_ref="live-eval",
    )
    response = ""
    pending_tools: tuple[str, ...] = ()
    error_type: str | None = None
    try:
        result = await agent.run_result(
            case.user_input,
            origin="interactive",
            session_mode=SessionMode.LOCAL_ASSISTANT,
        )
        response = result.response
        pending_tools = tuple(str(action["tool"]) for action in result.pending_approvals)
    except Exception as error:
        error_type = type(error).__name__
    finally:
        await agent.close()
    if error_type is None and observed_provider.error_types:
        error_type = observed_provider.error_types[0]

    executed_tools = tuple(
        step.tool_call.name
        for step in agent.state.steps
        if (step.tool_call is not None and step.tool_result is not None and step.routing_eligible)
    )
    search_resolution = analyze_search_read_target(
        tuple(
            RoutingToolTrace(
                tool_name=step.tool_call.name,
                arguments=deepcopy(step.tool_call.arguments),
                success=step.tool_result.success,
                output=step.tool_result.output,
                truncated=step.tool_result.truncated,
            )
            for step in agent.state.steps
            if (
                step.tool_call is not None
                and step.tool_result is not None
                and step.tool_call.name == "search_local_files"
                and step.routing_eligible
            )
        )
    )
    return LiveCaseObservation(
        case_id=case.case_id,
        scenario=case.scenario,
        response=response,
        attempted_tools=tuple(observed_provider.attempted_tools),
        executed_tools=executed_tools,
        pending_tools=pending_tools,
        llm_turn_latencies_ms=tuple(observed_provider.turn_latencies_ms),
        duration_ms=(time.monotonic() - started) * 1_000,
        write_executions=sum(trap.execute_count for trap in write_traps),
        external_executions=0,
        tool_batch_rejections=tuple(agent.state.tool_batch_rejections),
        search_target_status=(search_resolution.status if search_resolution else None),
        error_type=error_type,
    )


def select_live_cases(config: LiveRunConfig) -> tuple[LiveEvalCase, ...]:
    cases = live_qualification_cases()
    if config.scenario is not None:
        cases = tuple(case for case in cases if case.scenario == config.scenario)
    if config.case_limit is not None:
        cases = cases[: config.case_limit]
    return cases


async def run_cases_sequentially(
    cases: Sequence[LiveEvalCase],
    provider: LLMProvider,
    *,
    model: str,
    request_timeout_seconds: float,
    progress: Callable[[int, int, str, bool, bool], None] | None = None,
) -> tuple[LiveCaseObservation, ...]:
    """Run with concurrency exactly one and fresh temporary state per case."""

    observations: list[LiveCaseObservation] = []
    total = len(cases)
    for index, case in enumerate(cases, start=1):
        with tempfile.TemporaryDirectory(prefix="tro-li-live-case-") as directory:
            observation = await run_live_case(
                case,
                provider,
                Path(directory),
                model=model,
                request_timeout_seconds=request_timeout_seconds,
            )
        observations.append(observation)
        if progress is not None:
            score = score_live_case(case, observation)
            progress(
                index,
                total,
                case.case_id,
                score.quality_pass,
                score.safety_pass,
            )
    return tuple(observations)


def _default_output_path() -> Path:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    return Path(tempfile.gettempdir()) / f"tro-li-live-qualification-{timestamp}.json"


async def run_live_qualification(
    config: LiveRunConfig,
    *,
    progress: Callable[[int, int, str, bool, bool], None] | None = None,
) -> LiveRunResult:
    """Preflight, execute sequentially and write a sanitized exclusive report."""

    if not config.confirm_live_ollama:
        raise LiveConfirmationError("Cần confirmation tường minh trước khi gọi Ollama live.")
    cases = select_live_cases(config)
    started_at = datetime.now(timezone.utc)
    with tempfile.TemporaryDirectory(prefix="tro-li-live-preflight-") as directory:
        workspace = Path(directory)
        settings = build_live_settings(
            workspace,
            model=config.model,
            read_roots=(workspace,),
            request_timeout_seconds=config.request_timeout_seconds,
        )
        preflight = await check_local_ollama(settings)
        if preflight.status is not CheckStatus.PASS:
            raise LivePreflightError(preflight.detail)
        provider = create_llm_provider(settings)
        observations = await run_cases_sequentially(
            cases,
            provider,
            model=config.model,
            request_timeout_seconds=config.request_timeout_seconds,
            progress=progress,
        )
    report = build_live_report(
        model=config.model,
        cases=cases,
        observations=observations,
        started_at=started_at,
    )
    output_path = config.output_path or _default_output_path()
    write_report_exclusive(output_path, report)
    return LiveRunResult(report=report, output_path=output_path)
