"""LLM & embedding factory."""

from __future__ import annotations

from src.config.model_baseline import REFERENCE_LOCAL_CHAT_MODEL
from src.config.settings import Settings
from src.llm.embeddings import EmbeddingProvider
from src.llm.openai import OpenAIProvider
from src.llm.provider import LLMProvider
from src.llm.resilience import RetryPolicy

OLLAMA_DEFAULT_EMBEDDING = "nomic-embed-text"
OLLAMA_DEFAULT_CHAT = REFERENCE_LOCAL_CHAT_MODEL
OPENAI_DEFAULT_EMBEDDING = "text-embedding-3-small"
OPENAI_DEFAULT_CHAT = "gpt-4o-mini"


def _retry_policy(settings: Settings) -> RetryPolicy:
    return RetryPolicy(
        request_timeout_seconds=settings.llm_request_timeout_seconds,
        max_retries=settings.llm_max_retries,
        base_delay_seconds=settings.llm_retry_base_delay_seconds,
        max_delay_seconds=settings.llm_retry_max_delay_seconds,
    )


def create_llm_provider(settings: Settings) -> LLMProvider:
    retry_policy = _retry_policy(settings)
    if settings.llm_provider == "ollama":
        if not settings.llm_is_local and not settings.allow_remote_llm:
            raise ValueError(
                "OLLAMA_BASE_URL không phải loopback. Cần xác nhận rõ trước khi dùng model remote."
            )
        return OpenAIProvider(
            api_key="ollama",
            model=settings.llm_model or OLLAMA_DEFAULT_CHAT,
            base_url=settings.ollama_base_url,
            retry_policy=retry_policy,
            temperature=settings.llm_temperature,
        )
    if settings.llm_provider == "openai":
        if not settings.allow_remote_llm:
            raise ValueError(
                "OpenAI remote bị tắt. Chỉ bật ALLOW_REMOTE_LLM sau khi xác nhận dữ liệu được phép."
            )
        model = (
            OPENAI_DEFAULT_CHAT if settings.llm_model == OLLAMA_DEFAULT_CHAT else settings.llm_model
        )
        return OpenAIProvider(
            api_key=settings.openai_api_key,
            model=model,
            retry_policy=retry_policy,
            temperature=settings.llm_temperature,
        )
    raise ValueError(f"LLM provider không hỗ trợ: {settings.llm_provider}")


def create_embedding_provider(settings: Settings) -> EmbeddingProvider:
    retry_policy = _retry_policy(settings)
    if settings.llm_provider == "ollama":
        if not settings.llm_is_local and not settings.allow_remote_llm:
            raise ValueError(
                "OLLAMA_BASE_URL không phải loopback. Cần xác nhận rõ trước khi dùng embedding remote."
            )
        return EmbeddingProvider(
            api_key="ollama",
            model=settings.embedding_model or OLLAMA_DEFAULT_EMBEDDING,
            base_url=settings.ollama_base_url,
            retry_policy=retry_policy,
        )
    if settings.llm_provider == "openai":
        if not settings.allow_remote_llm:
            raise ValueError(
                "OpenAI remote bị tắt. Chỉ bật ALLOW_REMOTE_LLM sau khi xác nhận dữ liệu được phép."
            )
        model = (
            OPENAI_DEFAULT_EMBEDDING
            if settings.embedding_model == OLLAMA_DEFAULT_EMBEDDING
            else settings.embedding_model
        )
        return EmbeddingProvider(
            api_key=settings.openai_api_key,
            model=model,
            retry_policy=retry_policy,
        )
    raise ValueError(f"Embedding provider không hỗ trợ: {settings.llm_provider}")
