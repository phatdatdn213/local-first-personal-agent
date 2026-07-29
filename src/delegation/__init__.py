"""Small public contract for plugging reviewed specialist agents into the app."""

from src.delegation.models import (
    AgentConnector,
    AgentConnectorProfile,
    ConnectorLocality,
    ConnectorOperationMode,
    DelegationRequest,
    DelegationResult,
)
from src.delegation.registry import AgentConnectorRegistry

__all__ = [
    "AgentConnector",
    "AgentConnectorProfile",
    "AgentConnectorRegistry",
    "ConnectorLocality",
    "ConnectorOperationMode",
    "DelegationRequest",
    "DelegationResult",
]
