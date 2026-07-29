"""Bounded per-run tool-call and side-effect replay protection."""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

from src.core.types import ToolCall
from src.tools.base import Tool


@dataclass
class RunSafetyGuard:
    """Own receipts that must never leak across independent user runs."""

    max_argument_bytes: int = 64 * 1024
    _tool_call_ids: set[str] = field(default_factory=set, init=False)
    _side_effect_reservations: set[str] = field(default_factory=set, init=False)
    _side_effect_executions: set[str] = field(default_factory=set, init=False)
    _code_owned_read_calls: int = field(default=0, init=False)

    def reset(self) -> None:
        self._tool_call_ids.clear()
        self._side_effect_reservations.clear()
        self._side_effect_executions.clear()
        self._code_owned_read_calls = 0

    def batch_is_bounded(
        self,
        tool_calls: list[ToolCall],
        *,
        max_tool_calls_per_turn: int,
    ) -> bool:
        if len(tool_calls) > max_tool_calls_per_turn:
            return False
        try:
            total_bytes = sum(
                len(
                    json.dumps(
                        tool_call.arguments,
                        ensure_ascii=False,
                        allow_nan=False,
                        separators=(",", ":"),
                    ).encode("utf-8")
                )
                for tool_call in tool_calls
            )
        except (
            OverflowError,
            RecursionError,
            TypeError,
            UnicodeError,
            ValueError,
        ):
            return False
        return total_bytes <= self.max_argument_bytes

    def reserve_tool_call_ids(self, tool_calls: list[ToolCall]) -> bool:
        if any(
            not isinstance(tool_call.id, str)
            or not 1 <= len(tool_call.id) <= 128
            or not isinstance(tool_call.name, str)
            or not 1 <= len(tool_call.name) <= 128
            or not isinstance(tool_call.arguments, dict)
            for tool_call in tool_calls
        ):
            return False
        call_ids = [tool_call.id for tool_call in tool_calls]
        if len(call_ids) != len(set(call_ids)):
            return False
        if any(call_id in self._tool_call_ids for call_id in call_ids):
            return False
        self._tool_call_ids.update(call_ids)
        return True

    @staticmethod
    def _side_effect_fingerprint(
        tool: Tool,
        arguments: dict[str, Any],
    ) -> str:
        guarded_arguments = tool.replay_guard_arguments(deepcopy(arguments))
        if not isinstance(guarded_arguments, dict):
            raise ValueError("Replay guard arguments phải là object.")
        canonical = json.dumps(
            {"tool": tool.name, "arguments": guarded_arguments},
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return hashlib.sha256(canonical).hexdigest()

    def reserve_side_effect(
        self,
        tool: Tool,
        arguments: dict[str, Any],
    ) -> bool:
        fingerprint = self._side_effect_fingerprint(tool, arguments)
        if fingerprint in self._side_effect_reservations:
            return False
        self._side_effect_reservations.add(fingerprint)
        return True

    def consume_side_effect(
        self,
        tool: Tool,
        arguments: dict[str, Any],
    ) -> bool:
        """Atomically consume a prior receipt before awaiting tool execution."""

        fingerprint = self._side_effect_fingerprint(tool, arguments)
        if (
            fingerprint not in self._side_effect_reservations
            or fingerprint in self._side_effect_executions
        ):
            return False
        self._side_effect_executions.add(fingerprint)
        return True

    def can_execute_code_owned_read(self, maximum: int) -> bool:
        return self._code_owned_read_calls < maximum

    def record_code_owned_read(self) -> None:
        self._code_owned_read_calls += 1
