"""LLM provider abstraction."""

from abc import ABC, abstractmethod
from typing import Any

from src.core.types import Message, ToolCall


class LLMProvider(ABC):
    @abstractmethod
    async def chat(
        self,
        messages: list[Message],
        tools: list[dict[str, Any]] | None = None,
    ) -> tuple[str | None, list[ToolCall]]:
        """Return (text_response, tool_calls)."""
        ...
