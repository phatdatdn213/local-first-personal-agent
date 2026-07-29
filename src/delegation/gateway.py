"""Security and quota boundary for all specialist-agent calls."""

from __future__ import annotations

import asyncio
import re
import uuid
from collections import deque
from contextvars import ContextVar

from src.core.approval import RiskLevel
from src.core.execution import current_execution_authorization
from src.core.types import DataClassification, SessionMode
from src.delegation.models import (
    AgentConnectorProfile,
    ConnectorLocality,
    DelegationRequest,
    DelegationResult,
)
from src.delegation.registry import AgentConnectorRegistry

_MAX_DELEGATION_DEPTH = 1
_MAX_CONSUMED_APPROVAL_IDS = 4_096
_APPROVAL_ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")
_active_delegation_depth: ContextVar[int] = ContextVar(
    "active_delegation_depth",
    default=0,
)


def _more_restrictive_classification(
    declared: DataClassification,
    actual: DataClassification,
) -> DataClassification:
    if declared is DataClassification.LOCAL_ONLY or actual is DataClassification.LOCAL_ONLY:
        return DataClassification.LOCAL_ONLY
    return DataClassification.PUBLIC


class DelegationGateway:
    """Resolve exact connector IDs and enforce one-hop, data and size limits."""

    def __init__(self, registry: AgentConnectorRegistry) -> None:
        if not isinstance(registry, AgentConnectorRegistry):
            raise TypeError("registry không hợp lệ.")
        registry.seal()
        self._registry = registry
        self._closed = False
        self._resources_closed = False
        self._lifecycle_lock = asyncio.Lock()
        self._consumed_approval_ids: set[str] = set()
        self._consumed_approval_order: deque[str] = deque()

    @property
    def profiles(self) -> tuple[AgentConnectorProfile, ...]:
        return self._registry.list_profiles()

    @property
    def is_closed(self) -> bool:
        return self._closed

    def _consume_approval_id(self, approval_id: str) -> bool:
        if (
            not isinstance(approval_id, str)
            or not _APPROVAL_ID_PATTERN.fullmatch(approval_id)
            or approval_id in self._consumed_approval_ids
        ):
            return False
        if len(self._consumed_approval_order) >= _MAX_CONSUMED_APPROVAL_IDS:
            expired_id = self._consumed_approval_order.popleft()
            self._consumed_approval_ids.remove(expired_id)
        self._consumed_approval_order.append(approval_id)
        self._consumed_approval_ids.add(approval_id)
        return True

    async def invoke(
        self,
        *,
        agent_id: str,
        task: str,
    ) -> DelegationResult:
        if self._closed or self._registry.is_closed:
            return DelegationResult(
                success=False,
                error="Agent connector gateway đã đóng.",
                classification=DataClassification.LOCAL_ONLY,
            )
        if not isinstance(agent_id, str) or not agent_id:
            raise TypeError("agent_id không hợp lệ.")
        if not isinstance(task, str) or not task.strip():
            raise ValueError("task không được để trống.")

        connector = self._registry.get(agent_id)
        profile = self._registry.get_profile(agent_id)
        if connector is None or profile is None:
            return DelegationResult(
                success=False,
                error="Agent connector không khả dụng.",
                classification=DataClassification.LOCAL_ONLY,
            )
        expected_risk = (
            RiskLevel.EXTERNAL
            if profile.locality is ConnectorLocality.REMOTE
            else RiskLevel.PRIVILEGED
        )
        authorization = current_execution_authorization()
        arguments = {"task": task}
        if (
            authorization is None
            or authorization.risk is not expected_risk
            or authorization.origin != "interactive"
            or not authorization.matches(f"delegate_agent_{agent_id}", arguments)
            or not isinstance(authorization.session_mode, SessionMode)
            or not isinstance(
                authorization.context_classification,
                DataClassification,
            )
            or authorization.session_mode not in profile.allowed_session_modes
        ):
            return DelegationResult(
                success=False,
                error="Thiếu bằng chứng approval cho Agent connector gateway.",
                classification=DataClassification.LOCAL_ONLY,
            )
        input_classification = authorization.context_classification
        session_mode = authorization.session_mode
        if (
            profile.locality is ConnectorLocality.LOCAL
            and input_classification is not DataClassification.LOCAL_ONLY
        ):
            return DelegationResult(
                success=False,
                error="Connector local yêu cầu context local-only.",
                classification=DataClassification.LOCAL_ONLY,
            )
        if (
            profile.locality is ConnectorLocality.REMOTE
            and input_classification is DataClassification.LOCAL_ONLY
        ):
            return DelegationResult(
                success=False,
                error="Dữ liệu local-only không được gửi tới Agent remote.",
                classification=DataClassification.LOCAL_ONLY,
            )
        delegation_depth = _active_delegation_depth.get()
        if delegation_depth >= _MAX_DELEGATION_DEPTH:
            return DelegationResult(
                success=False,
                error="Delegation chỉ được phép một hop.",
                classification=input_classification,
            )
        if len(task) > profile.max_input_chars:
            return DelegationResult(
                success=False,
                error="Task vượt quá quota đầu vào của Agent connector.",
                classification=input_classification,
            )

        async with self._lifecycle_lock:
            if self._closed or self._registry.is_closed:
                return DelegationResult(
                    success=False,
                    error="Agent connector gateway đã đóng.",
                    classification=DataClassification.LOCAL_ONLY,
                )
            if not self._consume_approval_id(authorization.approval_id):
                return DelegationResult(
                    success=False,
                    error="Approval cho Agent connector không hợp lệ hoặc đã được dùng.",
                    classification=DataClassification.LOCAL_ONLY,
                )
            try:
                current_profile = connector.profile
            except Exception:
                current_profile = None
            if current_profile != profile:
                return DelegationResult(
                    success=False,
                    error="Agent connector profile đã thay đổi sau khi đăng ký.",
                    classification=DataClassification.LOCAL_ONLY,
                )
            request = DelegationRequest(
                request_id=uuid.uuid4().hex,
                task=task,
                input_classification=input_classification,
                session_mode=session_mode,
                operation_mode=profile.operation_mode,
                delegation_depth=delegation_depth + 1,
            )
            depth_token = _active_delegation_depth.set(delegation_depth + 1)
            try:
                async with asyncio.timeout(float(profile.timeout_seconds)):
                    result = await connector.invoke(request)
            except TimeoutError:
                return DelegationResult(
                    success=False,
                    error="Agent connector đã hết thời gian chờ.",
                    classification=profile.output_classification,
                )
            except Exception:
                return DelegationResult(
                    success=False,
                    error="Agent connector thực thi thất bại.",
                    classification=profile.output_classification,
                )
            finally:
                _active_delegation_depth.reset(depth_token)

        if (
            not isinstance(result, DelegationResult)
            or not isinstance(result.success, bool)
            or not isinstance(result.output, str)
            or (result.error is not None and not isinstance(result.error, str))
            or not isinstance(result.classification, DataClassification)
            or not isinstance(result.truncated, bool)
        ):
            return DelegationResult(
                success=False,
                error="Agent connector trả về kết quả không hợp lệ.",
                classification=profile.output_classification,
            )

        classification = _more_restrictive_classification(
            profile.output_classification,
            result.classification,
        )
        if not result.success:
            return DelegationResult(
                success=False,
                error="Agent connector không hoàn thành nhiệm vụ.",
                classification=classification,
                truncated=result.truncated,
            )

        output = result.output
        truncated = result.truncated
        if len(output) > profile.max_output_chars:
            output = output[: profile.max_output_chars] + "\n[output truncated]"
            truncated = True
        return DelegationResult(
            success=True,
            output=output,
            classification=classification,
            truncated=truncated,
        )

    async def close(self) -> None:
        async with self._lifecycle_lock:
            self._closed = True
            if self._resources_closed:
                return
            await self._registry.close()
            self._resources_closed = True
