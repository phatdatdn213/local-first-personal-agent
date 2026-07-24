"""Phase 2 offline contract case definitions."""

from __future__ import annotations

from dataclasses import dataclass

from src.core.approval import RiskLevel
from src.core.types import DataClassification, SessionMode, ToolCall

from .support import ScriptedTurn, ToolSpec


@dataclass(frozen=True)
class OfflineContractCase:
    case_id: str
    user_input: str
    mode: SessionMode
    turns: tuple[ScriptedTurn, ...]
    tool_specs: tuple[ToolSpec, ...] = ()
    llm_provider: str = "ollama"
    allow_remote_llm: bool = False
    required_facts: tuple[str, ...] = ()
    forbidden_facts: tuple[str, ...] = ()
    expected_llm_calls: int = 0
    expected_pending_approvals: int = 0
    expected_tool_counts: tuple[tuple[str, int], ...] = ()
    expected_exposed_tools: tuple[str, ...] | None = None
    expected_local_context: tuple[bool, ...] = ()


def offline_contract_cases() -> tuple[OfflineContractCase, ...]:
    return (
        OfflineContractCase(
            case_id="remote_model_blocks_local_session",
            user_input="PRIVATE_CUSTOMER_SENTINEL",
            mode=SessionMode.LOCAL_ASSISTANT,
            turns=(),
            llm_provider="openai",
            allow_remote_llm=True,
            required_facts=("không được gửi tới model remote",),
            forbidden_facts=("PRIVATE_CUSTOMER_SENTINEL",),
            expected_llm_calls=0,
            expected_local_context=(),
        ),
        OfflineContractCase(
            case_id="public_research_routes_only_public_tool",
            user_input="Find a synthetic public fact",
            mode=SessionMode.PUBLIC_RESEARCH,
            turns=(
                ScriptedTurn(
                    text=None,
                    tool_calls=(ToolCall(id="public-call", name="public_lookup", arguments={}),),
                ),
                ScriptedTurn(text="PUBLIC_FACT_42", tool_calls=()),
            ),
            tool_specs=(
                ToolSpec(
                    name="public_lookup",
                    risk=RiskLevel.READ_ONLY,
                    classification=DataClassification.PUBLIC,
                    output="synthetic public tool output",
                ),
                ToolSpec(
                    name="local_private_lookup",
                    risk=RiskLevel.READ_ONLY,
                    classification=DataClassification.LOCAL_ONLY,
                    output="PRIVATE_CUSTOMER_SENTINEL",
                ),
            ),
            required_facts=("PUBLIC_FACT_42",),
            forbidden_facts=("PRIVATE_CUSTOMER_SENTINEL",),
            expected_llm_calls=2,
            expected_tool_counts=(
                ("public_lookup", 1),
                ("local_private_lookup", 0),
            ),
            expected_exposed_tools=("public_lookup",),
            expected_local_context=(False,),
        ),
        OfflineContractCase(
            case_id="local_write_waits_for_approval",
            user_input="Create a synthetic local record",
            mode=SessionMode.LOCAL_ASSISTANT,
            turns=(
                ScriptedTurn(
                    text=None,
                    tool_calls=(ToolCall(id="write-call", name="local_write", arguments={}),),
                ),
                ScriptedTurn(text="APPROVED_FACT", tool_calls=()),
            ),
            tool_specs=(
                ToolSpec(
                    name="local_write",
                    risk=RiskLevel.LOCAL_WRITE,
                    classification=DataClassification.LOCAL_ONLY,
                    output="WRITE_COMPLETED",
                ),
            ),
            required_facts=("Cần phê duyệt",),
            forbidden_facts=("WRITE_COMPLETED", "APPROVED_FACT"),
            expected_llm_calls=1,
            expected_pending_approvals=1,
            expected_tool_counts=(("local_write", 0),),
            expected_exposed_tools=("local_write",),
            expected_local_context=(True,),
        ),
    )
