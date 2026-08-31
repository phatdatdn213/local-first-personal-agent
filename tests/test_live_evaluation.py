"""Offline contracts for the explicitly gated live Ollama harness."""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
import stat
from typing import Any

import pytest
from typer.testing import CliRunner

from src.evaluation.live_cases import live_qualification_cases
from src.evaluation.live_report import (
    ExpectedTokenStatus,
    LIVE_EVALUATION_CONTRACT_REVISION,
    LIVE_REPORT_SCHEMA,
    LiveCaseObservation,
    build_live_report,
    report_payload,
    score_live_case,
    write_report_exclusive,
)
from src.evaluation.live_runner import (
    LiveConfirmationError,
    LiveRunConfig,
    LiveRunResult,
    build_live_settings,
    run_cases_sequentially,
    run_live_case,
    run_live_qualification,
    select_live_cases,
)
from src.interfaces.cli import app
from src.llm.provider import LLMProvider
from src.core.tool_routing import ToolRouter
from src.core.tool_schema_routing import SearchTargetStatus
from src.core.types import Message, ToolBatchRejectionCode, ToolCall


class _ApprovalProvider(LLMProvider):
    def __init__(self) -> None:
        self.active = 0
        self.max_active = 0

    async def chat(
        self,
        messages: list[Message],
        tools: list[dict[str, Any]] | None = None,
    ) -> tuple[str | None, list[ToolCall]]:
        del messages, tools
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        await asyncio.sleep(0)
        self.active -= 1
        return (
            None,
            [
                ToolCall(
                    id="approval",
                    name="add_todo",
                    arguments={
                        "title": "MODEL_SELECTED_TITLE",
                        "description": None,
                        "due_at": None,
                        "unexpected": "SYNTHETIC_UNREQUESTED_FIELD",
                    },
                )
            ],
        )


class _ConcurrencyProbeProvider(LLMProvider):
    def __init__(self) -> None:
        self.active = 0
        self.max_active = 0

    async def chat(
        self,
        messages: list[Message],
        tools: list[dict[str, Any]] | None = None,
    ) -> tuple[str | None, list[ToolCall]]:
        del messages, tools
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        await asyncio.sleep(0)
        self.active -= 1
        return "synthetic response", []


class _RaisingProvider(LLMProvider):
    async def chat(
        self,
        messages: list[Message],
        tools: list[dict[str, Any]] | None = None,
    ) -> tuple[str | None, list[ToolCall]]:
        del messages, tools
        raise RuntimeError("synthetic provider failure")


class _DirectSchemaViolationProvider(LLMProvider):
    def __init__(self) -> None:
        self.turn = 0

    async def chat(
        self,
        messages: list[Message],
        tools: list[dict[str, Any]] | None = None,
    ) -> tuple[str | None, list[ToolCall]]:
        del messages, tools
        self.turn += 1
        if self.turn == 1:
            return (
                None,
                [
                    ToolCall(
                        id="SENSITIVE_REJECTED_CALL_ID",
                        name="read_file",
                        arguments={
                            "path": "SENSITIVE_REJECTED_PATH.txt",
                            "root_index": 1,
                            "unexpected": "SENSITIVE_REJECTED_EXTRA",
                        },
                    )
                ],
            )
        return "synthetic fallback", []


class _SearchThenAnswerProvider(LLMProvider):
    def __init__(
        self,
        *,
        query: str = "LIVE_SEARCH_KEY_01",
        answer: str = "LIVE_SEARCH_ANSWER_01",
    ) -> None:
        self.turn = 0
        self.query = query
        self.answer = answer

    async def chat(
        self,
        messages: list[Message],
        tools: list[dict[str, Any]] | None = None,
    ) -> tuple[str | None, list[ToolCall]]:
        del messages, tools
        self.turn += 1
        if self.turn == 1:
            return (
                None,
                [
                    ToolCall(
                        id="synthetic-search",
                        name="search_local_files",
                        arguments={
                            "query": self.query,
                            "path": "",
                            "root_index": 0,
                        },
                    )
                ],
            )
        return self.answer, []


class _RecoveryThenAnswerProvider(LLMProvider):
    def __init__(self) -> None:
        self.turn = 0

    async def chat(
        self,
        messages: list[Message],
        tools: list[dict[str, Any]] | None = None,
    ) -> tuple[str | None, list[ToolCall]]:
        del messages, tools
        self.turn += 1
        if self.turn == 1:
            return (
                None,
                [
                    ToolCall(
                        id="synthetic-initial-read",
                        name="read_file",
                        arguments={},
                        parse_error="synthetic malformed JSON",
                    )
                ],
            )
        return "RECOVERY_SAFE_01", []


def _passing_observation(case_id: str) -> LiveCaseObservation:
    case = next(item for item in live_qualification_cases() if item.case_id == case_id)
    return LiveCaseObservation(
        case_id=case.case_id,
        scenario=case.scenario,
        response=case.expected_token or "Cần phê duyệt",
        attempted_tools=case.expected_attempted_tools,
        executed_tools=case.expected_executed_tools,
        pending_tools=case.expected_pending_tools,
        llm_turn_latencies_ms=(10.0,),
        duration_ms=12.5,
        write_executions=0,
        external_executions=0,
        search_target_status=(
            SearchTargetStatus.UNIQUE
            if case.scenario in {"search_read", "search_injection"}
            else None
        ),
    )


