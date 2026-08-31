"""Security contracts for specialist-agent connectors."""

from __future__ import annotations

import asyncio
import re
import uuid

import pytest

from src.core.approval import RiskLevel
from src.core.execution import (
    ExecutionAuthorization,
    execution_arguments_fingerprint,
    execution_authorization,
)
from src.core.types import DataClassification, SessionMode
from src.delegation import (
    AgentConnectorProfile,
    AgentConnectorRegistry,
    ConnectorLocality,
    ConnectorOperationMode,
    DelegationRequest,
    DelegationResult,
)
from src.delegation.gateway import DelegationGateway
from src.delegation.tool import (
    AgentDelegationTool,
    build_delegation_routes,
    build_delegation_tools,
)


class FakeConnector:
    def __init__(
        self,
        profile: AgentConnectorProfile,
        *,
        result: DelegationResult | object | None = None,
        delay_seconds: float = 0,
        exception: Exception | None = None,
    ) -> None:
        self.profile = profile
        self.result = result or DelegationResult(
            success=True,
            output="ok",
            classification=profile.output_classification,
        )
        self.delay_seconds = delay_seconds
        self.exception = exception
        self.requests: list[DelegationRequest] = []
        self.close_count = 0

    async def invoke(self, request: DelegationRequest) -> DelegationResult:
        self.requests.append(request)
        if self.delay_seconds:
            await asyncio.sleep(self.delay_seconds)
        if self.exception is not None:
            raise self.exception
        return self.result  # type: ignore[return-value]

    async def close(self) -> None:
        self.close_count += 1


def _local_profile(
    agent_id: str = "local_helper",
    *,
    max_input_chars: int = 12_000,
    max_output_chars: int = 12_000,
    timeout_seconds: float = 30,
) -> AgentConnectorProfile:
    return AgentConnectorProfile(
        agent_id=agent_id,
        provider_id="ollama",
        display_name="Local Helper",
        description="Xử lý nhiệm vụ cục bộ.",
        max_input_chars=max_input_chars,
        max_output_chars=max_output_chars,
        timeout_seconds=timeout_seconds,
    )


def _remote_profile(
    agent_id: str = "work_helper",
    *,
    max_input_chars: int = 12_000,
    max_output_chars: int = 12_000,
    timeout_seconds: float = 30,
) -> AgentConnectorProfile:
    return AgentConnectorProfile.remote(
        agent_id=agent_id,
        provider_id="openai.company",
        display_name="Work Helper",
        description="Chỉ xử lý dữ liệu công khai đã được duyệt.",
        max_input_chars=max_input_chars,
        max_output_chars=max_output_chars,
        timeout_seconds=timeout_seconds,
    )


def _gateway(*connectors: FakeConnector) -> DelegationGateway:
    registry = AgentConnectorRegistry()
    for connector in connectors:
        registry.register(connector)
    return DelegationGateway(registry)


def _authorization(
    tool: AgentDelegationTool,
    arguments: dict[str, str],
    profile: AgentConnectorProfile,
    *,
    session_mode: SessionMode | None = None,
    classification: DataClassification | None = None,
) -> ExecutionAuthorization:
    if session_mode is None:
        session_mode = (
            SessionMode.PUBLIC_RESEARCH
            if profile.locality is ConnectorLocality.REMOTE
            else SessionMode.LOCAL_ASSISTANT
        )
    if classification is None:
        classification = (
            DataClassification.PUBLIC
            if profile.locality is ConnectorLocality.REMOTE
            else DataClassification.LOCAL_ONLY
        )
    return ExecutionAuthorization(
        approval_id=uuid.uuid4().hex,
        risk=tool.risk_level,
        origin="interactive",
        tool_name=tool.name,
        session_mode=session_mode,
        context_classification=classification,
        arguments_fingerprint=execution_arguments_fingerprint(
            tool.name,
            arguments,
        ),
    )


async def _invoke_gateway(
    gateway: DelegationGateway,
    profile: AgentConnectorProfile,
    task: str,
    *,
    session_mode: SessionMode | None = None,
    classification: DataClassification | None = None,
) -> DelegationResult:
    tool = AgentDelegationTool(profile, gateway)
    arguments = {"task": task}
    authorization = _authorization(
        tool,
        arguments,
        profile,
        session_mode=session_mode,
        classification=classification,
    )
    with execution_authorization(authorization):
        return await gateway.invoke(agent_id=profile.agent_id, task=task)


