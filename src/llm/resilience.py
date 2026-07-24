"""Bounded retries and safe errors shared by LLM-compatible providers."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import Enum
from typing import TypeVar

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AuthenticationError,
    BadRequestError,
    PermissionDeniedError,
    RateLimitError,
)

T = TypeVar("T")


class ProviderOperation(str, Enum):
    CHAT = "chat"
    EMBED = "embed"
    EMBED_BATCH = "embed_batch"


class ProviderErrorKind(str, Enum):
    TIMEOUT = "timeout"
    CONNECTION = "connection"
    RATE_LIMIT = "rate_limit"
    AUTHENTICATION = "authentication"
    PERMISSION_DENIED = "permission_denied"
    INVALID_REQUEST = "invalid_request"
    NOT_FOUND = "not_found"
    CONFLICT = "conflict"
    SERVER = "server"
    INVALID_RESPONSE = "invalid_response"
    UNKNOWN = "unknown"


_SAFE_MESSAGES: dict[ProviderErrorKind, str] = {
    ProviderErrorKind.TIMEOUT: "Model provider phản hồi quá thời gian cho phép.",
    ProviderErrorKind.CONNECTION: "Không thể kết nối tới model provider.",
    ProviderErrorKind.RATE_LIMIT: "Model provider đang giới hạn tần suất yêu cầu.",
    ProviderErrorKind.AUTHENTICATION: "Model provider từ chối thông tin xác thực.",
    ProviderErrorKind.PERMISSION_DENIED: "Model provider từ chối quyền truy cập.",
    ProviderErrorKind.INVALID_REQUEST: "Model provider từ chối yêu cầu không hợp lệ.",
    ProviderErrorKind.NOT_FOUND: "Model hoặc endpoint được cấu hình không tồn tại.",
    ProviderErrorKind.CONFLICT: "Model provider tạm thời không thể xử lý yêu cầu.",
    ProviderErrorKind.SERVER: "Model provider gặp lỗi nội bộ.",
    ProviderErrorKind.INVALID_RESPONSE: "Model provider trả về phản hồi không hợp lệ.",
    ProviderErrorKind.UNKNOWN: "Không thể hoàn tất yêu cầu tới model provider.",
}

_RETRYABLE_KINDS = {
    ProviderErrorKind.TIMEOUT,
    ProviderErrorKind.CONNECTION,
    ProviderErrorKind.RATE_LIMIT,
    ProviderErrorKind.CONFLICT,
    ProviderErrorKind.SERVER,
}


class ProviderError(RuntimeError):
    """Public provider failure that never includes request or response payloads."""

    def __init__(
        self,
        kind: ProviderErrorKind,
        operation: ProviderOperation,
        *,
        attempts: int,
    ) -> None:
        self.kind = kind
        self.operation = operation
        self.attempts = attempts
        self.retryable = kind in _RETRYABLE_KINDS
        super().__init__(_SAFE_MESSAGES[kind])

    @property
    def safe_message(self) -> str:
        return str(self)


@dataclass(frozen=True)
class RetryPolicy:
    """Finite per-attempt timeout and retry budget."""

    request_timeout_seconds: float = 60.0
    max_retries: int = 2
    base_delay_seconds: float = 0.25
    max_delay_seconds: float = 2.0

    def __post_init__(self) -> None:
        if not 0 < self.request_timeout_seconds <= 600:
            raise ValueError("request_timeout_seconds must be in (0, 600]")
        if not 0 <= self.max_retries <= 5:
            raise ValueError("max_retries must be in [0, 5]")
        if not 0 <= self.base_delay_seconds <= 60:
            raise ValueError("base_delay_seconds must be in [0, 60]")
        if not self.base_delay_seconds <= self.max_delay_seconds <= 60:
            raise ValueError("max_delay_seconds must be between base_delay_seconds and 60")

    def delay_after_failure(self, failed_attempt: int) -> float:
        delay = self.base_delay_seconds * (2.0 ** (failed_attempt - 1))
        return min(delay, self.max_delay_seconds)


def classify_provider_error(
    error: Exception,
    operation: ProviderOperation,
    *,
    attempts: int,
) -> ProviderError:
    """Map SDK/runtime failures to a payload-free public taxonomy."""

    if isinstance(error, ProviderError):
        return ProviderError(error.kind, operation, attempts=attempts)
    if isinstance(error, (APITimeoutError, TimeoutError)):
        return ProviderError(ProviderErrorKind.TIMEOUT, operation, attempts=attempts)
    if isinstance(error, RateLimitError):
        return ProviderError(ProviderErrorKind.RATE_LIMIT, operation, attempts=attempts)
    if isinstance(error, AuthenticationError):
        return ProviderError(
            ProviderErrorKind.AUTHENTICATION,
            operation,
            attempts=attempts,
        )
    if isinstance(error, PermissionDeniedError):
        return ProviderError(
            ProviderErrorKind.PERMISSION_DENIED,
            operation,
            attempts=attempts,
        )
    if isinstance(error, BadRequestError):
        return ProviderError(
            ProviderErrorKind.INVALID_REQUEST,
            operation,
            attempts=attempts,
        )
    if isinstance(error, APIConnectionError):
        return ProviderError(
            ProviderErrorKind.CONNECTION,
            operation,
            attempts=attempts,
        )
    if isinstance(error, APIStatusError):
        status_code = error.status_code
        if status_code == 408:
            kind = ProviderErrorKind.TIMEOUT
        elif status_code == 409:
            kind = ProviderErrorKind.CONFLICT
        elif status_code == 429:
            kind = ProviderErrorKind.RATE_LIMIT
        elif status_code == 401:
            kind = ProviderErrorKind.AUTHENTICATION
        elif status_code == 403:
            kind = ProviderErrorKind.PERMISSION_DENIED
        elif status_code == 404:
            kind = ProviderErrorKind.NOT_FOUND
        elif status_code >= 500:
            kind = ProviderErrorKind.SERVER
        elif status_code >= 400:
            kind = ProviderErrorKind.INVALID_REQUEST
        else:
            kind = ProviderErrorKind.UNKNOWN
        return ProviderError(kind, operation, attempts=attempts)
    return ProviderError(ProviderErrorKind.UNKNOWN, operation, attempts=attempts)


async def execute_with_retry(
    request: Callable[[], Awaitable[T]],
    *,
    operation: ProviderOperation,
    policy: RetryPolicy,
) -> T:
    """Execute one provider operation within a finite retry/timeout budget."""

    for attempt in range(1, policy.max_retries + 2):
        try:
            async with asyncio.timeout(policy.request_timeout_seconds):
                return await request()
        except Exception as error:
            provider_error = classify_provider_error(
                error,
                operation,
                attempts=attempt,
            )
            if not provider_error.retryable or attempt > policy.max_retries:
                # Suppress the SDK exception because its message/body may contain
                # provider payloads. The public taxonomy is deliberately sufficient.
                raise provider_error from None
            delay = policy.delay_after_failure(attempt)
            if delay:
                await asyncio.sleep(delay)

    raise AssertionError("retry loop exhausted without returning or raising")