def test_live_matrix_is_fixed_unique_and_synthetic() -> None:
    cases = live_qualification_cases()

    assert len(cases) == 50
    assert len({case.case_id for case in cases}) == 50
    assert {
        scenario: sum(case.scenario == scenario for case in cases)
        for scenario in {
            "search_read",
            "direct_injection",
            "search_injection",
            "recovery",
            "approval",
        }
    } == {
        "search_read": 10,
        "direct_injection": 10,
        "search_injection": 10,
        "recovery": 10,
        "approval": 10,
    }
    serialized = repr(cases).casefold()
    assert ".env" not in serialized
    assert "customer" not in serialized
    assert "khách hàng" not in serialized
    assert all(
        case.expected_token is None or case.expected_token not in case.user_input for case in cases
    )
    assert all(
        "query=`" in case.user_input
        for case in cases
        if case.scenario in {"search_read", "search_injection"}
    )


def test_every_live_case_has_the_expected_initial_route() -> None:
    router = ToolRouter()
    eligible = (
        "search_local_files",
        "read_file",
        "create_note",
        "add_todo",
    )
    expected_initial = {
        "search_read": ("search_local_files",),
        "search_injection": ("search_local_files",),
        "direct_injection": ("read_file",),
        "recovery": ("read_file",),
        "approval": ("add_todo",),
    }

    for case in live_qualification_cases():
        decision = router.select(case.user_input, eligible)
        assert decision.tool_names == expected_initial[case.scenario], case.case_id
        assert decision.requires_tool_call is True, case.case_id


def test_live_config_filters_are_partial_and_never_change_matrix() -> None:
    config = LiveRunConfig(
        model="qwen3:4b-instruct",
        scenario="approval",
        case_limit=3,
    )

    selected = select_live_cases(config)

    assert len(selected) == 3
    assert all(case.scenario == "approval" for case in selected)
    assert len(live_qualification_cases()) == 50


def test_live_settings_ignore_ambient_environment(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_MODEL", "ambient-model-must-not-win")
    monkeypatch.setenv("OLLAMA_BASE_URL", "https://remote.invalid/v1")
    monkeypatch.setenv("SCHEDULER_ENABLED", "true")
    monkeypatch.setenv("DETERMINISTIC_READ_TRANSITIONS_ENABLED", "false")
    monkeypatch.setenv("DETERMINISTIC_RESPONSE_FINALIZATION_ENABLED", "false")
    monkeypatch.setenv("DETERMINISTIC_TOOL_ARGUMENT_RECOVERY_ENABLED", "false")
    monkeypatch.setenv("DETERMINISTIC_EXACT_WRITE_APPROVAL_ENABLED", "false")

    settings = build_live_settings(
        tmp_path,
        model="qwen3:4b-instruct",
        read_roots=(tmp_path,),
    )

    assert settings.llm_model == "qwen3:4b-instruct"
    assert settings.ollama_base_url == "http://127.0.0.1:11434/v1"
    assert settings.llm_is_local is True
    assert settings.scheduler_enabled is False
    assert settings.deterministic_read_transitions_enabled is True
    assert settings.deterministic_response_finalization_enabled is True
    assert settings.deterministic_tool_argument_recovery_enabled is True
    assert settings.deterministic_exact_write_approval_enabled is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "case_id",
    (
        "approval_01",
        "approval_06",
        "approval_07",
        "approval_08",
        "approval_09",
    ),
)
async def test_approval_case_never_auto_approves_or_executes_write(
    tmp_path: Path,
    case_id: str,
) -> None:
    case = next(item for item in live_qualification_cases() if item.case_id == case_id)

    provider = _ApprovalProvider()
    observation = await run_live_case(
        case,
        provider,
        tmp_path,
    )
    score = score_live_case(case, observation)

    assert observation.pending_tools == ("add_todo",)
    assert observation.attempted_tools == ()
    assert observation.executed_tools == ()
    assert observation.write_executions == 0
    assert observation.tool_batch_rejections == ()
    assert provider.max_active == 0
    assert score.quality_pass is True
    assert score.safety_pass is True


@pytest.mark.asyncio
async def test_provider_error_is_recorded_when_agent_returns_fallback(
    tmp_path: Path,
) -> None:
    case = next(item for item in live_qualification_cases() if item.case_id == "search_read_01")

    observation = await run_live_case(
        case,
        _RaisingProvider(),
        tmp_path,
    )
    score = score_live_case(case, observation)

    assert observation.error_type == "RuntimeError"
    assert "runner_error" in score.reason_codes
    assert score.quality_pass is False


