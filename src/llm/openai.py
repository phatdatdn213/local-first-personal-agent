"""OpenAI LLM provider."""

from __future__ import annotations

import json
import math
import re
import uuid
from typing import Any

from openai import AsyncOpenAI

from src.core.types import Message, ToolCall
from src.llm.provider import LLMProvider
from src.llm.resilience import (
    ProviderError,
    ProviderErrorKind,
    ProviderOperation,
    RetryPolicy,
    execute_with_retry,
)
from src.llm.transport import create_loopback_http_client

MAX_TOOL_ARGUMENT_BYTES = 64 * 1024
MAX_TOOL_CALLS = 32
MAX_CHAT_TEXT_CHARS = 100_000
_TOOL_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,63}$")


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _reject_non_standard_constant(value: str) -> None:
    raise ValueError("non-standard JSON numeric constant")


def _contains_non_finite_number(value: Any) -> bool:
    if isinstance(value, float):
        return not math.isfinite(value)
    if isinstance(value, dict):
        return any(_contains_non_finite_number(item) for item in value.values())
    if isinstance(value, list):
        return any(_contains_non_finite_number(item) for item in value)
    return False


def _parse_tool_arguments(raw_arguments: Any) -> dict[str, Any]:
    if not isinstance(raw_arguments, str):
        raise ValueError("tool arguments must be a JSON string")
    if len(raw_arguments.encode("utf-8")) > MAX_TOOL_ARGUMENT_BYTES:
        raise ValueError("tool arguments exceed size limit")
    arguments = json.loads(
        raw_arguments,
        object_pairs_hook=_reject_duplicate_keys,
        parse_constant=_reject_non_standard_constant,
    )
    if not isinstance(arguments, dict):
        raise ValueError("tool arguments must be a JSON object")
    if _contains_non_finite_number(arguments):
        raise ValueError("tool arguments contain non-finite numbers")
    return arguments


class OpenAIProvider(LLMProvider):
    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str | None = None,
        retry_policy: RetryPolicy | None = None,
        temperature: float = 0.0,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._base_url = base_url
        self._retry_policy = retry_policy or RetryPolicy()
        self._temperature = temperature
        self._client: AsyncOpenAI | None = None

    def _get_client(self) -> AsyncOpenAI:
        if self._client is None:
            kwargs: dict[str, Any] = {
                "api_key": self._api_key or "ollama",
                "timeout": self._retry_policy.request_timeout_seconds,
                # Retry explicitly below so the total attempt budget is observable.
                "max_retries": 0,
            }
            if self._base_url:
                kwargs["base_url"] = self._base_url
            local_http_client = create_loopback_http_client(
                self._base_url,
                timeout_seconds=self._retry_policy.request_timeout_seconds,
            )
            if local_http_client is not None:
                kwargs["http_client"] = local_http_client
            self._client = AsyncOpenAI(**kwargs)
        return self._client

    async def chat(
        self,
        messages: list[Message],
        tools: list[dict[str, Any]] | None = None,
    ) -> tuple[str | None, list[ToolCall]]:
        api_messages = [m.to_dict() for m in messages]

        kwargs: dict[str, Any] = {
            "model": self._model,
            "messages": api_messages,
            "temperature": self._temperature,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"

        async def request() -> tuple[str | None, list[ToolCall]]:
            response = await self._get_client().chat.completions.create(**kwargs)
            return self._parse_chat_response(response)

        return await execute_with_retry(
            request,
            operation=ProviderOperation.CHAT,
            policy=self._retry_policy,
        )

    @staticmethod
    def _parse_chat_response(response: Any) -> tuple[str | None, list[ToolCall]]:
        try:
            choice = response.choices[0]
            message = choice.message
            text = message.content
            raw_tool_calls = message.tool_calls
        except (AttributeError, IndexError, TypeError) as error:
            raise ProviderError(
                ProviderErrorKind.INVALID_RESPONSE,
                ProviderOperation.CHAT,
                attempts=1,
            ) from error

        if text is not None and not isinstance(text, str):
            raise ProviderError(
                ProviderErrorKind.INVALID_RESPONSE,
                ProviderOperation.CHAT,
                attempts=1,
            )
        if isinstance(text, str) and len(text) > MAX_CHAT_TEXT_CHARS:
            raise ProviderError(
                ProviderErrorKind.INVALID_RESPONSE,
                ProviderOperation.CHAT,
                attempts=1,
            )
        tool_calls: list[ToolCall] = []

        if raw_tool_calls:
            try:
                if len(raw_tool_calls) > MAX_TOOL_CALLS:
                    raise ProviderError(
                        ProviderErrorKind.INVALID_RESPONSE,
                        ProviderOperation.CHAT,
                        attempts=1,
                    )
            except TypeError as error:
                raise ProviderError(
                    ProviderErrorKind.INVALID_RESPONSE,
                    ProviderOperation.CHAT,
                    attempts=1,
                ) from error
            for tc in raw_tool_calls:
                parse_error = None
                try:
                    arguments = _parse_tool_arguments(tc.function.arguments)
                except (
                    json.JSONDecodeError,
                    OverflowError,
                    RecursionError,
                    TypeError,
                    UnicodeError,
                    ValueError,
                ):
                    arguments = {}
                    parse_error = "Model trả về tool arguments không hợp lệ."
                try:
                    tool_call_id = tc.id or str(uuid.uuid4())
                    tool_name = tc.function.name
                except AttributeError as error:
                    raise ProviderError(
                        ProviderErrorKind.INVALID_RESPONSE,
                        ProviderOperation.CHAT,
                        attempts=1,
                    ) from error
                if (
                    not isinstance(tool_call_id, str)
                    or not 1 <= len(tool_call_id) <= 128
                    or not isinstance(tool_name, str)
                    or not _TOOL_NAME.fullmatch(tool_name)
                ):
                    raise ProviderError(
                        ProviderErrorKind.INVALID_RESPONSE,
                        ProviderOperation.CHAT,
                        attempts=1,
                    )
                tool_calls.append(
                    ToolCall(
                        id=tool_call_id,
                        name=tool_name,
                        arguments=arguments,
                        parse_error=parse_error,
                    )
                )

        return text, tool_calls

    @staticmethod
    def build_tool_schema(
        name: str,
        description: str,
        parameters: dict[str, Any],
    ) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": name,
                "description": description,
                "parameters": parameters,
            },
        }
