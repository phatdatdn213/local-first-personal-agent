"""Exact-allowlist registry for specialist-agent connectors."""

from __future__ import annotations

import asyncio

from src.delegation.models import AgentConnector, AgentConnectorProfile

_MAX_CONNECTORS = 32
_CONNECTOR_CLOSE_TIMEOUT_SECONDS = 10.0


def _routing_tokens(agent_id: str) -> tuple[str, ...]:
    return tuple(part for part in agent_id.split("_") if part)


def _has_routing_prefix_collision(left: str, right: str) -> bool:
    left_tokens = _routing_tokens(left)
    right_tokens = _routing_tokens(right)
    shorter = min(len(left_tokens), len(right_tokens))
    return left_tokens[:shorter] == right_tokens[:shorter]


class AgentConnectorRegistry:
    """Register connectors before runtime, then expose an immutable snapshot."""

    def __init__(self) -> None:
        self._connectors: dict[str, AgentConnector] = {}
        self._profiles: dict[str, AgentConnectorProfile] = {}
        self._sealed = False
        self._closed = False
        self._closed_agent_ids: set[str] = set()
        self._close_lock = asyncio.Lock()

    @property
    def is_closed(self) -> bool:
        return self._closed

    def register(self, connector: AgentConnector) -> None:
        if self._sealed or self._closed:
            raise RuntimeError("Agent connector registry đã bị khóa.")
        profile = getattr(connector, "profile", None)
        if not isinstance(profile, AgentConnectorProfile):
            raise TypeError("Connector phải cung cấp AgentConnectorProfile hợp lệ.")
        if profile.agent_id in self._connectors:
            raise ValueError(f"Agent connector bị trùng: {profile.agent_id}")
        if any(
            _has_routing_prefix_collision(profile.agent_id, registered_id)
            for registered_id in self._connectors
        ):
            raise ValueError("agent_id xung đột prefix với route của Agent connector đã đăng ký.")
        if len(self._connectors) >= _MAX_CONNECTORS:
            raise ValueError(f"Chỉ được đăng ký tối đa {_MAX_CONNECTORS} Agent connector.")
        if not callable(getattr(connector, "invoke", None)) or not callable(
            getattr(connector, "close", None)
        ):
            raise TypeError("Connector chưa triển khai đầy đủ invoke/close.")
        self._connectors[profile.agent_id] = connector
        self._profiles[profile.agent_id] = profile

    def seal(self) -> None:
        if self._closed:
            raise RuntimeError("Agent connector registry đã đóng.")
        if self._sealed:
            raise RuntimeError("Agent connector registry đã được gắn vào một runtime.")
        self._sealed = True

    def get(self, agent_id: str) -> AgentConnector | None:
        return self._connectors.get(agent_id)

    def get_profile(self, agent_id: str) -> AgentConnectorProfile | None:
        return self._profiles.get(agent_id)

    def list_profiles(self) -> tuple[AgentConnectorProfile, ...]:
        return tuple(self._profiles[agent_id] for agent_id in sorted(self._profiles))

    @staticmethod
    async def _close_connector(connector: AgentConnector) -> None:
        async with asyncio.timeout(_CONNECTOR_CLOSE_TIMEOUT_SECONDS):
            await connector.close()

    async def close(self) -> None:
        async with self._close_lock:
            if self._closed:
                return
            pending = tuple(
                (agent_id, connector)
                for agent_id, connector in self._connectors.items()
                if agent_id not in self._closed_agent_ids
            )
            results = await asyncio.gather(
                *(self._close_connector(connector) for _, connector in pending),
                return_exceptions=True,
            )
            failures = 0
            for (agent_id, _), result in zip(pending, results, strict=True):
                if isinstance(result, BaseException):
                    failures += 1
                else:
                    self._closed_agent_ids.add(agent_id)
            self._closed = len(self._closed_agent_ids) == len(self._connectors)
            if failures:
                raise RuntimeError(f"Không thể đóng an toàn {failures} Agent connector.")
