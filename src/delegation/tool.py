"""Tool adapters that keep delegation subordinate to existing approval policy."""

from __future__ import annotations

from typing import Any

from src.core.approval import RiskLevel
from src.core.execution import current_execution_authorization
from src.core.tool_routing import ToolRoute
from src.core.types import DataClassification, SessionMode, ToolResult
from src.delegation.gateway import DelegationGateway
from src.delegation.models import AgentConnectorProfile, ConnectorLocality
from src.tools.base import Tool


class AgentDelegationTool(Tool):
    """Expose exactly one immutable connector as one approval-gated tool."""

    routing_fallback_enabled = False
    explicit_routing_only = True

    def __init__(
        self,
        profile: AgentConnectorProfile,
        gateway: DelegationGateway,
    ) -> None:
        self._profile = profile
        self._gateway = gateway
        self.name = f"delegate_agent_{profile.agent_id}"
        self.description = (
            f"Xin đúng một kết quả tư vấn từ {profile.display_name}; Agent đích "
            f"không được nhận quyền thực thi của Agent chính. {profile.description}"
        )
        self.parameters = {
            "type": "object",
            "properties": {
                "task": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": profile.max_input_chars,
                    "description": "Nhiệm vụ chính xác sẽ gửi cho Agent đích.",
                }
            },
            "required": ["task"],
            "additionalProperties": False,
        }
        self.risk_level = (
            RiskLevel.EXTERNAL
            if profile.locality is ConnectorLocality.REMOTE
            else RiskLevel.PRIVILEGED
        )
        self.output_classification = profile.output_classification
        self.external_data_transfer = profile.locality is ConnectorLocality.REMOTE
        self.allowed_session_modes = profile.allowed_session_modes

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        return f"agent:{self._profile.agent_id}:provider:{self._profile.provider_id}"

    async def execute(self, **kwargs: Any) -> ToolResult:
        expected_session_mode = (
            SessionMode.PUBLIC_RESEARCH
            if self._profile.locality is ConnectorLocality.REMOTE
            else SessionMode.LOCAL_ASSISTANT
        )
        expected_classification = (
            DataClassification.PUBLIC
            if self._profile.locality is ConnectorLocality.REMOTE
            else DataClassification.LOCAL_ONLY
        )
        authorization = current_execution_authorization()
        if (
            authorization is None
            or authorization.risk is not self.risk_level
            or authorization.origin != "interactive"
            or not authorization.matches(self.name, kwargs)
            or authorization.session_mode is not expected_session_mode
            or authorization.context_classification is not expected_classification
        ):
            return ToolResult(
                success=False,
                output="",
                error="Thiếu bằng chứng approval cho Agent connector.",
                classification=self.output_classification,
            )

        task = kwargs.get("task")
        if not isinstance(task, str):
            return ToolResult(
                success=False,
                output="",
                error="Task của Agent connector không hợp lệ.",
                classification=self.output_classification,
            )
        result = await self._gateway.invoke(
            agent_id=self._profile.agent_id,
            task=task,
        )
        return ToolResult(
            success=result.success,
            output=result.output,
            error=result.error,
            classification=result.classification,
            truncated=result.truncated,
        )


def build_delegation_tools(
    gateway: DelegationGateway,
) -> tuple[AgentDelegationTool, ...]:
    """Build the complete immutable tool snapshot for a gateway."""

    return tuple(AgentDelegationTool(profile, gateway) for profile in gateway.profiles)


def build_delegation_routes(
    gateway: DelegationGateway,
) -> tuple[ToolRoute, ...]:
    """Create narrow, explicit intent routes; connectors never join fallback."""

    return tuple(
        ToolRoute(
            name=f"agent_connector_{profile.agent_id}",
            tool_names=(f"delegate_agent_{profile.agent_id}",),
            triggers=(
                f"gọi agent {profile.agent_id}",
                f"delegate agent {profile.agent_id}",
                f"use agent {profile.agent_id}",
            ),
            model_instruction=(
                f"Người dùng yêu cầu gọi Agent '{profile.agent_id}'. "
                f"Hãy gọi đúng tool delegate_agent_{profile.agent_id} với toàn bộ "
                "nhiệm vụ cần ủy quyền trong trường task; không tự nhận là Agent đích."
            ),
            requires_tool_call=True,
        )
        for profile in gateway.profiles
    )
