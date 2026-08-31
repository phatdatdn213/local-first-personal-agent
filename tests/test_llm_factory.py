"""Tests for LLM factory."""

from typing import Any

import pytest

from src.config.model_baseline import REFERENCE_LOCAL_CHAT_MODEL
from src.config.settings import Settings
from src.llm.factory import (
    OLLAMA_DEFAULT_CHAT,
    create_embedding_provider,
    create_llm_provider,
)
from src.llm.openai import OpenAIProvider


def test_default_local_model_is_the_reference_baseline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LLM_MODEL", raising=False)
    settings = Settings(_env_file=None)

    llm = create_llm_provider(settings)

    assert settings.llm_model == "qwen2.5:3b-instruct"
    assert OLLAMA_DEFAULT_CHAT == REFERENCE_LOCAL_CHAT_MODEL
    assert llm._model == REFERENCE_LOCAL_CHAT_MODEL


def test_ollama_provider():
    settings = Settings(
        _env_file=None,
        llm_provider="ollama",
        llm_model="llama3.2",
        llm_temperature=0.25,
        ollama_base_url="http://localhost:11434/v1",
        embedding_model="nomic-embed-text",
    )
    llm = create_llm_provider(settings)
    assert isinstance(llm, OpenAIProvider)
    assert llm._base_url == "http://localhost:11434/v1"
    assert llm._model == "llama3.2"
    assert llm._temperature == 0.25

    emb = create_embedding_provider(settings)
    assert emb._base_url == "http://localhost:11434/v1"
    assert emb._model == "nomic-embed-text"


def test_ollama_never_reuses_cloud_api_key() -> None:
    settings = Settings(
        _env_file=None,
        llm_provider="ollama",
        openai_api_key="CLOUD-SECRET-MUST-NOT-REACH-LOCAL-PROCESS",
    )

    llm = create_llm_provider(settings)
    embedding = create_embedding_provider(settings)

    assert llm._api_key == "ollama"
    assert embedding._api_key == "ollama"


def test_loopback_provider_transport_disables_proxy_and_redirects(
    monkeypatch: pytest.MonkeyPatch,
):
    http_calls: list[dict[str, Any]] = []
    sdk_calls: list[dict[str, Any]] = []
    client_marker = object()

    def fake_http_client(**kwargs: Any) -> object:
        http_calls.append(kwargs)
        return client_marker

    class FakeAsyncOpenAI:
        def __init__(self, **kwargs: Any) -> None:
            sdk_calls.append(kwargs)

    monkeypatch.setattr("src.llm.transport.httpx.AsyncClient", fake_http_client)
    monkeypatch.setattr("src.llm.openai.AsyncOpenAI", FakeAsyncOpenAI)
    monkeypatch.setattr("src.llm.embeddings.AsyncOpenAI", FakeAsyncOpenAI)
    base_url = "http://localhost:11434/v1"

    llm = create_llm_provider(
        Settings(
            _env_file=None,
            llm_provider="ollama",
            ollama_base_url=base_url,
        )
    )
    embedding = create_embedding_provider(
        Settings(
            _env_file=None,
            llm_provider="ollama",
            ollama_base_url=base_url,
        )
    )

    llm._get_client()
    embedding._get_client()

    assert len(http_calls) == 2
    assert all(call["trust_env"] is False for call in http_calls)
    assert all(call["follow_redirects"] is False for call in http_calls)
    assert all(call["http_client"] is client_marker for call in sdk_calls)


def test_openai_provider():
    settings = Settings(
        _env_file=None,
        llm_provider="openai",
        openai_api_key="sk-test",
        llm_model="gpt-4o-mini",
        allow_remote_llm=True,
    )
    llm = create_llm_provider(settings)
    assert llm._base_url is None
    assert settings.llm_configured


def test_openai_provider_is_disabled_by_default():
    settings = Settings(
        _env_file=None,
        llm_provider="openai",
        openai_api_key="sk-test",
        llm_model="gpt-4o-mini",
        allow_remote_llm=False,
    )
    assert not settings.llm_configured
    with pytest.raises(ValueError, match="remote bị tắt"):
        create_llm_provider(settings)


def test_openai_uses_cloud_defaults_when_only_provider_changes():
    settings = Settings(
        _env_file=None,
        llm_provider="openai",
        openai_api_key="sk-test",
        allow_remote_llm=True,
    )
    llm = create_llm_provider(settings)
    embedding = create_embedding_provider(settings)
    assert llm._model == "gpt-4o-mini"
    assert embedding._model == "text-embedding-3-small"


def test_unknown_provider_fails_closed():
    settings = Settings(_env_file=None, llm_provider="unknown")
    with pytest.raises(ValueError, match="không hỗ trợ"):
        create_llm_provider(settings)


def test_remote_ollama_compatible_endpoint_needs_explicit_opt_in():
    settings = Settings(
        _env_file=None,
        llm_provider="ollama",
        ollama_base_url="https://remote.example/v1",
        allow_remote_llm=False,
    )
    assert not settings.llm_is_local
    assert not settings.llm_configured
    with pytest.raises(ValueError, match="không phải loopback"):
        create_llm_provider(settings)


def test_factory_passes_bounded_retry_settings_to_provider():
    settings = Settings(
        _env_file=None,
        llm_provider="ollama",
        llm_request_timeout_seconds=12,
        llm_max_retries=1,
        llm_retry_base_delay_seconds=0.1,
        llm_retry_max_delay_seconds=0.5,
    )

    provider = create_llm_provider(settings)

    assert provider._retry_policy.request_timeout_seconds == 12
    assert provider._retry_policy.max_retries == 1
    assert provider._retry_policy.max_delay_seconds == 0.5


def test_settings_reject_inverted_retry_delays():
    with pytest.raises(ValueError, match="MAX_DELAY"):
        Settings(
            _env_file=None,
            llm_retry_base_delay_seconds=2,
            llm_retry_max_delay_seconds=1,
        )


@pytest.mark.parametrize("temperature", [-0.01, 2.01])
def test_settings_rejects_temperature_outside_supported_range(temperature: float) -> None:
    with pytest.raises(ValueError):
        Settings(_env_file=None, llm_temperature=temperature)
