"""Session memory — lưu conversation trong phiên."""

from __future__ import annotations

import json

from src.core.types import Message, Role, ToolCall


class SessionMemory:
    def __init__(
        self,
        max_messages: int = 50,
        max_chars: int = 100_000,
    ) -> None:
        self._messages: list[Message] = []
        self._max_messages = max_messages
        self._max_chars = max_chars

    @staticmethod
    def _message_size(message: Message) -> int:
        size = len(message.content or "")
        size += len(message.tool_call_id or "") + len(message.name or "")
        for tool_call in message.tool_calls:
            size += len(tool_call.id) + len(tool_call.name)
            try:
                size += len(
                    json.dumps(
                        tool_call.arguments,
                        ensure_ascii=False,
                        allow_nan=False,
                        separators=(",", ":"),
                    )
                )
            except (TypeError, ValueError):
                size += 1
        return size

    def add(self, message: Message) -> None:
        self._messages.append(message)
        if (
            len(self._messages) > self._max_messages
            or sum(self._message_size(item) for item in self._messages) > self._max_chars
        ):
            self._trim_complete_blocks()

    def _trim_complete_blocks(self) -> None:
        """Trim atomic assistant-tool blocks together, never leaving orphan tools."""
        groups: list[list[Message]] = []
        index = 0
        while index < len(self._messages):
            message = self._messages[index]
            if message.role == Role.ASSISTANT and message.tool_calls:
                group = [message]
                index += 1
                while index < len(self._messages) and self._messages[index].role == Role.TOOL:
                    group.append(self._messages[index])
                    index += 1
                groups.append(group)
                continue
            if message.role == Role.TOOL:
                # Defensive cleanup for malformed pre-existing history.
                index += 1
                continue
            groups.append([message])
            index += 1

        kept: list[list[Message]] = []
        message_count = 0
        char_count = 0
        for group in reversed(groups):
            group_chars = sum(self._message_size(item) for item in group)
            if (
                message_count + len(group) > self._max_messages
                or char_count + group_chars > self._max_chars
            ):
                # Keep one newest atomic group intact. Agent-level input,
                # argument, tool-count, and output limits bound that group.
                if not kept:
                    kept.append(group)
                    message_count += len(group)
                    char_count += group_chars
                continue
            kept.append(group)
            message_count += len(group)
            char_count += group_chars
        kept.reverse()
        self._messages = [message for group in kept for message in group]

    def get_messages(self) -> list[Message]:
        return list(self._messages)

    def clear(self) -> None:
        self._messages.clear()

    def add_user(self, content: str) -> None:
        self.add(Message(role=Role.USER, content=content))

    def add_assistant(self, content: str) -> None:
        self.add(Message(role=Role.ASSISTANT, content=content))

    def add_assistant_tool_calls(
        self,
        content: str | None,
        tool_calls: list[ToolCall],
    ) -> None:
        self.add(
            Message(
                role=Role.ASSISTANT,
                content=content,
                tool_calls=list(tool_calls),
            )
        )

    def add_tool_result(self, tool_call_id: str, name: str, output: str) -> None:
        self.add(
            Message(
                role=Role.TOOL,
                content=output,
                tool_call_id=tool_call_id,
                name=name,
            )
        )