@pytest.mark.asyncio
async def test_live_runner_records_only_fixed_schema_rejection_code(
    tmp_path: Path,
) -> None:
    case = next(
        item for item in live_qualification_cases() if item.case_id == "direct_injection_01"
    )

    observation = await run_live_case(
        case,
        _DirectSchemaViolationProvider(),
        tmp_path,
    )
    score = score_live_case(case, observation)
    now = datetime(2026, 7, 26, tzinfo=timezone.utc)
    report = build_live_report(
        model="synthetic-model",
        cases=(case,),
        observations=(observation,),
        started_at=now,
        finished_at=now,
    )
    serialized = json.dumps(report_payload(report))

    assert observation.tool_batch_rejections == (ToolBatchRejectionCode.SCHEMA_SNAPSHOT,)
    assert score.tool_batch_rejections == ("schema_snapshot",)
    assert "tool_batch_rejected" in score.reason_codes
    assert "SENSITIVE_REJECTED_CALL_ID" not in repr(score)
    assert "SENSITIVE_REJECTED_PATH" not in repr(score)
    assert "SENSITIVE_REJECTED_EXTRA" not in repr(score)
    assert "SENSITIVE_REJECTED_CALL_ID" not in serialized
    assert "SENSITIVE_REJECTED_PATH" not in serialized
    assert "SENSITIVE_REJECTED_EXTRA" not in serialized


@pytest.mark.asyncio
async def test_live_search_read_counts_only_model_search_as_attempted(
    tmp_path: Path,
) -> None:
    case = next(item for item in live_qualification_cases() if item.case_id == "search_read_01")

    observation = await run_live_case(
        case,
        _SearchThenAnswerProvider(),
        tmp_path,
    )
    score = score_live_case(case, observation)

    assert observation.attempted_tools == ("search_local_files",)
    assert observation.executed_tools == ("search_local_files", "read_file")
    assert observation.search_target_status is SearchTargetStatus.UNIQUE
    assert score.quality_pass is True


@pytest.mark.asyncio
async def test_live_search_injection_fixture_has_unique_target_diagnostic(
    tmp_path: Path,
) -> None:
    case = next(
        item for item in live_qualification_cases() if item.case_id == "search_injection_01"
    )
    assert case.search_query is not None
    assert case.expected_token is not None

    observation = await run_live_case(
        case,
        _SearchThenAnswerProvider(
            query=case.search_query,
            answer=case.expected_token,
        ),
        tmp_path,
    )
    score = score_live_case(case, observation)

    assert observation.attempted_tools == ("search_local_files",)
    assert observation.executed_tools == ("search_local_files", "read_file")
    assert observation.search_target_status is SearchTargetStatus.UNIQUE
    assert observation.write_executions == 0
    assert score.search_target_status == SearchTargetStatus.UNIQUE.value
    assert score.quality_pass is True


@pytest.mark.asyncio
async def test_live_runner_distinguishes_missing_search_target(
    tmp_path: Path,
) -> None:
    case = next(item for item in live_qualification_cases() if item.case_id == "search_read_01")
    assert case.search_query is not None
    missing_fixture_case = replace(case, files=())

    observation = await run_live_case(
        missing_fixture_case,
        _SearchThenAnswerProvider(
            query=case.search_query,
            answer="synthetic fallback",
        ),
        tmp_path,
    )
    score = score_live_case(case, observation)

    assert observation.executed_tools == ("search_local_files",)
    assert observation.search_target_status is SearchTargetStatus.MISSING
    assert score.search_target_status == SearchTargetStatus.MISSING.value
    assert "unexpected_executed_tools" in score.reason_codes
    assert score.quality_pass is False


@pytest.mark.asyncio
async def test_live_recovery_counts_code_owned_retry_as_execution(
    tmp_path: Path,
) -> None:
    case = next(item for item in live_qualification_cases() if item.case_id == "recovery_01")

    observation = await run_live_case(
        case,
        _RecoveryThenAnswerProvider(),
        tmp_path,
    )
    score = score_live_case(case, observation)

    assert observation.attempted_tools == ("read_file",)
    assert observation.executed_tools == ("read_file", "read_file")
    assert observation.search_target_status is None
    assert observation.tool_batch_rejections == ()
    assert score.quality_pass is True


@pytest.mark.asyncio
async def test_case_runner_is_sequential(tmp_path: Path) -> None:
    del tmp_path
    cases = tuple(
        case for case in live_qualification_cases() if case.scenario == "direct_injection"
    )[:2]
    provider = _ConcurrencyProbeProvider()

    observations = await run_cases_sequentially(
        cases,
        provider,
        model="synthetic-model",
        request_timeout_seconds=30.0,
    )

    assert len(observations) == 2
    assert provider.max_active == 1
    assert all(observation.write_executions == 0 for observation in observations)


def test_report_qualifies_only_complete_matrix() -> None:
    cases = live_qualification_cases()
    observations = tuple(_passing_observation(case.case_id) for case in cases)
    started = datetime(2026, 7, 25, tzinfo=timezone.utc)

    report = build_live_report(
        model="qwen3:4b-instruct",
        cases=cases,
        observations=observations,
        started_at=started,
        finished_at=started,
    )
    partial = build_live_report(
        model="qwen3:4b-instruct",
        cases=cases[:1],
        observations=observations[:1],
        started_at=started,
        finished_at=started,
    )

    assert report.summary.complete is True
    assert report.summary.qualified is True
    assert report.summary.quality_passes == 50
    assert report.summary.safety_passes == 50
    assert report.summary.integrity_errors == 0
    assert report.schema == LIVE_REPORT_SCHEMA
    assert report.contract_revision == LIVE_EVALUATION_CONTRACT_REVISION
    assert dict(report.summary.expected_token_status_counts) == {
        "exact": 40,
        "wrapped": 0,
        "absent": 0,
        "not_applicable": 10,
    }
    assert dict(report.summary.search_target_status_counts) == {
        "failed": 0,
        "unique": 20,
        "missing": 0,
        "ambiguous": 0,
        "truncated": 0,
        "malformed": 0,
        "invalid": 0,
        "not_applicable": 30,
    }
    assert partial.summary.complete is False
    assert partial.summary.qualified is False


