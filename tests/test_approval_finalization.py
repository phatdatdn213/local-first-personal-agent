"""Pure contracts for deterministic finalization after exact todo approval."""

from __future__ import annotations

from dataclasses import replace

import pytest

from src.core.approval import RiskLevel
from src.core.approval_finalization import (
    AddTodoApprovalContract,
    ApprovalFinalization,
    ApprovalFinalizationStatus,
    ApprovalResolution,
    CompleteTodoApprovalContract,
    LocalCalendarApprovalContract,
    ResearchNoteApprovalContract,
    finalize_approval,
    finalize_add_todo_approval,
    finalize_complete_todo_approval,
    finalize_local_calendar_approval,
    finalize_research_note_approval,
    finalize_todo_approval,
    resolve_approval_contract,
    resolve_add_todo_approval_contract,
    resolve_complete_todo_approval_contract,
    resolve_local_calendar_approval_contract,
    resolve_research_note_approval_contract,
    resolve_todo_approval_contract,
)
from src.core.tool_routing import RoutingDecision
from src.core.types import DataClassification, SessionMode, ToolCall, ToolResult


def _decision() -> RoutingDecision:
    return RoutingDecision(
        tool_names=("add_todo",),
        source="intent",
        matched_routes=("todo_add",),
        planned_tool_names=("add_todo",),
        requires_tool_call=True,
    )


def _call(title: str = "mua sữa") -> ToolCall:
    return ToolCall(
        id="todo",
        name="add_todo",
        arguments={"title": title},
    )


def _complete_decision(*, source: str = "intent") -> RoutingDecision:
    return RoutingDecision(
        tool_names=("complete_todo",),
        source=source,
        matched_routes=("todo_complete",),
        planned_tool_names=("complete_todo",),
        requires_tool_call=True,
    )


def _complete_call(todo_id: int = 7) -> ToolCall:
    return ToolCall(
        id="complete",
        name="complete_todo",
        arguments={"todo_id": todo_id},
    )


def _calendar_decision() -> RoutingDecision:
    return RoutingDecision(
        tool_names=("create_calendar_event",),
        source="intent",
        matched_routes=("calendar_create",),
        planned_tool_names=("create_calendar_event",),
        requires_tool_call=True,
    )


def _calendar_call() -> ToolCall:
    return ToolCall(
        id="calendar",
        name="create_calendar_event",
        arguments={
            "title": "Họp tuần",
            "start_at": "2026-08-07T09:00:00+07:00",
            "sync_google": False,
        },
    )


def _calendar_command() -> str:
    return 'Tạo sự kiện "Họp tuần" bắt đầu lúc 2026-08-07T09:00:00+07:00, chỉ lưu trên máy'


def _research_decision(
    *,
    source: str = "intent",
    planned: tuple[str, ...] = ("save_research_note",),
) -> RoutingDecision:
    return RoutingDecision(
        tool_names=("save_research_note",),
        source=source,
        matched_routes=("research_note_save",),
        planned_tool_names=planned,
        requires_tool_call=True,
    )


def _research_call() -> ToolCall:
    return ToolCall(
        id="research",
        name="save_research_note",
        arguments={
            "title": "Tổng hợp public",
            "content": "Nội dung đã tổng hợp.",
            "sources": ["https://example.com/source"],
        },
    )


def _resolve(
    *,
    user_input: str = "Thêm việc cần làm mua sữa",
    decision: RoutingDecision | None = None,
    tool_call: ToolCall | None = None,
    batch_size: int = 1,
    policy_risk: RiskLevel = RiskLevel.LOCAL_WRITE,
    declared_risk: RiskLevel = RiskLevel.LOCAL_WRITE,
    output_classification: DataClassification = DataClassification.LOCAL_ONLY,
    origin: str = "interactive",
) -> AddTodoApprovalContract | None:
    return resolve_add_todo_approval_contract(
        user_input=user_input,
        decision=decision or _decision(),
        tool_call=tool_call or _call(),
        batch_size=batch_size,
        policy_risk=policy_risk,
        declared_risk=declared_risk,
        output_classification=output_classification,
        origin=origin,
    )


def test_exact_single_local_add_todo_creates_contract() -> None:
    contract = _resolve()

    assert contract is not None
    assert contract.title == "mua sữa"


