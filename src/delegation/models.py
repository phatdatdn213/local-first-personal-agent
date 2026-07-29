"""Stable contracts for connecting specialist agents to the local assistant."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Protocol

from src.core.types import DataClassification, SessionMode

_AGENT_ID_PATTERN = re.compile(r"^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$")
_PROVIDER_ID_PATTERN = re.compile(r"^[a-z][a-z0-9_.-]{0,63}$")


class ConnectorLocality(str, Enum):
    """Whether a connector stays on-device or sends data off-device."""

    LOCAL = "local"
    REMOTE = "remote"


class ConnectorOperationMode(str, Enum):
    """The only authority contract currently accepted by the gateway."""

    ADVISORY = "advisory"


@dataclass(frozen=True)
class AgentConnectorProfile:
    """Immutable, server-owned security metadata for one connector."""

    agent_id: str
    provider_id: str
    display_name: str
    description: str
    locality: ConnectorLocality = ConnectorLocality.LOCAL
    operation_mode: ConnectorOperationMode = ConnectorOperationMode.ADVISORY
    output_classification: DataClassification = DataClassification.LOCAL_ONLY
    allowed_session_modes: frozenset[SessionMode] = frozenset({SessionMode.LOCAL_ASSISTANT})
    timeout_seconds: float = 30.0
    max_input_chars: int = 12_000
    max_output_chars: int = 12_000

    def __post_init__(self) -> None:
        if (
            not isinstance(self.agent_id, str)
            or len(self.agent_id) > 48
            or not _AGENT_ID_PATTERN.fullmatch(self.agent_id)
        ):
            raise ValueError("agent_id phải là lowercase snake_case, dài tối đa 48 ký tự.")
        if not isinstance(self.provider_id, str) or not _PROVIDER_ID_PATTERN.fullmatch(
            self.provider_id
        ):
            raise ValueError("provider_id không hợp lệ.")
        if (
            not isinstance(self.display_name, str)
            or not self.display_name.strip()
            or self.display_name != self.display_name.strip()
            or len(self.display_name) > 80
        ):
            raise ValueError("display_name không hợp lệ.")
        if (
            not isinstance(self.description, str)
            or not self.description.strip()
            or self.description != self.description.strip()
            or len(self.description) > 500
        ):
            raise ValueError("description không hợp lệ.")
        if not isinstance(self.locality, ConnectorLocality):
            raise TypeError("locality không hợp lệ.")
        if self.operation_mode is not ConnectorOperationMode.ADVISORY:
            raise ValueError("Connector hiện chỉ hỗ trợ operation mode advisory.")
        if not isinstance(self.output_classification, DataClassification):
            raise TypeError("output_classification không hợp lệ.")
        if (
            not isinstance(self.allowed_session_modes, frozenset)
            or not self.allowed_session_modes
            or any(not isinstance(mode, SessionMode) for mode in self.allowed_session_modes)
        ):
            raise TypeError("allowed_session_modes phải là frozenset hợp lệ.")

        if self.locality is ConnectorLocality.LOCAL:
            if self.allowed_session_modes != frozenset({SessionMode.LOCAL_ASSISTANT}):
                raise ValueError("Connector local chỉ được dùng trong local_assistant.")
            if self.output_classification is not DataClassification.LOCAL_ONLY:
                raise ValueError("Connector local phải khai báo output local-only.")
        else:
            if self.allowed_session_modes != frozenset({SessionMode.PUBLIC_RESEARCH}):
                raise ValueError("Connector remote chỉ được dùng trong public_research.")
            if self.output_classification is not DataClassification.PUBLIC:
                raise ValueError("Connector remote chỉ được khai báo output public.")

        if (
            isinstance(self.timeout_seconds, bool)
            or not isinstance(self.timeout_seconds, (int, float))
            or not 0 < float(self.timeout_seconds) <= 120
        ):
            raise ValueError("timeout_seconds phải lớn hơn 0 và không quá 120.")
        for name, value in (
            ("max_input_chars", self.max_input_chars),
            ("max_output_chars", self.max_output_chars),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 100_000:
                raise ValueError(f"{name} phải nằm trong khoảng 1..100000.")

    @classmethod
    def remote(
        cls,
        *,
        agent_id: str,
        provider_id: str,
        display_name: str,
        description: str,
        timeout_seconds: float = 30.0,
        max_input_chars: int = 12_000,
        max_output_chars: int = 12_000,
    ) -> AgentConnectorProfile:
        """Build a remote profile with the only currently safe data boundary."""

        return cls(
            agent_id=agent_id,
            provider_id=provider_id,
            display_name=display_name,
            description=description,
            locality=ConnectorLocality.REMOTE,
            output_classification=DataClassification.PUBLIC,
            allowed_session_modes=frozenset({SessionMode.PUBLIC_RESEARCH}),
            timeout_seconds=timeout_seconds,
            max_input_chars=max_input_chars,
            max_output_chars=max_output_chars,
        )


@dataclass(frozen=True)
class DelegationRequest:
    """Minimal payload crossing the connector boundary."""

    request_id: str
    task: str
    input_classification: DataClassification
    session_mode: SessionMode
    operation_mode: ConnectorOperationMode
    delegation_depth: int


@dataclass(frozen=True)
class DelegationResult:
    """Transport-neutral result returned by a connector or the gateway."""

    success: bool
    output: str = ""
    error: str | None = None
    classification: DataClassification = DataClassification.LOCAL_ONLY
    truncated: bool = False


class AgentConnector(Protocol):
    """A transport adapter implemented by each future specialist agent."""

    @property
    def profile(self) -> AgentConnectorProfile: ...

    async def invoke(self, request: DelegationRequest) -> DelegationResult: ...

    async def close(self) -> None: ...