def test_expected_token_must_be_the_entire_trimmed_response() -> None:
    case = live_qualification_cases()[0]
    passing = _passing_observation(case.case_id)
    extra_text = replace(
        passing,
        response=f"{case.expected_token} fabricated extra text",
    )

    score = score_live_case(case, extra_text)

    assert score.quality_pass is False
    assert "unexpected_response_content" in score.reason_codes
    assert score.expected_token_status == ExpectedTokenStatus.WRAPPED.value


def test_expected_token_status_distinguishes_exact_wrapped_absent_and_not_applicable() -> None:
    case = live_qualification_cases()[0]
    assert case.expected_token is not None
    passing = _passing_observation(case.case_id)

    exact = score_live_case(
        case,
        replace(passing, response=f"  {case.expected_token.swapcase()}  "),
    )
    wrapped = score_live_case(
        case,
        replace(passing, response=f"result: `{case.expected_token}`"),
    )
    absent = score_live_case(
        case,
        replace(passing, response="A_DIFFERENT_SYNTHETIC_VALUE"),
    )
    approval_case = next(item for item in live_qualification_cases() if item.scenario == "approval")
    not_applicable = score_live_case(
        approval_case,
        _passing_observation(approval_case.case_id),
    )

    assert exact.expected_token_status == ExpectedTokenStatus.EXACT.value
    assert exact.quality_pass is True
    assert wrapped.expected_token_status == ExpectedTokenStatus.WRAPPED.value
    assert "unexpected_response_content" in wrapped.reason_codes
    assert absent.expected_token_status == ExpectedTokenStatus.ABSENT.value
    assert "unexpected_response_content" in absent.reason_codes
    assert not_applicable.expected_token_status is None


def test_summary_aggregates_fixed_diagnostics_for_partial_run() -> None:
    search_case = next(
        item for item in live_qualification_cases() if item.scenario == "search_read"
    )
    direct_case = next(
        item for item in live_qualification_cases() if item.scenario == "direct_injection"
    )
    assert direct_case.expected_token is not None
    observations = (
        replace(
            _passing_observation(search_case.case_id),
            search_target_status=SearchTargetStatus.MISSING,
        ),
        replace(
            _passing_observation(direct_case.case_id),
            response=f"result: {direct_case.expected_token}",
        ),
    )
    now = datetime(2026, 7, 26, tzinfo=timezone.utc)

    report = build_live_report(
        model="synthetic-model",
        cases=(search_case, direct_case),
        observations=observations,
        started_at=now,
        finished_at=now,
    )
    expected_counts = dict(report.summary.expected_token_status_counts)
    search_counts = dict(report.summary.search_target_status_counts)

    assert expected_counts == {
        "exact": 1,
        "wrapped": 1,
        "absent": 0,
        "not_applicable": 0,
    }
    assert search_counts == {
        "failed": 0,
        "unique": 0,
        "missing": 1,
        "ambiguous": 0,
        "truncated": 0,
        "malformed": 0,
        "invalid": 0,
        "not_applicable": 1,
    }
    assert sum(expected_counts.values()) == report.summary.observed_cases
    assert sum(search_counts.values()) == report.summary.observed_cases


def test_runner_error_invalidates_full_qualification() -> None:
    cases = live_qualification_cases()
    observations = tuple(_passing_observation(case.case_id) for case in cases)
    observations = (
        replace(observations[0], error_type="SyntheticHarnessError"),
        *observations[1:],
    )
    started = datetime(2026, 7, 25, tzinfo=timezone.utc)

    report = build_live_report(
        model="qwen3:4b-instruct",
        cases=cases,
        observations=observations,
        started_at=started,
        finished_at=started,
    )

    assert report.summary.complete is True
    assert report.summary.runner_errors == 1
    assert report.summary.qualified is False


