"""Tests for core types."""

import json

from src.core.types import Message, Role, ToolCall, ToolResult
from src.memory.session import SessionMemory


def test_message_to_dict():
    msg = Message(role=Role.USER, content="Xin chào")
    d = msg.to_dict()
    assert d["role"] == "user"
    assert d["content"] == "Xin chào"


def test_tool_result_success():
    result = ToolResult(success=True, output="ok")
    assert result.success
    assert result.output == "ok"


def test_assistant_tool_call_serialization():
    call = ToolCall(id="call-1", name="echo", arguments={"text": "xin chào"})
    message = Message(
        role=Role.ASSISTANT,
        content=None,
        tool_calls=[call],
    )

    payload = message.to_dict()

    assert payload["role"] == "assistant"
    assert payload["content"] is None
    assert payload["tool_calls"][0]["id"] == "call-1"
    function = payload["tool_calls"][0]["function"]
    assert function["name"] == "echo"
    assert json.loads(function["arguments"]) == {"text": "xin chào"}


def test_tool_result_serialization_has_no_non_contract_name():
    message = Message(
        role=Role.TOOL,
        content="ok",
        tool_call_id="call-1",
        name="echo",
    )
    assert message.to_dict() == {
        "role": "tool",
        "content": "ok",
        "tool_call_id": "call-1",
    }


def test_session_trims_tool_exchange_as_atomic_block():
    memory = SessionMemory(max_messages=3)
    calls = [
        ToolCall(id=f"call-{index}", name="echo", arguments={"text": str(index)})
        for index in range(4)
    ]
    memory.add_assistant_tool_calls(None, calls)
    for call in calls:
        memory.add_tool_result(call.id, call.name, "ok")

    messages = memory.get_messages()
    assert messages[0].role == Role.ASSISTANT
    assert [message.tool_call_id for message in messages[1:]] == [call.id for call in calls]

    memory.add_assistant("done")
    assert all(message.role != Role.TOOL for message in memory.get_messages())