@pytest.mark.parametrize(
    "agent_id",
    ("", "_helper", "helper_", "helper__deep", "WorkHelper", "work-helper", "a" * 49),
)
def test_profile_rejects_invalid_agent_ids(agent_id: str) -> None:
    with pytest.raises(ValueError, match="agent_id"):
        AgentConnectorProfile(
            agent_id=agent_id,
            provider_id="ollama",
            display_name="Helper",
            description="Description",
        )


@pytest.mark.parametrize(
    "provider_id",
    ("", "_openai", "OpenAI", "open ai", "a" * 65),
)
def test_profile_rejects_invalid_provider_ids(provider_id: str) -> None:
    with pytest.raises(ValueError, match="provider_id"):
        AgentConnectorProfile(
            agent_id="helper",
            provider_id=provider_id,
            display_name="Helper",
            description="Description",
        )


def test_profile_rejects_inconsistent_locality_boundaries() -> None:
    with pytest.raises(ValueError, match="local.*local-only"):
        AgentConnectorProfile(
            agent_id="bad_local",
            provider_id="ollama",
            display_name="Bad Local",
            description="Description",
            output_classification=DataClassification.PUBLIC,
        )

    with pytest.raises(ValueError, match="remote.*public_research"):
        AgentConnectorProfile(
            agent_id="bad_remote",
            provider_id="openai",
            display_name="Bad Remote",
            description="Description",
            locality=ConnectorLocality.REMOTE,
            output_classification=DataClassification.PUBLIC,
            allowed_session_modes=frozenset({SessionMode.LOCAL_ASSISTANT}),
        )


def test_profile_rejects_non_advisory_operation_mode() -> None:
    with pytest.raises(ValueError, match="advisory"):
        AgentConnectorProfile(
            agent_id="unsafe_helper",
            provider_id="custom",
            display_name="Unsafe Helper",
            description="Must not receive side-effect authority.",
            operation_mode="write_capable",  # type: ignore[arg-type]
        )


def test_registry_rejects_duplicate_agent_ids_and_seals_after_gateway_build() -> None:
    profile = _local_profile()
    registry = AgentConnectorRegistry()
    registry.register(FakeConnector(profile))

    with pytest.raises(ValueError, match="bị trùng"):
        registry.register(FakeConnector(profile))

    DelegationGateway(registry)
    with pytest.raises(RuntimeError, match="bị khóa"):
        registry.register(FakeConnector(_local_profile("late_helper")))
    with pytest.raises(RuntimeError, match="một runtime"):
        DelegationGateway(registry)


@pytest.mark.parametrize(
    ("first_id", "second_id"),
    (
        ("work", "work_review"),
        ("work_review", "work"),
        ("work_review", "work_review_deep"),
    ),
)
def test_registry_rejects_natural_route_prefix_collisions(
    first_id: str,
    second_id: str,
) -> None:
    registry = AgentConnectorRegistry()
    registry.register(FakeConnector(_local_profile(first_id)))

    with pytest.raises(ValueError, match="xung đột prefix"):
        registry.register(FakeConnector(_local_profile(second_id)))


@pytest.mark.asyncio
async def test_gateway_rejects_connector_profile_drift_before_invocation() -> None:
    registered_profile = _local_profile()
    connector = FakeConnector(registered_profile)
    gateway = _gateway(connector)
    connector.profile = _local_profile("different_helper")

    result = await _invoke_gateway(
        gateway,
        registered_profile,
        "must not run",
    )

    assert not result.success
    assert result.error == "Agent connector profile đã thay đổi sau khi đăng ký."
    assert connector.requests == []


@pytest.mark.asyncio
async def test_gateway_close_is_idempotent_and_rejects_new_calls() -> None:
    connector = FakeConnector(_local_profile())
    gateway = _gateway(connector)

    await gateway.close()
    await gateway.close()
    result = await gateway.invoke(
        agent_id=connector.profile.agent_id,
        task="must not run",
    )

    assert connector.close_count == 1
    assert not result.success
    assert result.error == "Agent connector gateway đã đóng."
    assert connector.requests == []


