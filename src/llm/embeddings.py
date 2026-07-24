"""OpenAI embeddings provider."""

from __future__ import annotations

import math
from typing import Any

from openai import AsyncOpenAI

from src.llm.resilience import (
    ProviderError,
    ProviderErrorKind,
    ProviderOperation,
    RetryPolicy,
    execute_with_retry,
)
from src.llm.transport import create_loopback_http_client


class EmbeddingProvider:
    def __init__(
        self,
        api_key: str,
        model: str = "text-embedding-3-small",
        base_url: str | None = None,
        retry_policy: RetryPolicy | None = None,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._base_url = base_url
        self._retry_policy = retry_policy or RetryPolicy()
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

    async def embed(self, text: str) -> list[float]:
        async def request() -> list[float]:
            response = await self._get_client().embeddings.create(
                model=self._model,
                input=text,
            )
            vectors = self._parse_embedding_response(
                response,
                expected_count=1,
                operation=ProviderOperation.EMBED,
            )
            return vectors[0]

        return await execute_with_retry(
            request,
            operation=ProviderOperation.EMBED,
            policy=self._retry_policy,
        )

    async def embed_batch(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []

        async def request() -> list[list[float]]:
            response = await self._get_client().embeddings.create(
                model=self._model,
                input=texts,
            )
            return self._parse_embedding_response(
                response,
                expected_count=len(texts),
                operation=ProviderOperation.EMBED_BATCH,
            )

        return await execute_with_retry(
            request,
            operation=ProviderOperation.EMBED_BATCH,
            policy=self._retry_policy,
        )

    @staticmethod
    def _parse_embedding_response(
        response: Any,
        *,
        expected_count: int,
        operation: ProviderOperation,
    ) -> list[list[float]]:
        try:
            data = response.data
            if len(data) != expected_count:
                raise ValueError("unexpected embedding count")
            vectors = [item.embedding for item in data]
            if any(
                not isinstance(vector, list)
                or not vector
                or any(
                    isinstance(value, bool)
                    or not isinstance(value, (int, float))
                    or not math.isfinite(value)
                    for value in vector
                )
                for vector in vectors
            ):
                raise ValueError("invalid embedding vector")
        except (AttributeError, TypeError, ValueError) as error:
            raise ProviderError(
                ProviderErrorKind.INVALID_RESPONSE,
                operation,
                attempts=1,
            ) from error
        return vectors