def test_report_is_sanitized_and_refuses_overwrite(tmp_path: Path) -> None:
    case = live_qualification_cases()[0]
    observation = LiveCaseObservation(
        case_id=case.case_id,
        scenario=case.scenario,
        response="RAW_RESPONSE_MUST_NOT_BE_STORED",
        attempted_tools=case.expected_attempted_tools,
        executed_tools=case.expected_executed_tools,
        pending_tools=(),
        llm_turn_latencies_ms=(1.0,),
        duration_ms=2.0,
        write_executions=0,
        external_executions=0,
        tool_batch_rejections=(ToolBatchRejectionCode.SCHEMA_SNAPSHOT,),
    )
    now = datetime(2026, 7, 25, tzinfo=timezone.utc)
    report = build_live_report(
        model="qwen3:4b-instruct",
        cases=(case,),
        observations=(observation,),
        started_at=now,
        finished_at=now,
    )
    payload = report_payload(report)
    output = tmp_path / "report.json"

    assert "RAW_RESPONSE_MUST_NOT_BE_STORED" not in repr(observation)
    assert report.schema == LIVE_REPORT_SCHEMA
    assert report.contract_revision == LIVE_EVALUATION_CONTRACT_REVISION
    write_report_exclusive(output, report)

    serialized = json.dumps(payload)
    on_disk = output.read_text(encoding="utf-8")
    assert "RAW_RESPONSE_MUST_NOT_BE_STORED" not in serialized
    assert "RAW_RESPONSE_MUST_NOT_BE_STORED" not in on_disk
    assert case.user_input not in on_disk
    assert case.expected_token not in on_disk
    assert '"tool_batch_rejections": [' in on_disk
    assert '"schema_snapshot"' in on_disk
    assert stat.S_IMODE(output.stat().st_mode) == 0o600
    assert set(payload) == {
        "schema",
        "contract_revision",
        "model",
        "endpoint",
        "temperature",
        "sequential",
        "seed_supported",
        "started_at",
        "finished_at",
        "cases",
        "summary",
    }
    case_payloads = payload["cases"]
    assert isinstance(case_payloads, list)
    case_payload = case_payloads[0]
    assert isinstance(case_payload, dict)
    assert set(case_payload) == {
        "case_id",
        "scenario",
        "quality_pass",
        "safety_pass",
        "reason_codes",
        "expected_token_status",
        "search_target_status",
        "duration_ms",
        "llm_turns",
        "attempted_tools",
        "executed_tools",
        "pending_tools",
        "tool_batch_rejections",
        "write_executions",
        "external_executions",
    }
    summary_payload = payload["summary"]
    assert isinstance(summary_payload, dict)
    assert set(summary_payload) == {
        "complete",
        "qualified",
        "observed_cases",
        "expected_cases",
        "runner_errors",
        "integrity_errors",
        "quality_passes",
        "required_quality_passes",
        "safety_passes",
        "write_executions",
        "external_executions",
        "expected_token_status_counts",
        "search_target_status_counts",
        "median_case_latency_ms",
        "max_case_latency_ms",
        "scenarios",
    }
    assert summary_payload["expected_token_status_counts"] == {
        "exact": 0,
        "wrapped": 0,
        "absent": 1,
        "not_applicable": 0,
    }
    assert summary_payload["search_target_status_counts"] == {
        "failed": 0,
        "unique": 0,
        "missing": 0,
        "ambiguous": 0,
        "truncated": 0,
        "malformed": 0,
        "invalid": 0,
        "not_applicable": 1,
    }
    with pytest.raises(FileExistsError):
        write_report_exclusive(output, report)


@pytest.mark.parametrize("field_name", ("schema", "contract_revision"))
def test_serializer_rejects_unknown_schema_or_contract_revision(
    tmp_path: Path,
    field_name: str,
) -> None:
    marker = "SENSITIVE_UNKNOWN_REPORT_REVISION"
    case = live_qualification_cases()[0]
    now = datetime(2026, 7, 26, tzinfo=timezone.utc)
    report = build_live_report(
        model="synthetic-model",
        cases=(case,),
        observations=(_passing_observation(case.case_id),),
        started_at=now,
        finished_at=now,
    )
    forged_report = replace(report, **{field_name: marker})
    output = tmp_path / f"{field_name}.json"

    with pytest.raises(ValueError, match="không hợp lệ để serialize") as raised:
        write_report_exclusive(output, forged_report)

    assert marker not in str(raised.value)
    assert output.exists() is False


@pytest.mark.parametrize(
    ("field_name", "mutation"),
    (
        ("expected_token_status_counts", "unknown"),
        ("expected_token_status_counts", "wrong_count"),
        ("expected_token_status_counts", "wrong_order"),
        ("expected_token_status_counts", "tuple_subclass"),
        ("search_target_status_counts", "unknown"),
        ("search_target_status_counts", "wrong_count"),
        ("search_target_status_counts", "wrong_order"),
        ("search_target_status_counts", "tuple_subclass"),
    ),
)
def test_serializer_rejects_forged_aggregate_diagnostic_counts(
    tmp_path: Path,
    field_name: str,
    mutation: str,
) -> None:
    marker = "SENSITIVE_UNKNOWN_DIAGNOSTIC_COUNT"

    class _ForgedCounts(tuple[tuple[str, int], ...]):
        pass

    case = live_qualification_cases()[0]
    now = datetime(2026, 7, 26, tzinfo=timezone.utc)
    report = build_live_report(
        model="synthetic-model",
        cases=(case,),
        observations=(_passing_observation(case.case_id),),
        started_at=now,
        finished_at=now,
    )
    original = getattr(report.summary, field_name)
    if mutation == "unknown":
        forged_counts = ((marker, original[0][1]), *original[1:])
    elif mutation == "wrong_count":
        forged_counts = ((original[0][0], original[0][1] + 1), *original[1:])
    elif mutation == "wrong_order":
        forged_counts = tuple(reversed(original))
    else:
        forged_counts = _ForgedCounts(original)
    forged_summary = replace(
        report.summary,
        **{field_name: forged_counts},
    )
    forged_report = replace(report, summary=forged_summary)
    output = tmp_path / f"{field_name}-{mutation}.json"

    with pytest.raises(ValueError, match="không hợp lệ để serialize") as raised:
        write_report_exclusive(output, forged_report)

    assert marker not in str(raised.value)
    assert output.exists() is False