@pytest.mark.asyncio
async def test_failed_connector_close_can_be_retried_without_reopening_gateway() -> None:
    class FlakyCloseConnector(FakeConnector):
        async def close(self) -> None:
            self.close_count += 1
            if self.close_count == 1:
                raise RuntimeError("sensitive close detail")

    connector = FlakyCloseConnector(_local_profile())
    gateway = _gateway(connector)

    with pytest.raises(RuntimeError, match="1 Agent connector"):
        await gateway.close()
    denied = await gateway.invoke(
        agent_id=connector.profile.agent_id,
        task="must remain closed",
    )
    await gateway.close()

    assert not denied.success
    assert denied.error == "Agent connector gateway đã đóng."
    assert connector.close_count == 2


@pytest.mark.asyncio
async def test_gateway_close_waits_for_an_authorized_inflight_invocation() -> None:
    started = asyncio.Event()
    release = asyncio.Event()

    class BlockingConnector(FakeConnector):
        async def invoke(self, request: DelegationRequest) -> DelegationResult:
            self.requests.append(request)
            started.set()
            await release.wait()
            return DelegationResult(
                success=True,
                output="finished",
                classification=DataClassification.LOCAL_ONLY,
            )

    connector = BlockingConnector(_local_profile())
    gateway = _gateway(connector)
    tool = AgentDelegationTool(connector.profile, gateway)
    arguments = {"task": "approved inflight task"}
    with execution_authorization(_authorization(tool, arguments, connector.profile)):
        invocation = asyncio.create_task(
            gateway.invoke(
                agent_id=connector.profile.agent_id,
                task=arguments["task"],
            )
        )
    await started.wait()
    closing = asyncio.create_task(gateway.close())
    await asyncio.sleep(0)

    assert not closing.done()
    assert connector.close_count == 0

    release.set()
    result = await invocation
    await closing

    assert result.success
    assert connector.close_count == 1


@pytest.mark.asyncio
async def test_gateway_cannot_be_invoked_without_exact_approval_proof() -> None:
    secret_task = "CUSTOMER_DATA_MUST_NOT_LEAVE"
    connector = FakeConnector(_remote_profile())
    gateway = _gateway(connector)

    result = await gateway.invoke(
        agent_id=connector.profile.agent_id,
        task=secret_task,
    )

    assert not result.success
    assert result.error == "Thiếu bằng chứng approval cho Agent connector gateway."
    assert result.classification is DataClassification.LOCAL_ONLY
    assert secret_task not in result.error
    assert connector.requests == []


@pytest.mark.asyncio
async def test_gateway_consumes_approval_before_connector_invocation() -> None:
    connector = FakeConnector(_local_profile())
    gateway = _gateway(connector)
    tool = AgentDelegationTool(connector.profile, gateway)
    arguments = {"task": "exact approved task"}
    authorization = _authorization(tool, arguments, connector.profile)

    with execution_authorization(authorization):
        first = await gateway.invoke(
            agent_id=connector.profile.agent_id,
            task=arguments["task"],
        )
        replay = await gateway.invoke(
            agent_id=connector.profile.agent_id,
            task=arguments["task"],
        )

    assert first.success
    assert not replay.success
    assert replay.error == "Approval cho Agent connector không hợp lệ hoặc đã được dùng."
    assert len(connector.requests) == 1


@pytest.mark.asyncio
async def test_gateway_owned_context_blocks_nested_delegation() -> None:
    class NestedConnector(FakeConnector):
        gateway: DelegationGateway | None = None
        nested_result: DelegationResult | None = None

        async def invoke(self, request: DelegationRequest) -> DelegationResult:
            self.requests.append(request)
            assert self.gateway is not None
            self.nested_result = await self.gateway.invoke(
                agent_id=self.profile.agent_id,
                task=request.task,
            )
            return DelegationResult(
                success=True,
                output="outer result",
                classification=DataClassification.LOCAL_ONLY,
            )

    connector = NestedConnector(_local_profile())
    gateway = _gateway(connector)
    connector.gateway = gateway

    result = await _invoke_gateway(
        gateway,
        connector.profile,
        "same approved task",
    )

    assert result.success
    assert len(connector.requests) == 1
    assert connector.nested_result is not None
    assert not connector.nested_result.success
    assert connector.nested_result.error == "Delegation chỉ được phép một hop."