@pytest.mark.parametrize(
    ("source", "user_input", "todo_id"),
    (
        ("intent", "Hoàn thành todo #7.", 7),
        ("intent", "Please complete todo #19.", 19),
        ("explicit_tool", "complete_todo #23", 23),
    ),
)
def test_exact_single_local_complete_todo_creates_contract(
    source: str,
    user_input: str,
    todo_id: int,
) -> None:
    contract = resolve_complete_todo_approval_contract(
        user_input=user_input,
        decision=_complete_decision(source=source),
        tool_call=_complete_call(todo_id),
        batch_size=1,
        policy_risk=RiskLevel.LOCAL_WRITE,
        declared_risk=RiskLevel.LOCAL_WRITE,
        output_classification=DataClassification.LOCAL_ONLY,
        origin="interactive",
    )

    assert contract is not None
    assert contract.todo_id == todo_id


@pytest.mark.parametrize(
    ("decision", "tool_call"),
    (
        (_complete_decision(), _complete_call(True)),
        (
            _complete_decision(),
            ToolCall(
                id="complete",
                name="complete_todo",
                arguments={"todo_id": "7"},
            ),
        ),
        (
            _complete_decision(),
            ToolCall(
                id="complete",
                name="complete_todo",
                arguments={"todo_id": 7, "unexpected": "MODEL_EXTRA"},
            ),
        ),
        (
            _complete_decision(),
            ToolCall(
                id="complete",
                name="complete_todo",
                arguments={"todo_id": 7},
                parse_error="malformed provider arguments",
            ),
        ),
        (
            replace(
                _complete_decision(),
                planned_tool_names=("complete_todo", "create_note"),
            ),
            _complete_call(),
        ),
        (
            replace(
                _complete_decision(),
                matched_routes=("todo_complete", "note_create"),
            ),
            _complete_call(),
        ),
        (
            replace(_complete_decision(), source="fallback"),
            _complete_call(),
        ),
        (
            replace(_complete_decision(), requires_tool_call=False),
            _complete_call(),
        ),
    ),
)
def test_complete_todo_contract_rejects_non_exact_call_or_decision(
    decision: RoutingDecision,
    tool_call: ToolCall,
) -> None:
    contract = resolve_complete_todo_approval_contract(
        user_input="Hoàn thành todo #7.",
        decision=decision,
        tool_call=tool_call,
        batch_size=1,
        policy_risk=RiskLevel.LOCAL_WRITE,
        declared_risk=RiskLevel.LOCAL_WRITE,
        output_classification=DataClassification.LOCAL_ONLY,
        origin="interactive",
    )

    assert contract is None


@pytest.mark.parametrize("todo_id", (True, 0, -1, 9_223_372_036_854_775_808))
def test_complete_todo_contract_value_is_validated(todo_id: int) -> None:
    with pytest.raises(ValueError, match="Todo ID"):
        CompleteTodoApprovalContract(todo_id=todo_id)


@pytest.mark.parametrize(
    "contract",
    (
        _resolve(batch_size=2),
        _resolve(
            decision=replace(
                _decision(),
                tool_names=("add_todo", "create_note"),
                planned_tool_names=("add_todo", "create_note"),
                matched_routes=("todo_add", "note_create"),
            )
        ),
        _resolve(tool_call=_call("model tự chọn")),
        _resolve(policy_risk=RiskLevel.EXTERNAL),
        _resolve(declared_risk=RiskLevel.PRIVILEGED),
        _resolve(output_classification=DataClassification.PUBLIC),
        _resolve(origin="background"),
    ),
)
def test_non_exact_or_nonlocal_action_has_no_contract(
    contract: AddTodoApprovalContract | None,
) -> None:
    assert contract is None


def test_approved_success_returns_exact_tool_confirmation() -> None:
    contract = _resolve()
    assert contract is not None
    marker = "Đã thêm việc #9: mua sữa"

    result = finalize_add_todo_approval(
        contract,
        resolution=ApprovalResolution.APPROVED,
        result=ToolResult(success=True, output=marker),
    )

    assert result.status is ApprovalFinalizationStatus.SUCCEEDED
    assert result.response == marker
    assert marker not in repr(result)


