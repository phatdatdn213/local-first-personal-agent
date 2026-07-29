"""Context-local proof that a tool call passed the approval boundary."""

from __future__ import annotations

import hashlib
import json
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Iterator

from src.core.approval import RiskLevel
from src.core.types import DataClassification, SessionMode


def execution_arguments_fingerprint(
    tool_name: str,
    arguments: dict[str, Any],
) -> str:
    payload = json.dumps(
        {"tool": tool_name, "arguments": arguments},
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


@dataclass(frozen=True)
class ExecutionAuthorization:
    approval_id: str
    risk: RiskLevel
    origin: str
    tool_name: str
    session_mode: SessionMode
    context_classification: DataClassification
    arguments_fingerprint: str

    def matches(self, tool_name: str, arguments: dict[str, Any]) -> bool:
        if self.tool_name != tool_name:
            return False
        try:
            expected = execution_arguments_fingerprint(tool_name, arguments)
        except (TypeError, ValueError):
            return False
        return self.arguments_fingerprint == expected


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