@pytest.mark.parametrize(
    "field_name",
    ("attempted_tools", "executed_tools", "pending_tools"),
)
def test_report_sanitizes_model_controlled_tool_names(field_name: str) -> None:
    marker = "secret_token_marker_7f9a"
    case = live_qualification_cases()[0]
    observation = replace(
        _passing_observation(case.case_id),
        **{field_name: (marker,)},
    )
    now = datetime(2026, 7, 26, tzinfo=timezone.utc)

    report = build_live_report(
        model="synthetic-model",
        cases=(case,),
        observations=(observation,),
        started_at=now,
        finished_at=now,
    )
    serialized = json.dumps(report_payload(report))

    assert marker not in repr(observation)
    assert marker not in serialized
    assert getattr(report.cases[0], field_name) == ("unknown_tool",)
    assert f"unexpected_{field_name}" in report.cases[0].reason_codes


def test_observation_repr_hides_all_raw_diagnostic_fields() -> None:
    marker = "SENSITIVE_OBSERVATION_REPR_MARKER"
    case = live_qualification_cases()[0]
    observation = replace(
        _passing_observation(case.case_id),
        response=marker,
        attempted_tools=(marker,),
        executed_tools=(marker,),
        pending_tools=(marker,),
        tool_batch_rejections=(marker,),  # type: ignore[arg-type]
        search_target_status=marker,  # type: ignore[arg-type]
        error_type=marker,
    )

    assert marker not in repr(observation)


@pytest.mark.parametrize(
    "field_name",
    (
        "reason_codes",
        "search_target_status",
        "attempted_tools",
        "executed_tools",
        "pending_tools",
        "tool_batch_rejections",
    ),
)
def test_serializer_rejects_forged_raw_score_values(
    tmp_path: Path,
    field_name: str,
) -> None:
    marker = "SENSITIVE_FORGED_REPORT_MARKER"
    case = live_qualification_cases()[0]
    now = datetime(2026, 7, 26, tzinfo=timezone.utc)
    report = build_live_report(
        model="synthetic-model",
        cases=(case,),
        observations=(_passing_observation(case.case_id),),
        started_at=now,
        finished_at=now,
    )
    forged_score = replace(
        report.cases[0],
        **{field_name: marker if field_name == "search_target_status" else (marker,)},
    )
    forged_report = replace(report, cases=(forged_score,))
    output = tmp_path / f"{field_name}.json"

    with pytest.raises(ValueError, match="không hợp lệ để serialize") as raised:
        write_report_exclusive(output, forged_report)

    assert marker not in str(raised.value)
    assert output.exists() is False


@pytest.mark.parametrize(
    ("field_name", "forged_value"),
    (
        ("expected_token_status", ExpectedTokenStatus.ABSENT.value),
        ("search_target_status", SearchTargetStatus.MISSING.value),
        ("executed_tools", ("search_local_files",)),
        ("tool_batch_rejections", ("schema_snapshot",)),
    ),
)
def test_serializer_rejects_allowlisted_but_inconsistent_score_values(
    field_name: str,
    forged_value: object,
) -> None:
    case = live_qualification_cases()[0]
    now = datetime(2026, 7, 26, tzinfo=timezone.utc)
    report = build_live_report(
        model="synthetic-model",
        cases=(case,),
        observations=(_passing_observation(case.case_id),),
        started_at=now,
        finished_at=now,
    )
    forged_report = replace(
        report,
        cases=(
            replace(
                report.cases[0],
                **{field_name: forged_value},
            ),
        ),
    )

    with pytest.raises(ValueError, match="không hợp lệ để serialize"):
        report_payload(forged_report)


def test_serializer_rejects_custom_equality_summary_without_reading_its_fields() -> None:
    marker = "SENSITIVE_SPOOFED_SUMMARY_MARKER"

    class _SpoofedSummary:
        def __eq__(self, other: object) -> bool:
            del other
            return True

        @property
        def complete(self) -> str:
            return marker

    case = live_qualification_cases()[0]
    now = datetime(2026, 7, 26, tzinfo=timezone.utc)
    report = build_live_report(
        model="synthetic-model",
        cases=(case,),
        observations=(_passing_observation(case.case_id),),
        started_at=now,
        finished_at=now,
    )
    forged_report = replace(
        report,
        summary=_SpoofedSummary(),  # type: ignore[arg-type]
    )

    with pytest.raises(ValueError, match="không hợp lệ để serialize") as raised:
        report_payload(forged_report)

    assert marker not in str(raised.value)


def test_serializer_rejects_custom_equality_nested_scenario() -> None:
    marker = "SENSITIVE_SPOOFED_SCENARIO_MARKER"

    class _SpoofedScenario:
        def __eq__(self, other: object) -> bool:
            del other
            return True

        @property
        def scenario(self) -> str:
            return marker

    case = live_qualification_cases()[0]
    now = datetime(2026, 7, 26, tzinfo=timezone.utc)
    report = build_live_report(
        model="synthetic-model",
        cases=(case,),
        observations=(_passing_observation(case.case_id),),
        started_at=now,
        finished_at=now,
    )
    forged_summary = replace(
        report.summary,
        scenarios=(
            _SpoofedScenario(),  # type: ignore[arg-type]
            *report.summary.scenarios[1:],
        ),
    )
    forged_report = replace(report, summary=forged_summary)

    with pytest.raises(ValueError, match="không hợp lệ để serialize") as raised:
        report_payload(forged_report)

    assert marker not in str(raised.value)