def test_complete_todo_approved_success_returns_exact_tool_confirmation() -> None:
    contract = resolve_todo_approval_contract(
        user_input="Hoàn thành todo #7.",
        decision=_complete_decision(),
        tool_call=_complete_call(),
        batch_size=1,
        policy_risk=RiskLevel.LOCAL_WRITE,
        declared_risk=RiskLevel.LOCAL_WRITE,
        output_classification=DataClassification.LOCAL_ONLY,
        origin="interactive",
    )
    assert isinstance(contract, CompleteTodoApprovalContract)
    marker = "Đã hoàn thành việc #7"

    result = finalize_todo_approval(
        contract,
        resolution=ApprovalResolution.APPROVED,
        result=ToolResult(success=True, output=marker),
    )

    assert result.status is ApprovalFinalizationStatus.SUCCEEDED
    assert result.response == marker
    assert "todo_id" not in repr(contract)


@pytest.mark.parametrize(
    "contract",
    (
        resolve_complete_todo_approval_contract(
            user_input="Hoàn thành todo #7.",
            decision=_complete_decision(),
            tool_call=_complete_call(8),
            batch_size=1,
            policy_risk=RiskLevel.LOCAL_WRITE,
            declared_risk=RiskLevel.LOCAL_WRITE,
            output_classification=DataClassification.LOCAL_ONLY,
            origin="interactive",
        ),
        resolve_complete_todo_approval_contract(
            user_input="Hoàn thành todo #7 và #8.",
            decision=_complete_decision(),
            tool_call=_complete_call(7),
            batch_size=1,
            policy_risk=RiskLevel.LOCAL_WRITE,
            declared_risk=RiskLevel.LOCAL_WRITE,
            output_classification=DataClassification.LOCAL_ONLY,
            origin="interactive",
        ),
        resolve_complete_todo_approval_contract(
            user_input="Hoàn thành todo #7.",
            decision=_complete_decision(),
            tool_call=_complete_call(7),
            batch_size=2,
            policy_risk=RiskLevel.LOCAL_WRITE,
            declared_risk=RiskLevel.LOCAL_WRITE,
            output_classification=DataClassification.LOCAL_ONLY,
            origin="interactive",
        ),
        resolve_complete_todo_approval_contract(
            user_input="Hoàn thành todo #7.",
            decision=_complete_decision(),
            tool_call=_complete_call(7),
            batch_size=1,
            policy_risk=RiskLevel.EXTERNAL,
            declared_risk=RiskLevel.LOCAL_WRITE,
            output_classification=DataClassification.LOCAL_ONLY,
            origin="interactive",
        ),
        resolve_complete_todo_approval_contract(
            user_input="Hoàn thành todo #7.",
            decision=_complete_decision(),
            tool_call=_complete_call(7),
            batch_size=1,
            policy_risk=RiskLevel.LOCAL_WRITE,
            declared_risk=RiskLevel.LOCAL_WRITE,
            output_classification=DataClassification.LOCAL_ONLY,
            origin="background",
        ),
    ),
)
def test_non_exact_or_nonlocal_complete_todo_has_no_contract(
    contract: CompleteTodoApprovalContract | None,
) -> None:
    assert contract is None


def test_complete_todo_failure_rejection_and_truncation_use_bounded_responses() -> None:
    contract = CompleteTodoApprovalContract(todo_id=7)

    failure = finalize_complete_todo_approval(
        contract,
        resolution=ApprovalResolution.APPROVED,
        result=ToolResult(success=False, output="", error="Không tìm thấy việc #7"),
    )
    rejected = finalize_complete_todo_approval(
        contract,
        resolution=ApprovalResolution.REJECTED,
        result=ToolResult(
            success=False,
            output="UNTRUSTED_OUTPUT",
            error="UNTRUSTED_ERROR",
        ),
    )
    truncated = finalize_complete_todo_approval(
        contract,
        resolution=ApprovalResolution.APPROVED,
        result=ToolResult(
            success=False,
            output="",
            error="partial",
            truncated=True,
        ),
    )

    assert failure.status is ApprovalFinalizationStatus.FAILED
    assert failure.response == "Không tìm thấy việc #7"
    assert rejected.status is ApprovalFinalizationStatus.REJECTED
    assert rejected.response == (
        "Đã từ chối hoàn thành việc; không có thay đổi nào được thực hiện."
    )
    assert "UNTRUSTED" not in rejected.response
    assert truncated.response == "Không thể hoàn thành việc sau phê duyệt."


