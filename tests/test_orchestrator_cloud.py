"""Strict validation tests for the local Orchestrator bridge DTO."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.integrations.orchestrator_cloud import (
    OrchestratorCloudBridgeError,
    SubprocessOrchestratorCloudBridge,
    _validate_handoff_data,
    _validate_review_item,
    _validate_review_page,
    _validate_status_data,
)


def _failed_handoff(reason: object = "web_research_unavailable") -> dict[str, object]:
    return {
        "execution_id": "a" * 32,
        "execution_mode": "manual",
        "execution_channel": "manual",
        "state": "failed",
        "workflow": "public_research",
        "requested_action": "read",
        "step_id": "s1",
        "completed_steps": 0,
        "total_steps": 1,
        "prompt": None,
        "result": None,
        "failure_reason": reason,
    }


def _review_item(**changes: object) -> dict[str, object]:
    value: dict[str, object] = {
        "execution_id": "a" * 32,
        "state": "waiting_for_user",
        "workflow": "public_research",
        "execution_mode": "manual",
        "execution_channel": "manual",
        "created_at": "2026-08-10T08:00:00+00:00",
        "updated_at": "2026-08-10T08:01:00+00:00",
        "failure_code": None,
    }
    value.update(changes)
    return value


def test_bridge_accepts_only_the_bounded_failure_reason_contract() -> None:
    value = _failed_handoff()

    assert _validate_handoff_data(value) == value


@pytest.mark.parametrize("value", [False, 0, 0.9, 601, "180"])
def test_bridge_rejects_invalid_local_execution_timeout(value: object) -> None:
    with pytest.raises(ValueError, match="local_timeout_seconds không hợp lệ"):
        SubprocessOrchestratorCloudBridge(
            Path("unused-because-timeout-is-rejected-first"),
            local_timeout_seconds=value,  # type: ignore[arg-type]
        )


@pytest.mark.asyncio
async def test_knowledge_answer_cannot_use_generic_manual_bridge() -> None:
    class RecordingBridge(SubprocessOrchestratorCloudBridge):
        def __init__(self) -> None:
            self.calls = 0

        async def _invoke(
            self,
            payload: dict[str, object],
            *,
            timeout_seconds: float | None = None,
        ) -> dict[str, object]:
            del payload, timeout_seconds
            self.calls += 1
            return {}

    bridge = RecordingBridge()
    with pytest.raises(ValueError, match="không hỗ trợ Manual hoặc Cloud"):
        await bridge.start(
            client_request_id="4" * 32,
            objective="Câu hỏi local",
            constraints=(),
            workflow="knowledge_answer",
        )
    assert bridge.calls == 0


def test_bridge_status_v3_requires_exact_local_workflow_contract() -> None:
    value = {
        "available": True,
        "manual_available": True,
        "local_available": True,
        "local_workflows": ["language_practice"],
        "api_available": False,
        "message": "Manual và local sẵn sàng.",
    }

    assert _validate_status_data(value) == value
    assert _validate_status_data(
        {
            **value,
            "local_workflows": [
                "language_practice",
                "email_draft",
                "learning_plan",
                "knowledge_answer",
            ],
        }
    )["local_workflows"] == [
        "language_practice",
        "email_draft",
        "learning_plan",
        "knowledge_answer",
    ]
    for invalid in (
        {**value, "local_workflows": ["public_research"]},
        {**value, "local_workflows": ["language_practice", "language_practice"]},
        {**value, "local_available": False},
        {**value, "internal_provider": "must-not-cross"},
    ):
        with pytest.raises(
            OrchestratorCloudBridgeError,
            match="orchestrator_bridge_invalid_response",
        ):
            _validate_status_data(invalid)


def test_review_contract_accepts_only_bounded_payload_free_metadata() -> None:
    item = _review_item()
    page = {
        "schema_version": "specialist_lifecycle_page.v1",
        "items": [item],
        "state_filter": None,
        "limit": 20,
        "offset": 0,
        "next_offset": None,
    }
    detail = {
        **item,
        "schema_version": "specialist_lifecycle_detail.v1",
        "requested_action": "read",
        "step_id": "s1",
        "attempt_count": 0,
        "completed_steps": 0,
        "total_steps": 1,
        "is_terminal": False,
    }

    assert _validate_review_page(page) == page
    assert _validate_review_item(detail, detail=True) == detail
    for invalid in (
        {**item, "prompt": "MUST_NOT_CROSS"},
        {**item, "state": "needs_review"},
        {**item, "created_at": "not-a-time"},
        {**item, "failure_code": "Unsafe Code"},
    ):
        with pytest.raises(
            OrchestratorCloudBridgeError,
            match="orchestrator_bridge_invalid_response",
        ):
            _validate_review_item(invalid, detail=False)


def test_review_page_rejects_unbounded_or_mismatched_filter() -> None:
    item = _review_item()
    base = {
        "schema_version": "specialist_lifecycle_page.v1",
        "items": [item],
        "state_filter": None,
        "limit": 20,
        "offset": 0,
        "next_offset": None,
    }
    for invalid in (
        {**base, "limit": 51},
        {**base, "offset": 10_001},
        {**base, "state_filter": "needs_review"},
        {**base, "next_offset": 20},
        {**base, "raw_result": "MUST_NOT_CROSS"},
    ):
        with pytest.raises(
            OrchestratorCloudBridgeError,
            match="orchestrator_bridge_invalid_response",
        ):
            _validate_review_page(invalid)


@pytest.mark.asyncio
async def test_review_bridge_uses_exact_v3_read_only_operations() -> None:
    item = _review_item()
    page = {
        "schema_version": "specialist_lifecycle_page.v1",
        "items": [item],
        "state_filter": None,
        "limit": 20,
        "offset": 0,
        "next_offset": None,
    }
    detail = {
        **item,
        "schema_version": "specialist_lifecycle_detail.v1",
        "requested_action": "read",
        "step_id": "s1",
        "attempt_count": 0,
        "completed_steps": 0,
        "total_steps": 1,
        "is_terminal": False,
    }

    class RecordingBridge(SubprocessOrchestratorCloudBridge):
        def __init__(self) -> None:
            self.payloads: list[dict[str, object]] = []

        async def _invoke(
            self,
            payload: dict[str, object],
            *,
            timeout_seconds: float | None = None,
        ) -> dict[str, object]:
            del timeout_seconds
            self.payloads.append(payload)
            return detail if payload["operation"] == "get_execution_review" else page

    bridge = RecordingBridge()

    assert (await bridge.list_executions(state=None, limit=20, offset=0)) == page
    assert await bridge.get_execution_review("a" * 32) == detail
    assert bridge.payloads == [
        {
            "schema_version": "cloud_handoff_bridge_request.v3",
            "operation": "list_executions",
            "state": None,
            "limit": 20,
            "offset": 0,
        },
        {
            "schema_version": "cloud_handoff_bridge_request.v3",
            "operation": "get_execution_review",
            "execution_id": "a" * 32,
        },
    ]


def test_bridge_rejects_mismatched_execution_mode_channel_pairs() -> None:
    for execution_mode, execution_channel in (
        ("manual", "local"),
        ("manual", "cloud"),
        ("api", "manual"),
    ):
        with pytest.raises(
            OrchestratorCloudBridgeError,
            match="orchestrator_bridge_invalid_response",
        ):
            _validate_handoff_data(
                {
                    **_failed_handoff("cloud_advisory_failed"),
                    "execution_mode": execution_mode,
                    "execution_channel": execution_channel,
                }
            )


@pytest.mark.parametrize(
    "value",
    [
        _failed_handoff(None),
        _failed_handoff("internal_provider_exception"),
        {**_failed_handoff(), "failure_reason": {"detail": "unsafe"}},
        {
            **_failed_handoff(),
            "state": "completed",
            "result": {},
            "failure_reason": None,
        },
    ],
)
def test_bridge_rejects_missing_unknown_or_state_mismatched_failure_reasons(
    value: dict[str, object],
) -> None:
    with pytest.raises(
        OrchestratorCloudBridgeError,
        match="orchestrator_bridge_invalid_response",
    ):
        _validate_handoff_data(value)


@pytest.mark.parametrize(
    "value",
    [
        {
            **_failed_handoff(),
            "execution_id": "not-an-id",
        },
        {
            **_failed_handoff(),
            "workflow": "public_research_then_email_draft",
            "requested_action": "draft",
            "total_steps": 2,
        },
        {
            **_failed_handoff(),
            "completed_steps": True,
        },
        {
            **_failed_handoff(),
            "execution_channel": {"unsafe": True},
        },
        {
            **_failed_handoff(),
            "workflow": ["public_research"],
        },
        {
            **_failed_handoff(),
            "state": "prepared",
            "prompt": "Prompt",
            "completed_steps": 1,
        },
        {
            **_failed_handoff(),
            "internal_plan": {"must_not": "cross boundary"},
        },
    ],
)
def test_bridge_rejects_invalid_progress_ids_and_extra_internal_fields(
    value: dict[str, object],
) -> None:
    with pytest.raises(
        OrchestratorCloudBridgeError,
        match="orchestrator_bridge_invalid_response",
    ):
        _validate_handoff_data(value)


@pytest.mark.asyncio
async def test_bridge_rejects_retired_combined_workflow_before_subprocess() -> None:
    class RecordingBridge(SubprocessOrchestratorCloudBridge):
        def __init__(self) -> None:
            self.payloads: list[dict[str, object]] = []

        async def _invoke(self, payload: dict[str, object]) -> dict[str, object]:
            self.payloads.append(payload)
            return {}

    bridge = RecordingBridge()

    with pytest.raises(ValueError, match="workflow không hợp lệ"):
        await bridge.start(
            client_request_id="e" * 32,
            objective="Nghiên cứu rồi soạn email",
            constraints=(),
            workflow="public_research_then_email_draft",
            recipient="Chị An",
        )

    assert bridge.payloads == []


@pytest.mark.asyncio
async def test_bridge_v3_uses_execution_ids_and_explicit_workflow_recipient() -> None:
    response = {
        "execution_id": "c" * 32,
        "execution_mode": "manual",
        "execution_channel": "manual",
        "state": "prepared",
        "workflow": "email_draft",
        "requested_action": "draft",
        "step_id": "s1",
        "completed_steps": 0,
        "total_steps": 1,
        "prompt": "Bounded prompt",
        "result": None,
        "failure_reason": None,
    }

    class RecordingBridge(SubprocessOrchestratorCloudBridge):
        def __init__(self) -> None:
            self.payloads: list[dict[str, object]] = []
            self.timeouts: list[float | None] = []

        async def _invoke(
            self,
            payload: dict[str, object],
            *,
            timeout_seconds: float | None = None,
        ) -> dict[str, object]:
            self.payloads.append(payload)
            self.timeouts.append(timeout_seconds)
            return response

    bridge = RecordingBridge()
    await bridge.start(
        client_request_id="d" * 32,
        objective="Soạn email cập nhật tiến độ",
        constraints=("Giọng điệu ngắn gọn",),
        workflow="email_draft",
        recipient="Chị An",
    )
    await bridge.get_execution("c" * 32)
    await bridge.import_manual_result("c" * 32, "{}")

    assert bridge.payloads == [
        {
            "schema_version": "cloud_handoff_bridge_request.v3",
            "operation": "prepare_manual",
            "request_id": "d" * 32,
            "idempotency_key": f"dashboard-cloud:{'d' * 32}",
            "classification_source": "user_confirmed",
            "objective": "Soạn email cập nhật tiến độ",
            "constraints": ["Giọng điệu ngắn gọn"],
            "workflow": "email_draft",
            "recipient": "Chị An",
        },
        {
            "schema_version": "cloud_handoff_bridge_request.v3",
            "operation": "get_execution",
            "execution_id": "c" * 32,
        },
        {
            "schema_version": "cloud_handoff_bridge_request.v3",
            "operation": "import_manual",
            "execution_id": "c" * 32,
            "result_json": "{}",
        },
    ]
    assert bridge.timeouts == [None, None, None]


@pytest.mark.asyncio
async def test_learning_plan_is_an_independent_draft_without_recipient() -> None:
    response = {
        "execution_id": "f" * 32,
        "execution_mode": "manual",
        "execution_channel": "manual",
        "state": "prepared",
        "workflow": "learning_plan",
        "requested_action": "draft",
        "step_id": "s1",
        "completed_steps": 0,
        "total_steps": 1,
        "prompt": "Bounded learning-plan prompt",
        "result": None,
        "failure_reason": None,
    }

    class RecordingBridge(SubprocessOrchestratorCloudBridge):
        def __init__(self) -> None:
            self.payloads: list[dict[str, object]] = []

        async def _invoke(self, payload: dict[str, object]) -> dict[str, object]:
            self.payloads.append(payload)
            return response

    bridge = RecordingBridge()

    prepared = await bridge.start(
        client_request_id="f" * 32,
        objective="Lập lộ trình học phân tích dữ liệu",
        constraints=("Bốn phiên mỗi tuần",),
        workflow="learning_plan",
        recipient=None,
    )

    assert prepared == response
    assert bridge.payloads == [
        {
            "schema_version": "cloud_handoff_bridge_request.v3",
            "operation": "prepare_manual",
            "request_id": "f" * 32,
            "idempotency_key": f"dashboard-cloud:{'f' * 32}",
            "classification_source": "user_confirmed",
            "objective": "Lập lộ trình học phân tích dữ liệu",
            "constraints": ["Bốn phiên mỗi tuần"],
            "workflow": "learning_plan",
            "recipient": None,
        }
    ]


@pytest.mark.asyncio
async def test_non_email_workflows_reject_recipient_before_subprocess() -> None:
    class RecordingBridge(SubprocessOrchestratorCloudBridge):
        def __init__(self) -> None:
            self.payloads: list[dict[str, object]] = []

        async def _invoke(self, payload: dict[str, object]) -> dict[str, object]:
            self.payloads.append(payload)
            return {}

    for workflow in ("public_research", "learning_plan", "language_practice"):
        bridge = RecordingBridge()
        with pytest.raises(ValueError, match="recipient không hợp lệ"):
            await bridge.start(
                client_request_id="b" * 32,
                objective="Mục tiêu public giả lập",
                constraints=(),
                workflow=workflow,
                recipient="Không được phép",
            )
        assert bridge.payloads == []


def test_learning_plan_response_requires_exact_draft_binding() -> None:
    value = {
        "execution_id": "f" * 32,
        "execution_mode": "manual",
        "execution_channel": "manual",
        "state": "completed",
        "workflow": "learning_plan",
        "requested_action": "draft",
        "step_id": "s1",
        "completed_steps": 1,
        "total_steps": 1,
        "prompt": None,
        "result": {"schema_version": "learning_plan_result.v1"},
        "failure_reason": None,
    }

    assert _validate_handoff_data(value) == value
    with pytest.raises(
        OrchestratorCloudBridgeError,
        match="orchestrator_bridge_invalid_response",
    ):
        _validate_handoff_data({**value, "requested_action": "read"})


@pytest.mark.asyncio
async def test_language_practice_is_an_independent_draft_without_recipient() -> None:
    response = {
        "execution_id": "9" * 32,
        "execution_mode": "manual",
        "execution_channel": "manual",
        "state": "prepared",
        "workflow": "language_practice",
        "requested_action": "draft",
        "step_id": "s1",
        "completed_steps": 0,
        "total_steps": 1,
        "prompt": "Bounded language-practice prompt",
        "result": None,
        "failure_reason": None,
    }

    class RecordingBridge(SubprocessOrchestratorCloudBridge):
        def __init__(self) -> None:
            self.payloads: list[dict[str, object]] = []

        async def _invoke(self, payload: dict[str, object]) -> dict[str, object]:
            self.payloads.append(payload)
            return response

    bridge = RecordingBridge()

    prepared = await bridge.start(
        client_request_id="9" * 32,
        objective="Luyện hội thoại tiếng Anh cho tình huống du lịch",
        constraints=("Trình độ hiện tại A2",),
        workflow="language_practice",
        recipient=None,
    )

    assert prepared == response
    assert bridge.payloads == [
        {
            "schema_version": "cloud_handoff_bridge_request.v3",
            "operation": "prepare_manual",
            "request_id": "9" * 32,
            "idempotency_key": f"dashboard-cloud:{'9' * 32}",
            "classification_source": "user_confirmed",
            "objective": "Luyện hội thoại tiếng Anh cho tình huống du lịch",
            "constraints": ["Trình độ hiện tại A2"],
            "workflow": "language_practice",
            "recipient": None,
        }
    ]


@pytest.mark.asyncio
async def test_local_language_practice_uses_exact_v3_operation_and_provenance() -> None:
    response = {
        "execution_id": "8" * 32,
        "execution_mode": "api",
        "execution_channel": "local",
        "state": "completed",
        "workflow": "language_practice",
        "requested_action": "draft",
        "step_id": "s1",
        "completed_steps": 1,
        "total_steps": 1,
        "prompt": None,
        "result": {"schema_version": "language_coach_result.v1"},
        "failure_reason": None,
    }

    class RecordingBridge(SubprocessOrchestratorCloudBridge):
        def __init__(self) -> None:
            self.payloads: list[dict[str, object]] = []
            self.timeouts: list[float | None] = []
            self._local_timeout_seconds = 180.0

        async def _invoke(
            self,
            payload: dict[str, object],
            *,
            timeout_seconds: float | None = None,
        ) -> dict[str, object]:
            self.payloads.append(payload)
            self.timeouts.append(timeout_seconds)
            return response

    bridge = RecordingBridge()

    completed = await bridge.execute_local(
        client_request_id="8" * 32,
        objective="Luyện nói tiếng Anh ở trình độ A2",
        constraints=("Phản hồi ngắn gọn",),
        workflow="language_practice",
    )

    assert completed == response
    assert bridge.payloads == [
        {
            "schema_version": "cloud_handoff_bridge_request.v3",
            "operation": "execute_local",
            "request_id": "8" * 32,
            "idempotency_key": f"dashboard-local:{'8' * 32}",
            "classification_source": "trusted_local_rule",
            "workflow": "language_practice",
            "objective": "Luyện nói tiếng Anh ở trình độ A2",
            "constraints": ["Phản hồi ngắn gọn"],
        }
    ]
    assert bridge.timeouts == [180.0]


@pytest.mark.asyncio
async def test_local_email_draft_uses_recipient_and_exact_v3_operation() -> None:
    response = {
        "execution_id": "6" * 32,
        "execution_mode": "api",
        "execution_channel": "local",
        "state": "completed",
        "workflow": "email_draft",
        "requested_action": "draft",
        "step_id": "s1",
        "completed_steps": 1,
        "total_steps": 1,
        "prompt": None,
        "result": {"schema_version": "email_draft_result.v1"},
        "failure_reason": None,
    }

    class RecordingBridge(SubprocessOrchestratorCloudBridge):
        def __init__(self) -> None:
            self.payloads: list[dict[str, object]] = []
            self._local_timeout_seconds = 180.0

        async def _invoke(
            self,
            payload: dict[str, object],
            *,
            timeout_seconds: float | None = None,
        ) -> dict[str, object]:
            assert timeout_seconds == 180.0
            self.payloads.append(payload)
            return response

    bridge = RecordingBridge()
    completed = await bridge.execute_local(
        client_request_id="6" * 32,
        objective="Soạn email cập nhật lịch họp",
        constraints=("Ngắn gọn",),
        workflow="email_draft",
        recipient="Chị An",
    )

    assert completed == response
    assert bridge.payloads == [
        {
            "schema_version": "cloud_handoff_bridge_request.v3",
            "operation": "execute_local",
            "request_id": "6" * 32,
            "idempotency_key": f"dashboard-local:{'6' * 32}",
            "classification_source": "trusted_local_rule",
            "workflow": "email_draft",
            "objective": "Soạn email cập nhật lịch họp",
            "constraints": ["Ngắn gọn"],
            "recipient": "Chị An",
        }
    ]


@pytest.mark.asyncio
async def test_local_mentor_uses_exact_v3_operation_and_provenance() -> None:
    class RecordingBridge(SubprocessOrchestratorCloudBridge):
        def __init__(self) -> None:
            self.payloads: list[dict[str, object]] = []
            self._local_timeout_seconds = 180.0

        async def _invoke(
            self,
            payload: dict[str, object],
            *,
            timeout_seconds: float | None = None,
        ) -> dict[str, object]:
            assert timeout_seconds == 180.0
            self.payloads.append(payload)
            return {
                "execution_id": "7" * 32,
                "execution_mode": "api",
                "execution_channel": "local",
                "state": "completed",
                "workflow": "learning_plan",
                "requested_action": "draft",
                "step_id": "s1",
                "completed_steps": 1,
                "total_steps": 1,
                "prompt": None,
                "result": {"schema_version": "learning_plan_result.v1"},
                "failure_reason": None,
            }

    bridge = RecordingBridge()

    result = await bridge.execute_local(
        client_request_id="7" * 32,
        objective="Lập kế hoạch học",
        constraints=("Nhịp học do code giới hạn",),
        workflow="learning_plan",
    )

    assert result["execution_channel"] == "local"
    assert bridge.payloads == [
        {
            "schema_version": "cloud_handoff_bridge_request.v3",
            "operation": "execute_local",
            "request_id": "7" * 32,
            "idempotency_key": f"dashboard-local:{'7' * 32}",
            "classification_source": "trusted_local_rule",
            "workflow": "learning_plan",
            "objective": "Lập kế hoạch học",
            "constraints": ["Nhịp học do code giới hạn"],
        }
    ]


@pytest.mark.asyncio
async def test_knowledge_answer_uses_bounded_context_v3_operation() -> None:
    class RecordingBridge(SubprocessOrchestratorCloudBridge):
        def __init__(self) -> None:
            self.payloads: list[dict[str, object]] = []
            self._local_timeout_seconds = 180.0

        async def _invoke(
            self,
            payload: dict[str, object],
            *,
            timeout_seconds: float | None = None,
        ) -> dict[str, object]:
            assert timeout_seconds == 180.0
            self.payloads.append(payload)
            return {
                "execution_id": "5" * 32,
                "execution_mode": "api",
                "execution_channel": "local",
                "state": "completed",
                "workflow": "knowledge_answer",
                "requested_action": "draft",
                "step_id": "s1",
                "completed_steps": 1,
                "total_steps": 1,
                "prompt": None,
                "result": {"schema_version": "knowledge_answer_result.v1"},
                "failure_reason": None,
            }

    bridge = RecordingBridge()
    result = await bridge.execute_knowledge_answer(
        client_request_id="5" * 32,
        question="Nguyên tắc local-first là gì?",
        context_sources=({"source_id": "k1", "content": "Deterministic rule đứng trước model."},),
    )

    assert result["workflow"] == "knowledge_answer"
    assert bridge.payloads == [
        {
            "schema_version": "cloud_handoff_bridge_request.v3",
            "operation": "execute_local",
            "request_id": "5" * 32,
            "idempotency_key": f"dashboard-local:{'5' * 32}",
            "classification_source": "trusted_local_rule",
            "workflow": "knowledge_answer",
            "objective": "Nguyên tắc local-first là gì?",
            "constraints": [
                "LOCAL_CONTEXT_SOURCE_JSON:"
                '{"content":"Deterministic rule đứng trước model.","source_id":"k1"}'
            ],
        }
    ]


def test_language_practice_response_requires_exact_draft_binding() -> None:
    value = {
        "execution_id": "9" * 32,
        "execution_mode": "manual",
        "execution_channel": "manual",
        "state": "completed",
        "workflow": "language_practice",
        "requested_action": "draft",
        "step_id": "s1",
        "completed_steps": 1,
        "total_steps": 1,
        "prompt": None,
        "result": {"schema_version": "language_coach_result.v1"},
        "failure_reason": None,
    }

    assert _validate_handoff_data(value) == value
    with pytest.raises(
        OrchestratorCloudBridgeError,
        match="orchestrator_bridge_invalid_response",
    ):
        _validate_handoff_data({**value, "requested_action": "read"})
