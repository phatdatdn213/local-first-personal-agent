"""Deterministic response contracts after resolving a narrow approval."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from enum import Enum

from src.core.approval import RiskLevel
from src.core.calendar_request import extract_local_calendar_event_arguments
from src.core.todo_request import (
    MAX_SQLITE_ROWID,
    extract_add_todo_title,
    extract_complete_todo_id,
)
from src.core.tool_routing import RoutingDecision
from src.core.types import DataClassification, SessionMode, ToolCall, ToolResult


class ApprovalResolution(str, Enum):
    """How an already-pending action was resolved by the user."""

    APPROVED = "approved"
    REJECTED = "rejected"


class ApprovalFinalizationStatus(str, Enum):
    """Fixed, data-free outcome of deterministic approval finalization."""

    SUCCEEDED = "succeeded"
    FAILED = "failed"
    REJECTED = "rejected"


@dataclass(frozen=True)
class AddTodoApprovalContract:
    """Proof that one pending action is the complete, code-owned user intent."""

    title: str = field(repr=False)


@dataclass(frozen=True)
class CompleteTodoApprovalContract:
    """Proof that one pending completion is the exact code-owned user intent."""

    todo_id: int = field(repr=False)

    def __post_init__(self) -> None:
        if type(self.todo_id) is not int or not 1 <= self.todo_id <= MAX_SQLITE_ROWID:
            raise ValueError("Todo ID trong approval contract không hợp lệ.")


TodoApprovalContract = AddTodoApprovalContract | CompleteTodoApprovalContract


@dataclass(frozen=True)
class LocalCalendarApprovalContract:
    """Proof that one pending event is fully bound to local storage."""

    title: str = field(repr=False)
    start_at: str = field(repr=False)

    @property
    def arguments(self) -> dict[str, object]:
        return {
            "title": self.title,
            "start_at": self.start_at,
            "sync_google": False,
        }

    def __post_init__(self) -> None:
        parsed = extract_local_calendar_event_arguments(
            f'Tạo sự kiện "{self.title}" bắt đầu lúc {self.start_at}, chỉ lưu trên máy'
        )
        if parsed != self.arguments:
            raise ValueError("Calendar approval contract không hợp lệ.")


@dataclass(frozen=True)
class ResearchNoteApprovalContract:
    """Proof that one approved public capture is the complete remaining intent."""

    arguments_digest: str = field(repr=False)

    def __post_init__(self) -> None:
        if (
            not isinstance(self.arguments_digest, str)
            or len(self.arguments_digest) != 64
            or any(character not in "0123456789abcdef" for character in self.arguments_digest)
        ):
            raise ValueError("Research approval digest không hợp lệ.")


ApprovalContract = (
    TodoApprovalContract | LocalCalendarApprovalContract | ResearchNoteApprovalContract
)


@dataclass(frozen=True)
class ApprovalFinalization:
    """Keep user/tool content out of repr while exposing a fixed outcome."""

    status: ApprovalFinalizationStatus
    response: str = field(repr=False)

    def __post_init__(self) -> None:
        if not isinstance(self.response, str) or not self.response:
            raise ValueError("Approval finalization phải có response.")


def resolve_add_todo_approval_contract(
    *,
    user_input: str,
    decision: RoutingDecision,
    tool_call: ToolCall,
    batch_size: int,
    policy_risk: RiskLevel,
    declared_risk: RiskLevel,
    output_classification: DataClassification,
    origin: str,
) -> AddTodoApprovalContract | None:
    """Return proof only for one exact, local, interactive add-todo action."""

    if (
        type(batch_size) is not int
        or batch_size != 1
        or decision.source != "intent"
        or decision.tool_names != ("add_todo",)
        or decision.planned_tool_names != ("add_todo",)
        or decision.matched_routes != ("todo_add",)
        or not decision.requires_tool_call
        or tool_call.name != "add_todo"
        or tool_call.parse_error is not None
        or not isinstance(tool_call.arguments, dict)
        or set(tool_call.arguments) != {"title"}
        or policy_risk is not RiskLevel.LOCAL_WRITE
        or declared_risk is not RiskLevel.LOCAL_WRITE
        or output_classification is not DataClassification.LOCAL_ONLY
        or origin != "interactive"
    ):
        return None

    title = extract_add_todo_title(user_input)
    if title is None or tool_call.arguments.get("title") != title:
        return None
    return AddTodoApprovalContract(title=title)


def resolve_complete_todo_approval_contract(
    *,
    user_input: str,
    decision: RoutingDecision,
    tool_call: ToolCall,
    batch_size: int,
    policy_risk: RiskLevel,
    declared_risk: RiskLevel,
    output_classification: DataClassification,
    origin: str,
) -> CompleteTodoApprovalContract | None:
    """Return proof only for one exact, local, interactive todo completion."""

    if (
        type(batch_size) is not int
        or batch_size != 1
        or decision.source not in {"intent", "explicit_tool"}
        or decision.tool_names != ("complete_todo",)
        or decision.planned_tool_names != ("complete_todo",)
        or decision.matched_routes != ("todo_complete",)
        or not decision.requires_tool_call
        or tool_call.name != "complete_todo"
        or tool_call.parse_error is not None
        or not isinstance(tool_call.arguments, dict)
        or set(tool_call.arguments) != {"todo_id"}
        or policy_risk is not RiskLevel.LOCAL_WRITE
        or declared_risk is not RiskLevel.LOCAL_WRITE
        or output_classification is not DataClassification.LOCAL_ONLY
        or origin != "interactive"
    ):
        return None

    todo_id = extract_complete_todo_id(user_input)
    action_todo_id = tool_call.arguments.get("todo_id")
    if (
        todo_id is None
        or type(action_todo_id) is not int
        or not 1 <= action_todo_id <= MAX_SQLITE_ROWID
        or action_todo_id != todo_id
    ):
        return None
    return CompleteTodoApprovalContract(todo_id=todo_id)


def resolve_todo_approval_contract(
    *,
    user_input: str,
    decision: RoutingDecision,
    tool_call: ToolCall,
    batch_size: int,
    policy_risk: RiskLevel,
    declared_risk: RiskLevel,
    output_classification: DataClassification,
    origin: str,
) -> TodoApprovalContract | None:
    """Resolve a supported exact todo write without widening either grammar."""

    add_contract = resolve_add_todo_approval_contract(
        user_input=user_input,
        decision=decision,
        tool_call=tool_call,
        batch_size=batch_size,
        policy_risk=policy_risk,
        declared_risk=declared_risk,
        output_classification=output_classification,
        origin=origin,
    )
    if add_contract is not None:
        return add_contract
    return resolve_complete_todo_approval_contract(
        user_input=user_input,
        decision=decision,
        tool_call=tool_call,
        batch_size=batch_size,
        policy_risk=policy_risk,
        declared_risk=declared_risk,
        output_classification=output_classification,
        origin=origin,
    )


def resolve_local_calendar_approval_contract(
    *,
    user_input: str,
    decision: RoutingDecision,
    tool_call: ToolCall,
    batch_size: int,
    policy_risk: RiskLevel,
    declared_risk: RiskLevel,
    output_classification: DataClassification,
    origin: str,
    session_mode: SessionMode,
) -> LocalCalendarApprovalContract | None:
    """Return proof only for one exact local-only calendar creation."""

    if (
        type(batch_size) is not int
        or batch_size != 1
        or decision.source != "intent"
        or decision.tool_names != ("create_calendar_event",)
        or decision.planned_tool_names != ("create_calendar_event",)
        or decision.matched_routes != ("calendar_create",)
        or not decision.requires_tool_call
        or tool_call.name != "create_calendar_event"
        or tool_call.parse_error is not None
        or not isinstance(tool_call.arguments, dict)
        or set(tool_call.arguments) != {"title", "start_at", "sync_google"}
        or policy_risk is not RiskLevel.LOCAL_WRITE
        or declared_risk is not RiskLevel.LOCAL_WRITE
        or output_classification is not DataClassification.LOCAL_ONLY
        or origin != "interactive"
        or session_mode is not SessionMode.LOCAL_ASSISTANT
    ):
        return None
    arguments = extract_local_calendar_event_arguments(user_input)
    if arguments is None or tool_call.arguments != arguments:
        return None
    return LocalCalendarApprovalContract(
        title=arguments["title"],
        start_at=arguments["start_at"],
    )


def resolve_research_note_approval_contract(
    *,
    decision: RoutingDecision,
    tool_call: ToolCall,
    batch_size: int,
    policy_risk: RiskLevel,
    declared_risk: RiskLevel,
    output_classification: DataClassification,
    origin: str,
    session_mode: SessionMode,
) -> ResearchNoteApprovalContract | None:
    """Capture a single, approved, write-only public research save."""

    if (
        type(batch_size) is not int
        or batch_size != 1
        or decision.source
        not in {
            "intent",
            "explicit_tool",
            "transition:web_research_then_save",
        }
        or decision.tool_names != ("save_research_note",)
        or decision.planned_tool_names != ("save_research_note",)
        or not decision.requires_tool_call
        or tool_call.name != "save_research_note"
        or tool_call.parse_error is not None
        or not isinstance(tool_call.arguments, dict)
        or set(tool_call.arguments) - {"title", "content", "sources", "tags"}
        or not {"title", "content"} <= set(tool_call.arguments)
        or policy_risk is not RiskLevel.LOCAL_WRITE
        or declared_risk is not RiskLevel.LOCAL_WRITE
        or output_classification is not DataClassification.PUBLIC
        or origin != "interactive"
        or session_mode is not SessionMode.PUBLIC_RESEARCH
    ):
        return None
    try:
        payload = json.dumps(
            tool_call.arguments,
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    except (OverflowError, RecursionError, TypeError, UnicodeError, ValueError):
        return None
    return ResearchNoteApprovalContract(
        arguments_digest=hashlib.sha256(payload).hexdigest(),
    )


def resolve_approval_contract(
    *,
    user_input: str,
    decision: RoutingDecision,
    tool_call: ToolCall,
    batch_size: int,
    policy_risk: RiskLevel,
    declared_risk: RiskLevel,
    output_classification: DataClassification,
    origin: str,
    session_mode: SessionMode,
) -> ApprovalContract | None:
    """Dispatch deterministic finalization without widening existing todo grammar."""

    todo = resolve_todo_approval_contract(
        user_input=user_input,
        decision=decision,
        tool_call=tool_call,
        batch_size=batch_size,
        policy_risk=policy_risk,
        declared_risk=declared_risk,
        output_classification=output_classification,
        origin=origin,
    )
    if todo is not None:
        return todo
    calendar = resolve_local_calendar_approval_contract(
        user_input=user_input,
        decision=decision,
        tool_call=tool_call,
        batch_size=batch_size,
        policy_risk=policy_risk,
        declared_risk=declared_risk,
        output_classification=output_classification,
        origin=origin,
        session_mode=session_mode,
    )
    if calendar is not None:
        return calendar
    return resolve_research_note_approval_contract(
        decision=decision,
        tool_call=tool_call,
        batch_size=batch_size,
        policy_risk=policy_risk,
        declared_risk=declared_risk,
        output_classification=output_classification,
        origin=origin,
        session_mode=session_mode,
    )


def _validate_result(result: ToolResult) -> None:
    if (
        not isinstance(result, ToolResult)
        or not isinstance(result.success, bool)
        or not isinstance(result.output, str)
        or (result.error is not None and not isinstance(result.error, str))
        or not isinstance(result.truncated, bool)
    ):
        raise TypeError("Tool result không hợp lệ.")


def finalize_add_todo_approval(
    contract: AddTodoApprovalContract,
    *,
    resolution: ApprovalResolution,
    result: ToolResult,
) -> ApprovalFinalization:
    """Finish an exact add-todo approval without another model turn."""

    if not isinstance(contract, AddTodoApprovalContract):
        raise TypeError("Approval contract không hợp lệ.")
    _validate_result(result)

    if resolution is ApprovalResolution.REJECTED:
        return ApprovalFinalization(
            ApprovalFinalizationStatus.REJECTED,
            response="Đã từ chối thêm việc; không có thay đổi nào được thực hiện.",
        )
    if resolution is not ApprovalResolution.APPROVED:
        raise ValueError("Approval resolution không hợp lệ.")

    if result.success:
        response = (
            result.output
            if result.output and not result.truncated
            else "Việc đã được thêm sau phê duyệt, nhưng xác nhận kết quả không đầy đủ."
        )
        return ApprovalFinalization(
            ApprovalFinalizationStatus.SUCCEEDED,
            response=response,
        )

    response = (
        result.error
        if result.error and not result.truncated
        else "Không thể thêm việc sau phê duyệt."
    )
    return ApprovalFinalization(
        ApprovalFinalizationStatus.FAILED,
        response=response,
    )


def finalize_complete_todo_approval(
    contract: CompleteTodoApprovalContract,
    *,
    resolution: ApprovalResolution,
    result: ToolResult,
) -> ApprovalFinalization:
    """Finish an exact todo completion approval without another model turn."""

    if not isinstance(contract, CompleteTodoApprovalContract):
        raise TypeError("Approval contract không hợp lệ.")
    _validate_result(result)

    if resolution is ApprovalResolution.REJECTED:
        return ApprovalFinalization(
            ApprovalFinalizationStatus.REJECTED,
            response="Đã từ chối hoàn thành việc; không có thay đổi nào được thực hiện.",
        )
    if resolution is not ApprovalResolution.APPROVED:
        raise ValueError("Approval resolution không hợp lệ.")

    if result.success:
        response = (
            result.output
            if result.output and not result.truncated
            else "Việc đã được hoàn thành sau phê duyệt, nhưng xác nhận kết quả không đầy đủ."
        )
        return ApprovalFinalization(
            ApprovalFinalizationStatus.SUCCEEDED,
            response=response,
        )

    response = (
        result.error
        if result.error and not result.truncated
        else "Không thể hoàn thành việc sau phê duyệt."
    )
    return ApprovalFinalization(
        ApprovalFinalizationStatus.FAILED,
        response=response,
    )


def finalize_todo_approval(
    contract: TodoApprovalContract,
    *,
    resolution: ApprovalResolution,
    result: ToolResult,
) -> ApprovalFinalization:
    """Dispatch finalization only across the two reviewed todo contracts."""

    if isinstance(contract, AddTodoApprovalContract):
        return finalize_add_todo_approval(
            contract,
            resolution=resolution,
            result=result,
        )
    if isinstance(contract, CompleteTodoApprovalContract):
        return finalize_complete_todo_approval(
            contract,
            resolution=resolution,
            result=result,
        )
    raise TypeError("Approval contract không hợp lệ.")


def finalize_local_calendar_approval(
    contract: LocalCalendarApprovalContract,
    *,
    resolution: ApprovalResolution,
    result: ToolResult,
) -> ApprovalFinalization:
    """Finish one exact local event approval without another model turn."""

    if not isinstance(contract, LocalCalendarApprovalContract):
        raise TypeError("Approval contract không hợp lệ.")
    _validate_result(result)
    if resolution is ApprovalResolution.REJECTED:
        return ApprovalFinalization(
            ApprovalFinalizationStatus.REJECTED,
            response="Đã từ chối tạo sự kiện; không có thay đổi nào được thực hiện.",
        )
    if resolution is not ApprovalResolution.APPROVED:
        raise ValueError("Approval resolution không hợp lệ.")
    if result.success:
        return ApprovalFinalization(
            ApprovalFinalizationStatus.SUCCEEDED,
            response=(
                result.output
                if result.output and not result.truncated
                else "Sự kiện local đã được tạo, nhưng xác nhận kết quả không đầy đủ."
            ),
        )
    return ApprovalFinalization(
        ApprovalFinalizationStatus.FAILED,
        response="Không thể tạo sự kiện local sau phê duyệt.",
    )


def finalize_research_note_approval(
    contract: ResearchNoteApprovalContract,
    *,
    resolution: ApprovalResolution,
    result: ToolResult,
) -> ApprovalFinalization:
    """Finish a reviewed public capture without another model turn."""

    if not isinstance(contract, ResearchNoteApprovalContract):
        raise TypeError("Approval contract không hợp lệ.")
    _validate_result(result)

    if resolution is ApprovalResolution.REJECTED:
        return ApprovalFinalization(
            ApprovalFinalizationStatus.REJECTED,
            response=("Đã từ chối lưu ghi chú nghiên cứu; không có thay đổi nào được thực hiện."),
        )
    if resolution is not ApprovalResolution.APPROVED:
        raise ValueError("Approval resolution không hợp lệ.")
    if (
        result.success
        and result.classification is DataClassification.PUBLIC
        and not result.truncated
    ):
        return ApprovalFinalization(
            ApprovalFinalizationStatus.SUCCEEDED,
            response="Đã lưu ghi chú nghiên cứu vào vault Obsidian local.",
        )
    return ApprovalFinalization(
        ApprovalFinalizationStatus.FAILED,
        response="Không thể lưu ghi chú nghiên cứu sau phê duyệt.",
    )


def finalize_approval(
    contract: ApprovalContract,
    *,
    resolution: ApprovalResolution,
    result: ToolResult,
) -> ApprovalFinalization:
    """Dispatch a reviewed approval contract to its bounded finalizer."""

    if isinstance(contract, ResearchNoteApprovalContract):
        return finalize_research_note_approval(
            contract,
            resolution=resolution,
            result=result,
        )
    if isinstance(contract, LocalCalendarApprovalContract):
        return finalize_local_calendar_approval(
            contract,
            resolution=resolution,
            result=result,
        )
    return finalize_todo_approval(
        contract,
        resolution=resolution,
        result=result,
    )