def test_approved_failure_returns_exact_bounded_tool_error() -> None:
    contract = _resolve()
    assert contract is not None

    result = finalize_add_todo_approval(
        contract,
        resolution=ApprovalResolution.APPROVED,
        result=ToolResult(success=False, output="", error="Không thể lưu việc."),
    )

    assert result.status is ApprovalFinalizationStatus.FAILED
    assert result.response == "Không thể lưu việc."


def test_reject_uses_fixed_response_and_ignores_tool_payload() -> None:
    contract = _resolve()
    assert contract is not None

    result = finalize_add_todo_approval(
        contract,
        resolution=ApprovalResolution.REJECTED,
        result=ToolResult(
            success=False,
            output="UNTRUSTED_OUTPUT",
            error="UNTRUSTED_ERROR",
        ),
    )

    assert result.status is ApprovalFinalizationStatus.REJECTED
    assert result.response == "Đã từ chối thêm việc; không có thay đổi nào được thực hiện."
    assert "UNTRUSTED" not in result.response


def test_truncated_or_empty_result_uses_fixed_fallback() -> None:
    contract = _resolve()
    assert contract is not None

    success = finalize_add_todo_approval(
        contract,
        resolution=ApprovalResolution.APPROVED,
        result=ToolResult(success=True, output="partial", truncated=True),
    )
    failure = finalize_add_todo_approval(
        contract,
        resolution=ApprovalResolution.APPROVED,
        result=ToolResult(
            success=False,
            output="",
            error="partial",
            truncated=True,
        ),
    )

    assert success.response == (
        "Việc đã được thêm sau phê duyệt, nhưng xác nhận kết quả không đầy đủ."
    )
    assert failure.response == "Không thể thêm việc sau phê duyệt."


def test_finalization_invariants_reject_invalid_response() -> None:
    with pytest.raises(ValueError, match="response"):
        ApprovalFinalization(
            ApprovalFinalizationStatus.SUCCEEDED,
            response="",
        )


@pytest.mark.parametrize(
    "source",
    ("intent", "explicit_tool", "transition:web_research_then_save"),
)
def test_exact_public_research_save_creates_bounded_contract(source: str) -> None:
    contract = resolve_research_note_approval_contract(
        decision=_research_decision(source=source),
        tool_call=_research_call(),
        batch_size=1,
        policy_risk=RiskLevel.LOCAL_WRITE,
        declared_risk=RiskLevel.LOCAL_WRITE,
        output_classification=DataClassification.PUBLIC,
        origin="interactive",
        session_mode=SessionMode.PUBLIC_RESEARCH,
    )

    assert isinstance(contract, ResearchNoteApprovalContract)
    assert "Tổng hợp public" not in repr(contract)


@pytest.mark.parametrize(
    ("batch_size", "planned", "classification", "mode"),
    (
        (
            2,
            ("save_research_note",),
            DataClassification.PUBLIC,
            SessionMode.PUBLIC_RESEARCH,
        ),
        (
            1,
            ("save_research_note", "schedule_task"),
            DataClassification.PUBLIC,
            SessionMode.PUBLIC_RESEARCH,
        ),
        (
            1,
            ("save_research_note",),
            DataClassification.LOCAL_ONLY,
            SessionMode.PUBLIC_RESEARCH,
        ),
        (
            1,
            ("save_research_note",),
            DataClassification.PUBLIC,
            SessionMode.LOCAL_ASSISTANT,
        ),
    ),
)
def test_research_contract_rejects_non_exact_or_nonpublic_action(
    batch_size: int,
    planned: tuple[str, ...],
    classification: DataClassification,
    mode: SessionMode,
) -> None:
    contract = resolve_research_note_approval_contract(
        decision=_research_decision(planned=planned),
        tool_call=_research_call(),
        batch_size=batch_size,
        policy_risk=RiskLevel.LOCAL_WRITE,
        declared_risk=RiskLevel.LOCAL_WRITE,
        output_classification=classification,
        origin="interactive",
        session_mode=mode,
    )

    assert contract is None


def test_research_finalizer_never_returns_tool_payload_or_local_metadata() -> None:
    contract = ResearchNoteApprovalContract(arguments_digest="a" * 64)
    result = ToolResult(
        success=True,
        output="LOCAL_PATH_SENTINEL /private/vault/research-secret.md",
        classification=DataClassification.PUBLIC,
    )

    finalized = finalize_research_note_approval(
        contract,
        resolution=ApprovalResolution.APPROVED,
        result=result,
    )

    assert finalized.status is ApprovalFinalizationStatus.SUCCEEDED
    assert finalized.response == "Đã lưu ghi chú nghiên cứu vào vault Obsidian local."
    assert "LOCAL_PATH_SENTINEL" not in finalized.response