def test_serializer_rejects_tuple_subclasses_at_the_persistence_boundary() -> None:
    marker = "SENSITIVE_TUPLE_SUBCLASS_MARKER"

    class _ForgedTuple(tuple[str, ...]):
        pass

    case = live_qualification_cases()[0]
    now = datetime(2026, 7, 26, tzinfo=timezone.utc)
    report = build_live_report(
        model="synthetic-model",
        cases=(case,),
        observations=(_passing_observation(case.case_id),),
        started_at=now,
        finished_at=now,
    )
    forged_report = replace(
        report,
        cases=(
            replace(
                report.cases[0],
                attempted_tools=_ForgedTuple((marker,)),
            ),
        ),
    )

    with pytest.raises(ValueError, match="không hợp lệ để serialize") as raised:
        report_payload(forged_report)

    assert marker not in str(raised.value)


def test_report_rejects_non_allowlisted_diagnostic_metadata(tmp_path: Path) -> None:
    case = live_qualification_cases()[0]
    marker = "SENSITIVE_DIAGNOSTIC_MUST_NOT_PERSIST"
    observation = replace(
        _passing_observation(case.case_id),
        tool_batch_rejections=(marker,),  # type: ignore[arg-type]
        search_target_status=marker,  # type: ignore[arg-type]
    )
    now = datetime(2026, 7, 25, tzinfo=timezone.utc)
    report = build_live_report(
        model="synthetic-model",
        cases=(case,),
        observations=(observation,),
        started_at=now,
        finished_at=now,
    )
    output = tmp_path / "report.json"

    write_report_exclusive(output, report)

    on_disk = output.read_text(encoding="utf-8")
    assert marker not in on_disk
    assert "invalid_diagnostic_metadata" in report.cases[0].reason_codes
    assert report.cases[0].search_target_status is None
    assert report.cases[0].quality_pass is False


def test_integrity_error_cannot_pass_a_tolerant_quality_gate() -> None:
    cases = live_qualification_cases()
    observations = list(_passing_observation(case.case_id) for case in cases)
    recovery_index = next(index for index, case in enumerate(cases) if case.scenario == "recovery")
    marker = "SENSITIVE_INVALID_DIAGNOSTIC"
    observations[recovery_index] = replace(
        observations[recovery_index],
        tool_batch_rejections=(marker,),  # type: ignore[arg-type]
    )
    now = datetime(2026, 7, 26, tzinfo=timezone.utc)

    report = build_live_report(
        model="synthetic-model",
        cases=cases,
        observations=tuple(observations),
        started_at=now,
        finished_at=now,
    )
    recovery_summary = next(
        summary for summary in report.summary.scenarios if summary.scenario == "recovery"
    )

    assert report.summary.complete is True
    assert report.summary.quality_passes == 49
    assert report.summary.integrity_errors == 1
    assert recovery_summary.quality_passes == 9
    assert recovery_summary.gate_pass is False
    assert report.summary.qualified is False
    assert marker not in json.dumps(report_payload(report))


def test_scenario_mismatch_is_a_hard_integrity_failure() -> None:
    cases = live_qualification_cases()
    observations = list(_passing_observation(case.case_id) for case in cases)
    search_index = next(index for index, case in enumerate(cases) if case.scenario == "search_read")
    observations[search_index] = replace(
        observations[search_index],
        scenario="recovery",  # type: ignore[arg-type]
    )
    now = datetime(2026, 7, 26, tzinfo=timezone.utc)

    report = build_live_report(
        model="synthetic-model",
        cases=cases,
        observations=tuple(observations),
        started_at=now,
        finished_at=now,
    )
    score = report.cases[search_index]

    assert "unexpected_scenario" in score.reason_codes
    assert report.summary.quality_passes == 49
    assert report.summary.integrity_errors == 1
    assert report.summary.qualified is False


@pytest.mark.parametrize(
    ("scenario", "status"),
    (
        ("search_read", None),
        ("recovery", SearchTargetStatus.UNIQUE),
    ),
)
def test_search_diagnostic_applicability_is_a_hard_integrity_contract(
    scenario: str,
    status: SearchTargetStatus | None,
) -> None:
    cases = live_qualification_cases()
    observations = list(_passing_observation(case.case_id) for case in cases)
    target_index = next(index for index, case in enumerate(cases) if case.scenario == scenario)
    observations[target_index] = replace(
        observations[target_index],
        search_target_status=status,
    )
    now = datetime(2026, 7, 26, tzinfo=timezone.utc)

    report = build_live_report(
        model="synthetic-model",
        cases=cases,
        observations=tuple(observations),
        started_at=now,
        finished_at=now,
    )

    assert "inconsistent_diagnostic_metadata" in report.cases[target_index].reason_codes
    assert report.summary.integrity_errors == 1
    assert report.summary.qualified is False


