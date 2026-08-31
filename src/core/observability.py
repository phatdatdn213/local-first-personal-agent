"""Payload-free correlation for local logs."""

from __future__ import annotations

import hashlib
import logging
import re
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from time import monotonic
from typing import Any, Iterator

logger = logging.getLogger("src.observability")

_SAFE_TEXT = re.compile(r"^[A-Za-z0-9_.:/{}-]{1,128}$")
_SAFE_TOOL = re.compile(r"^[a-z][a-z0-9_.-]{0,63}$")
_SAFE_ERROR_TYPE = re.compile(r"^[A-Z][A-Za-z0-9]{0,63}(?:Error|Exception|Timeout)$")
_ALLOWED_METADATA = {
    "action_id",
    "attempt",
    "count",
    "duration_ms",
    "error_type",
    "finished",
    "method",
    "origin",
    "outcome",
    "parse_recovered",
    "persistent",
    "provider",
    "requested_mode",
    "risk",
    "route",
    "status",
    "status_code",
    "step",
    "tool",
}


@dataclass(frozen=True)
class OperationContext:
    trace_id: str
    run_id: str | None = None
    session_ref: str | None = None


_current_context: ContextVar[OperationContext | None] = ContextVar(
    "agent_operation_context",
    default=None,
)


def new_correlation_id() -> str:
    return uuid.uuid4().hex


def session_reference(session_id: str) -> str:
    """Return a non-capability identifier suitable for logs."""

    return hashlib.sha256(session_id.encode("utf-8")).hexdigest()[:12]


def current_context() -> OperationContext | None:
    return _current_context.get()


@contextmanager
def operation_context(
    *,
    run_id: str | None = None,
    session_ref: str | None = None,
) -> Iterator[OperationContext]:
    """Create or enrich a trace without accepting a client-provided trace ID."""

    previous = _current_context.get()
    context = OperationContext(
        trace_id=previous.trace_id if previous else new_correlation_id(),
        run_id=run_id if run_id is not None else (previous.run_id if previous else None),
        session_ref=(
            session_ref if session_ref is not None else (previous.session_ref if previous else None)
        ),
    )
    token = _current_context.set(context)
    try:
        yield context
    finally:
        _current_context.reset(token)


class EventTimer:
    def __init__(self) -> None:
        self._started = monotonic()

    @property
    def elapsed_ms(self) -> int:
        return max(0, round((monotonic() - self._started) * 1000))


def _safe_value(key: str, value: Any) -> str | int | float | bool:
    if key in {"finished", "persistent"}:
        return value if isinstance(value, bool) else "redacted"
    if key in {
        "attempt",
        "count",
        "duration_ms",
        "parse_recovered",
        "status_code",
        "step",
    }:
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0:
            return round(value, 3) if isinstance(value, float) else value
        return "redacted"
    if (
        key == "status"
        and isinstance(value, str)
        and value
        in {
            "ok",
            "error",
            "failed",
            "rejected",
            "degraded",
            "pending",
            "completed",
            "cancelled",
            "running",
        }
    ):
        return value
    if (
        key == "outcome"
        and isinstance(value, str)
        and value
        in {
            "allow",
            "deny",
            "require_approval",
            "approved",
            "rejected",
        }
    ):
        return value
    if (
        key == "risk"
        and isinstance(value, str)
        and value
        in {
            "unknown",
            "read_only",
            "local_write",
            "external",
            "destructive",
            "privileged",
        }
    ):
        return value
    if (
        key == "origin"
        and isinstance(value, str)
        and value in {"interactive", "background", "api", "cli", "telegram"}
    ):
        return value
    if (
        key == "method"
        and isinstance(value, str)
        and value in {"GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"}
    ):
        return value
    if key == "provider" and isinstance(value, str) and value in {"ollama", "openai"}:
        return value
    if (
        key == "requested_mode"
        and isinstance(value, str)
        and value in {"local_assistant", "public_research", "invalid"}
    ):
        return value
    if key == "tool" and isinstance(value, str) and _SAFE_TOOL.fullmatch(value):
        return value
    if key == "error_type" and isinstance(value, str) and _SAFE_ERROR_TYPE.fullmatch(value):
        return value
    if key == "action_id" and isinstance(value, str) and re.fullmatch(r"[0-9a-f]{32}", value):
        return value
    if (
        key == "route"
        and isinstance(value, str)
        and value.startswith("/")
        and _SAFE_TEXT.fullmatch(value)
    ):
        return value
    return "redacted"


def emit_event(event: str, **metadata: Any) -> None:
    """Emit only allowlisted metadata; arbitrary payload fields fail closed."""

    if not _SAFE_TEXT.fullmatch(event):
        raise ValueError("Tên event không hợp lệ.")
    unknown = set(metadata) - _ALLOWED_METADATA
    if unknown:
        raise ValueError("Event metadata chứa field không được phép.")
    context = _current_context.get()
    trace_id = context.trace_id if context else new_correlation_id()
    fields: list[tuple[str, str | int | float | bool]] = [
        ("event", event),
        ("trace_id", trace_id),
    ]
    if context and context.run_id:
        fields.append(("run_id", context.run_id))
    if context and context.session_ref:
        fields.append(("session_ref", context.session_ref))
    fields.extend(
        (key, _safe_value(key, value))
        for key, value in sorted(metadata.items())
        if value is not None
    )
    logger.info(" ".join(f"{key}={value}" for key, value in fields))