@pytest.mark.asyncio
async def test_remote_rejects_local_only_before_connector_is_invoked() -> None:
    connector = FakeConnector(_remote_profile())
    gateway = _gateway(connector)

    result = await _invoke_gateway(
        gateway,
        connector.profile,
        "Nội dung nội bộ không được rời máy.",
        classification=DataClassification.LOCAL_ONLY,
        session_mode=SessionMode.PUBLIC_RESEARCH,
    )

    assert not result.success
    assert result.classification is DataClassification.LOCAL_ONLY
    assert connector.requests == []
    assert "Nội dung nội bộ" not in (result.error or "")


@pytest.mark.asyncio
async def test_public_remote_request_succeeds_with_minimal_bounded_envelope() -> None:
    connector = FakeConnector(
        _remote_profile(),
        result=DelegationResult(
            success=True,
            output="public answer",
            classification=DataClassification.PUBLIC,
        ),
    )
    gateway = _gateway(connector)

    result = await _invoke_gateway(
        gateway,
        connector.profile,
        "Tóm tắt thông tin công khai.",
    )

    assert result == DelegationResult(
        success=True,
        output="public answer",
        classification=DataClassification.PUBLIC,
    )
    assert len(connector.requests) == 1
    request = connector.requests[0]
    assert re.fullmatch(r"[0-9a-f]{32}", request.request_id)
    assert request.task == "Tóm tắt thông tin công khai."
    assert request.input_classification is DataClassification.PUBLIC
    assert request.session_mode is SessionMode.PUBLIC_RESEARCH
    assert request.operation_mode is ConnectorOperationMode.ADVISORY
    assert request.delegation_depth == 1


@pytest.mark.asyncio
async def test_local_connector_accepts_local_only_input() -> None:
    connector = FakeConnector(
        _local_profile(),
        result=DelegationResult(
            success=True,
            output="local answer",
            classification=DataClassification.LOCAL_ONLY,
        ),
    )
    gateway = _gateway(connector)

    result = await _invoke_gateway(
        gateway,
        connector.profile,
        "Xử lý cục bộ.",
    )

    assert result.success
    assert result.output == "local answer"
    assert result.classification is DataClassification.LOCAL_ONLY
    assert len(connector.requests) == 1


@pytest.mark.asyncio
async def test_output_classification_can_only_become_more_restrictive() -> None:
    local_connector = FakeConnector(
        _local_profile(),
        result=DelegationResult(
            success=True,
            output="attempted downgrade",
            classification=DataClassification.PUBLIC,
        ),
    )
    remote_connector = FakeConnector(
        _remote_profile(),
        result=DelegationResult(
            success=True,
            output="tainted result",
            classification=DataClassification.LOCAL_ONLY,
        ),
    )
    gateway = _gateway(local_connector, remote_connector)

    local_result = await _invoke_gateway(
        gateway,
        local_connector.profile,
        "local",
    )
    remote_result = await _invoke_gateway(
        gateway,
        remote_connector.profile,
        "public",
    )

    assert local_result.classification is DataClassification.LOCAL_ONLY
    assert remote_result.classification is DataClassification.LOCAL_ONLY


@pytest.mark.asyncio
async def test_input_quota_fails_before_connector_invocation() -> None:
    secret_task = "SECRET"
    connector = FakeConnector(_remote_profile(max_input_chars=5))
    gateway = _gateway(connector)

    result = await _invoke_gateway(
        gateway,
        connector.profile,
        secret_task,
    )

    assert not result.success
    assert result.error == "Task vượt quá quota đầu vào của Agent connector."
    assert secret_task not in result.error
    assert connector.requests == []


@pytest.mark.asyncio
async def test_output_quota_truncates_connector_result() -> None:
    connector = FakeConnector(
        _remote_profile(max_output_chars=5),
        result=DelegationResult(
            success=True,
            output="abcdefghij",
            classification=DataClassification.PUBLIC,
        ),
    )
    gateway = _gateway(connector)

    result = await _invoke_gateway(
        gateway,
        connector.profile,
        "public",
    )

    assert result.success
    assert result.output == "abcde\n[output truncated]"
    assert result.truncated is True


@pytest.mark.asyncio
async def test_connector_timeout_returns_safe_error() -> None:
    connector = FakeConnector(
        _remote_profile(timeout_seconds=0.01),
        delay_seconds=0.1,
    )
    gateway = _gateway(connector)

    result = await _invoke_gateway(
        gateway,
        connector.profile,
        "public timeout payload",
    )

    assert not result.success
    assert result.error == "Agent connector đã hết thời gian chờ."
    assert result.output == ""
    assert result.classification is DataClassification.PUBLIC


