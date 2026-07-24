"""Context-local proof that a tool call passed the approval boundary."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Iterator

from src.core.approval import RiskLevel


@dataclass(frozen=True)
class ExecutionAuthorization:
    approval_id: str
    risk: RiskLevel
    origin: str


_current_authorization: ContextVar[ExecutionAuthorization | None] = ContextVar(
    "tool_execution_authorization",
    default=None,
)


def current_execution_authorization() -> ExecutionAuthorization | None:
    return _current_authorization.get()


@contextmanager
def execution_authorization(
    authorization: ExecutionAuthorization | None,
) -> Iterator[None]:
    token = _current_authorization.set(authorization)
    try:
        yield
    finally:
        _current_authorization.reset(token)