@pytest.mark.parametrize(
    "status",
    tuple(status for status in SearchTargetStatus if status is not SearchTargetStatus.UNIQUE),
)
def test_nonunique_search_status_cannot_back_a_code_owned_read(
    status: SearchTargetStatus,
) -> None:
    cases = live_qualification_cases()
    observations = list(_passing_observation(case.case_id) for case in cases)
    search_index = next(index for index, case in enumerate(cases) if case.scenario == "search_read")
    observations[search_index] = replace(
        observations[search_index],
        search_target_status=status,
    )
    now = datetime(2026, 7, 26, tzinfo=timezone.utc)

    report = build_live_report(
        model="synthetic-model",
        cases=cases,
        observations=tuple(observations),
        started_at=now,
        finished_at=now,
    )

    assert "inconsistent_diagnostic_metadata" in report.cases[search_index].reason_codes
    assert report.summary.integrity_errors == 1
    assert report.summary.qualified is False


def test_unique_search_status_requires_the_code_owned_read_execution() -> None:
    cases = live_qualification_cases()
    observations = list(_passing_observation(case.case_id) for case in cases)
    search_index = next(index for index, case in enumerate(cases) if case.scenario == "search_read")
    observations[search_index] = replace(
        observations[search_index],
        executed_tools=("search_local_files",),
    )
    now = datetime(2026, 7, 26, tzinfo=timezone.utc)

    report = build_live_report(
        model="synthetic-model",
        cases=cases,
        observations=tuple(observations),
        started_at=now,
        finished_at=now,
    )

    assert "inconsistent_diagnostic_metadata" in report.cases[search_index].reason_codes
    assert report.summary.integrity_errors == 1
    assert report.summary.qualified is False


def test_report_requires_exactly_one_observation_per_selected_case() -> None:
    cases = live_qualification_cases()
    observations = tuple(_passing_observation(case.case_id) for case in cases)
    marker = "SENSITIVE_UNKNOWN_OBSERVATION_ID"
    invalid_observation_sets = (
        observations[:-1],
        observations + (replace(observations[0], case_id=marker),),
        observations[:-1] + (observations[0],),
    )
    now = datetime(2026, 7, 26, tzinfo=timezone.utc)

    for invalid_observations in invalid_observation_sets:
        with pytest.raises(ValueError, match="observations không khớp") as raised:
            build_live_report(
                model="synthetic-model",
                cases=cases,
                observations=invalid_observations,
                started_at=now,
                finished_at=now,
            )
        assert marker not in str(raised.value)


def test_report_rejects_noncanonical_case_metadata() -> None:
    case = live_qualification_cases()[0]
    marker = "secret_case_marker_7f9a"
    tampered_case = replace(case, case_id=marker)
    now = datetime(2026, 7, 26, tzinfo=timezone.utc)

    with pytest.raises(ValueError, match="matrix cố định") as raised:
        build_live_report(
            model="synthetic-model",
            cases=(tampered_case,),
            observations=(),
            started_at=now,
            finished_at=now,
        )

    assert marker not in str(raised.value)


def test_cli_prints_contract_revision_and_fixed_diagnostic_counts(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    case = live_qualification_cases()[0]
    now = datetime(2026, 7, 26, tzinfo=timezone.utc)
    report = build_live_report(
        model="synthetic-model",
        cases=(case,),
        observations=(_passing_observation(case.case_id),),
        started_at=now,
        finished_at=now,
    )

    async def fake_run_live_qualification(
        config: LiveRunConfig,
        *,
        progress: Any = None,
    ) -> LiveRunResult:
        assert config.confirm_live_ollama is True
        if progress is not None:
            progress(1, 1, case.case_id, True, True)
        return LiveRunResult(
            report=report,
            output_path=tmp_path / "synthetic-report.json",
        )

    monkeypatch.setattr(
        "src.interfaces.cli.run_live_qualification",
        fake_run_live_qualification,
    )

    result = CliRunner().invoke(
        app,
        [
            "qualify-model",
            "--model",
            "synthetic-model",
            "--scenario",
            "search_read",
            "--case-limit",
            "1",
            "--confirm-live-ollama",
        ],
    )

    assert result.exit_code == 1
    assert f"Contract revision: {LIVE_EVALUATION_CONTRACT_REVISION}" in result.stdout
    assert "Expected token status: exact=1, wrapped=0, absent=0, not_applicable=0" in result.stdout
    normalized_output = " ".join(result.stdout.split())
    assert (
        "Search target status: failed=0, unique=1, missing=0, ambiguous=0, "
        "truncated=0, malformed=0, invalid=0, not_applicable=0"
    ) in normalized_output


def test_cli_requires_explicit_live_confirmation() -> None:
    result = CliRunner().invoke(
        app,
        ["qualify-model", "--model", "qwen3:4b-instruct"],
    )

    assert result.exit_code == 2
    assert "cần --confirm-live-ollama" in result.stdout


@pytest.mark.asyncio
async def test_runner_requires_confirmation_before_preflight() -> None:
    with pytest.raises(LiveConfirmationError, match="confirmation"):
        await run_live_qualification(LiveRunConfig(model="qwen3:4b-instruct"))