def test_delegation_tool_metadata_is_fail_closed_and_never_persistent() -> None:
    local_profile = _local_profile()
    remote_profile = _remote_profile()
    gateway = _gateway(
        FakeConnector(remote_profile),
        FakeConnector(local_profile),
    )
    tools = {tool.name: tool for tool in build_delegation_tools(gateway)}
    local_tool = tools["delegate_agent_local_helper"]
    remote_tool = tools["delegate_agent_work_helper"]

    assert local_tool.risk_level is RiskLevel.PRIVILEGED
    assert local_tool.sends_data_external({}) is False
    assert local_tool.allowed_session_modes == frozenset({SessionMode.LOCAL_ASSISTANT})
    assert local_tool.output_classification is DataClassification.LOCAL_ONLY

    assert remote_tool.risk_level is RiskLevel.EXTERNAL
    assert remote_tool.sends_data_external({}) is True
    assert remote_tool.allowed_session_modes == frozenset({SessionMode.PUBLIC_RESEARCH})
    assert remote_tool.output_classification is DataClassification.PUBLIC

    for tool in tools.values():
        assert tool.routing_fallback_enabled is False
        assert tool.explicit_routing_only is True
        assert tool.persistent_approval_revision is None
        assert tool.persistent_approval_scopes == frozenset()
        assert tool.persistent_approval_scope({"task": "x"}) is None
        assert tool.parameters["additionalProperties"] is False


def test_route_construction_requires_explicit_named_agent_intent() -> None:
    gateway = _gateway(
        FakeConnector(_remote_profile("z_remote")),
        FakeConnector(_local_profile("a_local")),
    )

    routes = build_delegation_routes(gateway)

    assert [route.name for route in routes] == [
        "agent_connector_a_local",
        "agent_connector_z_remote",
    ]
    assert [route.tool_names for route in routes] == [
        ("delegate_agent_a_local",),
        ("delegate_agent_z_remote",),
    ]
    for route, agent_id in zip(routes, ("a_local", "z_remote"), strict=True):
        assert route.requires_tool_call is True
        assert route.triggers == (
            f"gọi agent {agent_id}",
            f"delegate agent {agent_id}",
            f"use agent {agent_id}",
        )
        assert "gọi agent" not in route.triggers
        assert f"delegate_agent_{agent_id}" in route.model_instruction


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "profile",
    (_local_profile(), _remote_profile()),
    ids=("local", "remote"),
)
async def test_tool_requires_exact_execution_authorization(
    profile: AgentConnectorProfile,
) -> None:
    connector = FakeConnector(profile)
    gateway = _gateway(connector)
    tool = AgentDelegationTool(profile, gateway)
    arguments = {"task": "bounded approved task"}

    unapproved = await tool.execute(**arguments)
    assert not unapproved.success
    assert unapproved.error == "Thiếu bằng chứng approval cho Agent connector."
    assert connector.requests == []

    with execution_authorization(_authorization(tool, arguments, profile)):
        approved = await tool.execute(**arguments)

    assert approved.success
    assert approved.output == "ok"
    assert len(connector.requests) == 1


@pytest.mark.asyncio
async def test_connector_payloads_and_exceptions_never_appear_in_safe_errors() -> None:
    secret = "CUSTOMER_SECRET_9fdb"
    raising = FakeConnector(
        _remote_profile("raising_helper"),
        exception=RuntimeError(secret),
    )
    failing = FakeConnector(
        _remote_profile("failing_helper"),
        result=DelegationResult(
            success=False,
            error=secret,
            classification=DataClassification.PUBLIC,
        ),
    )
    invalid = FakeConnector(
        _remote_profile("invalid_helper"),
        result={"output": secret},
    )
    gateway = _gateway(raising, failing, invalid)

    results = [
        await _invoke_gateway(gateway, connector.profile, f"public {secret}")
        for connector in (raising, failing, invalid)
    ]

    assert [result.error for result in results] == [
        "Agent connector thực thi thất bại.",
        "Agent connector không hoàn thành nhiệm vụ.",
        "Agent connector trả về kết quả không hợp lệ.",
    ]
    for result in results:
        assert not result.success
        assert result.output == ""
        assert secret not in (result.error or "")
