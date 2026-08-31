"""Provider resilience tests using only in-memory fakes and SDK exceptions."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from openai import (
    APIConnectionError,
    AuthenticationError,
    InternalServerError,
)

from src.core.types import Message, Role
from src.llm.embeddings import EmbeddingProvider
from src.llm.openai import MAX_TOOL_ARGUMENT_BYTES, MAX_TOOL_CALLS, OpenAIProvider
from src.llm.resilience import (
    ProviderError,
    ProviderErrorKind,
    RetryPolicy,
)


def fast_retry_policy(
    *,
    timeout: float = 0.1,
    max_retries: int = 1,
) -> RetryPolicy:
    return RetryPolicy(
        request_timeout_seconds=timeout,
        max_retries=max_retries,
        base_delay_seconds=0,
        max_delay_seconds=0,
    )


def fake_chat_client(create: AsyncMock) -> SimpleNamespace:
    return SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(create=create),
        )
    )


def fake_embedding_client(create: AsyncMock) -> SimpleNamespace:
    return SimpleNamespace(
        embeddings=SimpleNamespace(create=create),
    )


def chat_response(content: str) -> SimpleNamespace:
    message = SimpleNamespace(content=content, tool_calls=None)
    return SimpleNamespace(choices=[SimpleNamespace(message=message)])


def tool_call_response(arguments: str) -> SimpleNamespace:
    function = SimpleNamespace(name="test_tool", arguments=arguments)
    tool_call = SimpleNamespace(id="call-1", function=function)
    message = SimpleNamespace(content=None, tool_calls=[tool_call])
    return SimpleNamespace(choices=[SimpleNamespace(message=message)])


@pytest.mark.asyncio
async def test_chat_retries_connection_failure_then_returns_success():
    request = httpx.Request("POST", "http://localhost:11434/v1/chat/completions")
    create = AsyncMock(
        side_effect=[
            APIConnectionError(message="temporary", request=request),
            chat_response("ok"),
        ]
    )
    provider = OpenAIProvider(
        api_key="ollama",
        model="local-model",
        base_url="http://localhost:11434/v1",
        retry_policy=fast_retry_policy(),
    )
    provider._client = fake_chat_client(create)  # type: ignore[assignment]

    text, tool_calls = await provider.chat([Message(role=Role.USER, content="hello")])

    assert text == "ok"
    assert tool_calls == []
    assert create.await_count == 2


@pytest.mark.asyncio
async def test_chat_passes_configured_temperature_to_sdk():
    create = AsyncMock(return_value=chat_response("ok"))
    provider = OpenAIProvider(
        api_key="ollama",
        model="local-model",
        base_url="http://localhost:11434/v1",
        retry_policy=fast_retry_policy(),
        temperature=0.25,
    )
    provider._client = fake_chat_client(create)  # type: ignore[assignment]

    await provider.chat([Message(role=Role.USER, content="hello")])

    assert create.await_args.kwargs["temperature"] == 0.25


@pytest.mark.asyncio
async def test_chat_does_not_retry_authentication_and_hides_provider_payload():
    secret_marker = "SECRET-PROVIDER-BODY"
    request = httpx.Request("POST", "https://api.example.invalid/v1/chat")
    response = httpx.Response(401, request=request)
    create = AsyncMock(
        side_effect=AuthenticationError(
            f"authentication failed: {secret_marker}",
            response=response,
            body={"error": secret_marker},
        )
    )
    provider = OpenAIProvider(
        api_key="not-a-real-key",
        model="test-model",
        retry_policy=fast_retry_policy(max_retries=2),
    )
    provider._client = fake_chat_client(create)  # type: ignore[assignment]

    with pytest.raises(ProviderError) as exc_info:
        await provider.chat([Message(role=Role.USER, content="hello")])

    error = exc_info.value
    assert error.kind == ProviderErrorKind.AUTHENTICATION
    assert error.attempts == 1
    assert not error.retryable
    assert secret_marker not in str(error)
    assert secret_marker not in repr(error)
    assert error.__suppress_context__
    assert create.await_count == 1


@pytest.mark.asyncio
async def test_chat_timeout_has_finite_attempt_budget():
    never_returns = asyncio.Event()

    async def wait_forever(**kwargs):
        await never_returns.wait()

    create = AsyncMock(side_effect=wait_forever)
    provider = OpenAIProvider(
        api_key="ollama",
        model="local-model",
        retry_policy=fast_retry_policy(timeout=0.01, max_retries=1),
    )
    provider._client = fake_chat_client(create)  # type: ignore[assignment]

    with pytest.raises(ProviderError) as exc_info:
        await provider.chat([Message(role=Role.USER, content="hello")])

    error = exc_info.value
    assert error.kind == ProviderErrorKind.TIMEOUT
    assert error.attempts == 2
    assert error.retryable
    assert create.await_count == 2


@pytest.mark.asyncio
async def test_embedding_batch_retries_server_error_and_preserves_vectors():
    request = httpx.Request("POST", "http://localhost:11434/v1/embeddings")
    response = httpx.Response(500, request=request)
    success = SimpleNamespace(
        data=[
            SimpleNamespace(embedding=[1.0, 0.0]),
            SimpleNamespace(embedding=[0.0, 1.0]),
        ]
    )
    create = AsyncMock(
        side_effect=[
            InternalServerError("temporary", response=response, body=None),
            success,
        ]
    )
    provider = EmbeddingProvider(
        api_key="ollama",
        model="local-embedding",
        base_url="http://localhost:11434/v1",
        retry_policy=fast_retry_policy(),
    )
    provider._client = fake_embedding_client(create)  # type: ignore[assignment]

    vectors = await provider.embed_batch(["first", "second"])

    assert vectors == [[1.0, 0.0], [0.0, 1.0]]
    assert create.await_count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "data",
    [
        [],
        [SimpleNamespace(embedding=[float("nan")])],
        [SimpleNamespace(embedding=[float("inf")])],
    ],
)
async def test_invalid_embedding_response_is_safe_and_not_retried(data):
    create = AsyncMock(return_value=SimpleNamespace(data=data))
    provider = EmbeddingProvider(
        api_key="ollama",
        model="local-embedding",
        retry_policy=fast_retry_policy(max_retries=2),
    )
    provider._client = fake_embedding_client(create)  # type: ignore[assignment]

    with pytest.raises(ProviderError) as exc_info:
        await provider.embed("hello")

    error = exc_info.value
    assert error.kind == ProviderErrorKind.INVALID_RESPONSE
    assert error.attempts == 1
    assert not error.retryable
    assert create.await_count == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "arguments",
    [
        '{"value": NaN}',
        '{"value": Infinity}',
        '{"value": -Infinity}',
        '{"value": 1e999}',
        '{"value": 1, "value": 2}',
        '{"nested": {"value": 1, "value": 2}}',
    ],
)
async def test_tool_arguments_reject_non_finite_numbers_and_duplicate_keys(
    arguments,
):
    create = AsyncMock(return_value=tool_call_response(arguments))
    provider = OpenAIProvider(
        api_key="ollama",
        model="local-model",
        retry_policy=fast_retry_policy(),
    )
    provider._client = fake_chat_client(create)  # type: ignore[assignment]

    _, tool_calls = await provider.chat([Message(role=Role.USER, content="call")])

    assert len(tool_calls) == 1
    assert tool_calls[0].arguments == {}
    assert tool_calls[0].parse_error == "Model trả về tool arguments không hợp lệ."


@pytest.mark.asyncio
async def test_tool_arguments_have_bounded_utf8_size():
    oversized = '{"value":"' + ("x" * MAX_TOOL_ARGUMENT_BYTES) + '"}'
    create = AsyncMock(return_value=tool_call_response(oversized))
    provider = OpenAIProvider(
        api_key="ollama",
        model="local-model",
        retry_policy=fast_retry_policy(),
    )
    provider._client = fake_chat_client(create)  # type: ignore[assignment]

    _, tool_calls = await provider.chat([Message(role=Role.USER, content="call")])

    assert tool_calls[0].arguments == {}
    assert tool_calls[0].parse_error == "Model trả về tool arguments không hợp lệ."


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"request_timeout_seconds": 0}, "request_timeout_seconds"),
        ({"max_retries": 6}, "max_retries"),
        (
            {"base_delay_seconds": 2, "max_delay_seconds": 1},
            "max_delay_seconds",
        ),
    ],
)
def test_retry_policy_rejects_unbounded_or_inconsistent_values(kwargs, message):
    with pytest.raises(ValueError, match=message):
        RetryPolicy(**kwargs)


def test_chat_response_rejects_unbounded_tool_call_batch():
    function = SimpleNamespace(name="safe_tool", arguments="{}")
    calls = [
        SimpleNamespace(id=f"call-{index}", function=function)
        for index in range(MAX_TOOL_CALLS + 1)
    ]
    response = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content=None, tool_calls=calls),
            )
        ]
    )

    with pytest.raises(ProviderError) as exc_info:
        OpenAIProvider._parse_chat_response(response)

    assert exc_info.value.kind == ProviderErrorKind.INVALID_RESPONSE


@pytest.mark.parametrize(
    ("tool_id", "tool_name"),
    [
        ("call", "SECRET CUSTOMER TOOL"),
        ("x" * 129, "safe_tool"),
        (123, "safe_tool"),
    ],
)
def test_chat_response_rejects_invalid_tool_identity(tool_id, tool_name):
    function = SimpleNamespace(name=tool_name, arguments="{}")
    response = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content=None,
                    tool_calls=[SimpleNamespace(id=tool_id, function=function)],
                ),
            )
        ]
    )

    with pytest.raises(ProviderError) as exc_info:
        OpenAIProvider._parse_chat_response(response)

    assert exc_info.value.kind == ProviderErrorKind.INVALID_RESPONSE