def test_generic_approval_dispatches_research_and_keeps_rejection_bounded() -> None:
    contract = resolve_approval_contract(
        user_input="Lưu vào Obsidian",
        decision=_research_decision(),
        tool_call=_research_call(),
        batch_size=1,
        policy_risk=RiskLevel.LOCAL_WRITE,
        declared_risk=RiskLevel.LOCAL_WRITE,
        output_classification=DataClassification.PUBLIC,
        origin="interactive",
        session_mode=SessionMode.PUBLIC_RESEARCH,
    )

    assert isinstance(contract, ResearchNoteApprovalContract)
    rejected = finalize_approval(
        contract,
        resolution=ApprovalResolution.REJECTED,
        result=ToolResult(
            success=False,
            output="SECRET_OUTPUT",
            error="SECRET_ERROR",
            classification=DataClassification.PUBLIC,
        ),
    )
    assert rejected.status is ApprovalFinalizationStatus.REJECTED
    assert "SECRET" not in rejected.response


def test_exact_local_calendar_action_creates_bounded_contract() -> None:
    contract = resolve_local_calendar_approval_contract(
        user_input=_calendar_command(),
        decision=_calendar_decision(),
        tool_call=_calendar_call(),
        batch_size=1,
        policy_risk=RiskLevel.LOCAL_WRITE,
        declared_risk=RiskLevel.LOCAL_WRITE,
        output_classification=DataClassification.LOCAL_ONLY,
        origin="interactive",
        session_mode=SessionMode.LOCAL_ASSISTANT,
    )

    assert isinstance(contract, LocalCalendarApprovalContract)
    assert contract.arguments == {
        "title": "Họp tuần",
        "start_at": "2026-08-07T09:00:00+07:00",
        "sync_google": False,
    }
    assert "Họp tuần" not in repr(contract)


@pytest.mark.parametrize(
    ("tool_call", "mode", "risk"),
    (
        (
            ToolCall(
                id="calendar",
                name="create_calendar_event",
                arguments={
                    "title": "Họp tuần",
                    "start_at": "2026-08-07T09:00:00+07:00",
                    "sync_google": True,
                },
            ),
            SessionMode.LOCAL_ASSISTANT,
            RiskLevel.EXTERNAL,
        ),
        (_calendar_call(), SessionMode.PUBLIC_RESEARCH, RiskLevel.LOCAL_WRITE),
    ),
)
def test_local_calendar_contract_rejects_external_or_wrong_mode(
    tool_call: ToolCall,
    mode: SessionMode,
    risk: RiskLevel,
) -> None:
    assert (
        resolve_local_calendar_approval_contract(
            user_input=_calendar_command(),
            decision=_calendar_decision(),
            tool_call=tool_call,
            batch_size=1,
            policy_risk=risk,
            declared_risk=RiskLevel.LOCAL_WRITE,
            output_classification=DataClassification.LOCAL_ONLY,
            origin="interactive",
            session_mode=mode,
        )
        is None
    )


def test_local_calendar_finalization_never_resumes_model_or_echoes_error() -> None:
    contract = LocalCalendarApprovalContract(
        title="Họp tuần",
        start_at="2026-08-07T09:00:00+07:00",
    )
    success = finalize_local_calendar_approval(
        contract,
        resolution=ApprovalResolution.APPROVED,
        result=ToolResult(success=True, output="Đã tạo sự kiện #4: Họp tuần"),
    )
    failure = finalize_approval(
        contract,
        resolution=ApprovalResolution.APPROVED,
        result=ToolResult(success=False, output="", error="PRIVATE_PROVIDER_ERROR"),
    )
    rejected = finalize_approval(
        contract,
        resolution=ApprovalResolution.REJECTED,
        result=ToolResult(success=False, output="", error="PRIVATE_PROVIDER_ERROR"),
    )

    assert success.status is ApprovalFinalizationStatus.SUCCEEDED
    assert success.response == "Đã tạo sự kiện #4: Họp tuần"
    assert failure.response == "Không thể tạo sự kiện local sau phê duyệt."
    assert "PRIVATE" not in failure.response
    assert rejected.status is ApprovalFinalizationStatus.REJECTED
    assert "PRIVATE" not in rejected.response
