"""HTTP boundary tests for the dashboard cloud-handoff workflow."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import pytest

from src.config.settings import Settings
from src.core.access_profile import AccessProfile
from src.integrations.orchestrator_cloud import OrchestratorCloudBridgeError
from src.interfaces.api import create_app


def _settings(
    tmp_path: Path,
    *,
    api_key: str = "dashboard-key",
    api_auth_required: bool = False,
    profile: AccessProfile = AccessProfile.LOCAL_FULL,
) -> Settings:
    return Settings(
        _env_file=None,
        llm_provider="disabled",
        data_dir=tmp_path / "data",
        notes_dir=tmp_path / "notes",
        approval_grants_path=tmp_path / "approvals.json",
        scheduler_receipts_path=tmp_path / "scheduler.json",
        scheduler_enabled=False,
        api_key=api_key,
        api_auth_required=api_auth_required,
        access_profile=profile,
        remote_write_backup_snapshot_id="a" * 32
        if profile in {AccessProfile.TAILNET_TODO_WRITE, AccessProfile.TAILNET_WORK_WRITE}
        else "",
    )


class FakeCloudBridge:
    def __init__(self, *, error_code: str | None = None) -> None:
        self.error_code = error_code
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.close_count = 0

    @staticmethod
    def _prepared() -> dict[str, Any]:
        return {
            "execution_id": "a" * 32,
            "execution_mode": "manual",
            "execution_channel": "manual",
            "state": "prepared",
            "workflow": "public_research",
            "requested_action": "read",
            "step_id": "s1",
            "completed_steps": 0,
            "total_steps": 1,
            "prompt": "Prompt công khai dành cho ChatGPT",
            "result": None,
            "failure_reason": None,
            "packet": {"must_not": "leak"},
        }

    async def status(self) -> dict[str, Any]:
        self.calls.append(("status", {}))
        return {
            "available": True,
            "manual_available": True,
            "local_available": True,
            "local_workflows": ["language_practice", "email_draft", "learning_plan"],
            "api_available": False,
            "message": "Manual và local sẵn sàng; API chưa cấu hình.",
        }

    async def start(self, **values: Any) -> dict[str, Any]:
        self.calls.append(("start", values))
        if self.error_code:
            raise OrchestratorCloudBridgeError(self.error_code)
        prepared = self._prepared()
        workflow = values.get("workflow")
        if workflow in {"email_draft", "learning_plan", "language_practice"}:
            prepared["workflow"] = workflow
            prepared["requested_action"] = "draft"
        return prepared

    async def execute_local(self, **values: Any) -> dict[str, Any]:
        self.calls.append(("execute_local", values))
        if self.error_code:
            raise OrchestratorCloudBridgeError(self.error_code)
        workflow = values.get("workflow")
        result_versions = {
            "email_draft": "email_draft_result.v1",
            "learning_plan": "learning_plan_result.v1",
            "language_practice": "language_coach_result.v1",
        }
        result = {"schema_version": result_versions[workflow]}
        return {
            "execution_id": "b" * 32,
            "execution_mode": "api",
            "execution_channel": "local",
            "state": "completed",
            "workflow": workflow,
            "requested_action": "draft",
            "step_id": "s1",
            "completed_steps": 1,
            "total_steps": 1,
            "prompt": None,
            "result": result,
            "failure_reason": None,
        }

    async def get_execution(self, execution_id: str) -> dict[str, Any]:
        self.calls.append(("get_execution", {"execution_id": execution_id}))
        return self._prepared()

    @staticmethod
    def _review_item(
        *,
        state: str = "waiting_for_user",
    ) -> dict[str, Any]:
        return {
            "execution_id": "a" * 32,
            "state": state,
            "workflow": "public_research",
            "execution_mode": "manual",
            "execution_channel": "manual",
            "created_at": "2026-08-10T08:00:00+00:00",
            "updated_at": "2026-08-10T08:01:00+00:00",
            "failure_code": (
                "specialist_execution_rebind_failed" if state == "needs_review" else None
            ),
        }

    async def list_executions(self, **values: Any) -> dict[str, Any]:
        self.calls.append(("list_executions", values))
        if self.error_code:
            raise OrchestratorCloudBridgeError(self.error_code)
        state = values.get("state") or "waiting_for_user"
        return {
            "schema_version": "specialist_lifecycle_page.v1",
            "items": [self._review_item(state=state)],
            "state_filter": values.get("state"),
            "limit": values["limit"],
            "offset": values["offset"],
            "next_offset": None,
        }

    async def get_execution_review(self, execution_id: str) -> dict[str, Any]:
        self.calls.append(("get_execution_review", {"execution_id": execution_id}))
        if self.error_code:
            raise OrchestratorCloudBridgeError(self.error_code)
        return {
            **self._review_item(),
            "schema_version": "specialist_lifecycle_detail.v1",
            "requested_action": "read",
            "step_id": "s1",
            "attempt_count": 0,
            "completed_steps": 0,
            "total_steps": 1,
            "is_terminal": False,
        }

    async def import_manual_result(
        self,
        execution_id: str,
        result_json: str,
    ) -> dict[str, Any]:
        self.calls.append(
            (
                "import_manual_result",
                {"execution_id": execution_id, "result_json": result_json},
            )
        )
        if self.error_code:
            raise OrchestratorCloudBridgeError(self.error_code)
        return {
            "execution_id": execution_id,
            "execution_mode": "manual",
            "execution_channel": "manual",
            "state": "completed",
            "workflow": "public_research",
            "requested_action": "read",
            "step_id": "s1",
            "completed_steps": 1,
            "total_steps": 1,
            "prompt": None,
            "result": {
                "schema_version": "public_research_result.v1",
                "summary": "Kết quả đã kiểm tra.",
                "no_results": True,
                "claims": [],
                "citations": [],
            },
            "failure_reason": None,
        }

    async def close(self) -> None:
        self.close_count += 1


def test_cloud_routes_require_configured_api_key_even_when_general_auth_is_off(
    tmp_path: Path,
) -> None:
    bridge = FakeCloudBridge()
    app = create_app(
        _settings(tmp_path, api_key="", api_auth_required=False),
        orchestrator_cloud_bridge=bridge,
    )
    with TestClient(app) as client:
        response = client.get("/orchestrator/cloud/status")

    assert response.status_code == 503
    assert "API_KEY" in response.json()["detail"]
    assert bridge.calls == []
    assert bridge.close_count == 1


def test_cloud_status_requires_exact_key_and_is_never_cached(tmp_path: Path) -> None:
    bridge = FakeCloudBridge()
    app = create_app(
        _settings(tmp_path),
        orchestrator_cloud_bridge=bridge,
    )
    with TestClient(app) as client:
        missing = client.get("/orchestrator/cloud/status")
        wrong = client.get(
            "/orchestrator/cloud/status",
            headers={"X-API-Key": "wrong"},
        )
        accepted = client.get(
            "/orchestrator/cloud/status",
            headers={"X-API-Key": "dashboard-key"},
        )

    assert missing.status_code == 401
    assert wrong.status_code == 401
    assert accepted.status_code == 200
    assert accepted.json()["local_available"] is True
    assert accepted.json()["local_workflows"] == [
        "language_practice",
        "email_draft",
        "learning_plan",
    ]
    assert accepted.json()["api_available"] is False
    assert accepted.headers["cache-control"] == "no-store"
    assert accepted.headers["x-content-type-options"] == "nosniff"
    assert bridge.calls == [("status", {})]


def test_prepare_requires_explicit_public_confirmation_and_projects_allowlist(
    tmp_path: Path,
) -> None:
    bridge = FakeCloudBridge()
    app = create_app(
        _settings(tmp_path),
        orchestrator_cloud_bridge=bridge,
    )
    payload = {
        "client_request_id": "b" * 32,
        "workflow": "public_research",
        "objective": "Nghiên cứu dữ liệu công khai.",
        "constraints": ["Trả lời bằng tiếng Việt"],
        "public_data_confirmed": False,
    }
    headers = {"X-API-Key": "dashboard-key"}
    with TestClient(app) as client:
        denied = client.post(
            "/orchestrator/cloud/handoffs",
            headers=headers,
            json=payload,
        )
        payload["public_data_confirmed"] = True
        accepted = client.post(
            "/orchestrator/cloud/handoffs",
            headers=headers,
            json=payload,
        )

    assert denied.status_code == 422
    assert "xác nhận" in denied.json()["detail"]
    assert accepted.status_code == 200
    assert accepted.json() == {
        "execution_id": "a" * 32,
        "execution_mode": "manual",
        "execution_channel": "manual",
        "provider_id": "chatgpt_manual",
        "model_id": "user_selected_unverified",
        "state": "prepared",
        "workflow": "public_research",
        "requested_action": "read",
        "step_id": "s1",
        "completed_steps": 0,
        "total_steps": 1,
        "prompt": "Prompt công khai dành cho ChatGPT",
        "result": None,
        "failure_reason": None,
    }
    assert "packet" not in accepted.text
    assert bridge.calls == [
        (
            "start",
            {
                "client_request_id": "b" * 32,
                "objective": "Nghiên cứu dữ liệu công khai.",
                "constraints": ["Trả lời bằng tiếng Việt"],
                "workflow": "public_research",
                "recipient": None,
            },
        )
    ]


def test_email_workflow_requires_an_explicit_bounded_recipient(tmp_path: Path) -> None:
    bridge = FakeCloudBridge()
    app = create_app(
        _settings(tmp_path),
        orchestrator_cloud_bridge=bridge,
    )
    payload = {
        "client_request_id": "c" * 32,
        "workflow": "email_draft",
        "objective": "Soạn bản nháp email từ nội dung đã cung cấp.",
        "constraints": [],
        "public_data_confirmed": True,
    }
    headers = {"X-API-Key": "dashboard-key"}
    with TestClient(app) as client:
        missing = client.post(
            "/orchestrator/cloud/handoffs",
            headers=headers,
            json=payload,
        )
        payload["recipient"] = "  Chị An — quản lý dự án  "
        accepted = client.post(
            "/orchestrator/cloud/handoffs",
            headers=headers,
            json=payload,
        )

    assert missing.status_code == 422
    assert accepted.status_code == 200
    assert bridge.calls == [
        (
            "start",
            {
                "client_request_id": "c" * 32,
                "objective": "Soạn bản nháp email từ nội dung đã cung cấp.",
                "constraints": [],
                "workflow": "email_draft",
                "recipient": "Chị An — quản lý dự án",
            },
        )
    ]


def test_learning_plan_is_public_advisory_and_does_not_accept_recipient(
    tmp_path: Path,
) -> None:
    bridge = FakeCloudBridge()
    app = create_app(
        _settings(tmp_path),
        orchestrator_cloud_bridge=bridge,
    )
    payload = {
        "client_request_id": "e" * 32,
        "workflow": "learning_plan",
        "objective": "  Lập lộ trình học phân tích dữ liệu  ",
        "constraints": ["  Bốn phiên mỗi tuần  "],
        "public_data_confirmed": True,
    }
    headers = {"X-API-Key": "dashboard-key"}
    with TestClient(app) as client:
        accepted = client.post(
            "/orchestrator/cloud/handoffs",
            headers=headers,
            json=payload,
        )
        rejected = client.post(
            "/orchestrator/cloud/handoffs",
            headers=headers,
            json={**payload, "recipient": "Không được phép"},
        )

    assert accepted.status_code == 200
    assert accepted.json()["workflow"] == "learning_plan"
    assert accepted.json()["requested_action"] == "draft"
    assert rejected.status_code == 422
    assert "không đúng định dạng" in rejected.json()["detail"]
    assert bridge.calls == [
        (
            "start",
            {
                "client_request_id": "e" * 32,
                "objective": "Lập lộ trình học phân tích dữ liệu",
                "constraints": ["Bốn phiên mỗi tuần"],
                "workflow": "learning_plan",
                "recipient": None,
            },
        )
    ]


def test_language_practice_is_public_advisory_and_does_not_accept_recipient(
    tmp_path: Path,
) -> None:
    bridge = FakeCloudBridge()
    app = create_app(
        _settings(tmp_path),
        orchestrator_cloud_bridge=bridge,
    )
    payload = {
        "client_request_id": "9" * 32,
        "workflow": "language_practice",
        "objective": "  Luyện hội thoại tiếng Anh cho tình huống du lịch  ",
        "constraints": ["  Trình độ hiện tại A2  "],
        "public_data_confirmed": True,
    }
    headers = {"X-API-Key": "dashboard-key"}
    with TestClient(app) as client:
        accepted = client.post(
            "/orchestrator/cloud/handoffs",
            headers=headers,
            json=payload,
        )
        rejected = client.post(
            "/orchestrator/cloud/handoffs",
            headers=headers,
            json={**payload, "recipient": "Không được phép"},
        )

    assert accepted.status_code == 200
    assert accepted.json()["workflow"] == "language_practice"
    assert accepted.json()["requested_action"] == "draft"
    assert rejected.status_code == 422
    assert "không đúng định dạng" in rejected.json()["detail"]
    assert bridge.calls == [
        (
            "start",
            {
                "client_request_id": "9" * 32,
                "objective": "Luyện hội thoại tiếng Anh cho tình huống du lịch",
                "constraints": ["Trình độ hiện tại A2"],
                "workflow": "language_practice",
                "recipient": None,
            },
        )
    ]


def test_local_language_practice_runs_without_egress_confirmation(
    tmp_path: Path,
) -> None:
    bridge = FakeCloudBridge()
    app = create_app(
        _settings(tmp_path),
        orchestrator_cloud_bridge=bridge,
    )
    payload = {
        "client_request_id": "8" * 32,
        "workflow": "language_practice",
        "execution_channel": "local",
        "objective": "  Luyện hội thoại tiếng Anh ở trình độ A2  ",
        "constraints": ["  Giải thích lỗi bằng tiếng Việt  "],
        "public_data_confirmed": False,
    }

    with TestClient(app) as client:
        response = client.post(
            "/orchestrator/cloud/handoffs",
            headers={"X-API-Key": "dashboard-key"},
            json=payload,
        )

    assert response.status_code == 200
    assert response.json() == {
        "execution_id": "b" * 32,
        "execution_mode": "api",
        "execution_channel": "local",
        "provider_id": "ollama_local_language_coach",
        "model_id": "qwen2.5:3b-instruct",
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
    assert bridge.calls == [
        (
            "execute_local",
            {
                "client_request_id": "8" * 32,
                "objective": "Luyện hội thoại tiếng Anh ở trình độ A2",
                "constraints": ["Giải thích lỗi bằng tiếng Việt"],
                "workflow": "language_practice",
                "recipient": None,
            },
        )
    ]


def test_local_channel_rejects_public_research_before_bridge(
    tmp_path: Path,
) -> None:
    bridge = FakeCloudBridge()
    app = create_app(
        _settings(tmp_path),
        orchestrator_cloud_bridge=bridge,
    )

    with TestClient(app) as client:
        for workflow in ("public_research",):
            payload = {
                "client_request_id": "7" * 32,
                "workflow": workflow,
                "execution_channel": "local",
                "objective": "Yêu cầu local không được hỗ trợ",
                "constraints": [],
                "public_data_confirmed": False,
            }
            response = client.post(
                "/orchestrator/cloud/handoffs",
                headers={"X-API-Key": "dashboard-key"},
                json=payload,
            )
            assert response.status_code == 422

    assert bridge.calls == []


def test_local_mentor_runs_without_egress_confirmation_or_side_effect(
    tmp_path: Path,
) -> None:
    bridge = FakeCloudBridge()
    app = create_app(_settings(tmp_path), orchestrator_cloud_bridge=bridge)
    payload = {
        "client_request_id": "7" * 32,
        "workflow": "learning_plan",
        "execution_channel": "local",
        "objective": "  Tạo kế hoạch học Python nền tảng  ",
        "constraints": [
            "  Trình độ hiện tại: mới bắt đầu. Cách tiếp cận ưu tiên: thực hành. "
            "Trình bày kế hoạch bằng tiếng Việt.  ",
            "  Nhịp thực hiện: 4 tuần, 2 phiên mỗi tuần, 45 phút mỗi phiên.  ",
        ],
        "public_data_confirmed": False,
    }

    with TestClient(app) as client:
        response = client.post(
            "/orchestrator/cloud/handoffs",
            headers={"X-API-Key": "dashboard-key"},
            json=payload,
        )

    assert response.status_code == 200
    assert response.json()["execution_channel"] == "local"
    assert response.json()["workflow"] == "learning_plan"
    assert response.json()["requested_action"] == "draft"
    assert response.json()["result"] == {"schema_version": "learning_plan_result.v1"}
    assert bridge.calls == [
        (
            "execute_local",
            {
                "client_request_id": "7" * 32,
                "objective": "Tạo kế hoạch học Python nền tảng",
                "constraints": [
                    "Trình độ hiện tại: mới bắt đầu. Cách tiếp cận ưu tiên: thực hành. "
                    "Trình bày kế hoạch bằng tiếng Việt.",
                    "Nhịp thực hiện: 4 tuần, 2 phiên mỗi tuần, 45 phút mỗi phiên.",
                ],
                "workflow": "learning_plan",
                "recipient": None,
            },
        )
    ]


def test_local_email_draft_runs_without_egress_confirmation_or_send_action(
    tmp_path: Path,
) -> None:
    bridge = FakeCloudBridge()
    app = create_app(_settings(tmp_path), orchestrator_cloud_bridge=bridge)

    with TestClient(app) as client:
        response = client.post(
            "/orchestrator/cloud/handoffs",
            headers={"X-API-Key": "dashboard-key"},
            json={
                "client_request_id": "6" * 32,
                "workflow": "email_draft",
                "execution_channel": "local",
                "objective": "  Soạn email cập nhật lịch họp  ",
                "constraints": ["  Ngắn gọn  "],
                "recipient": "  Chị An — quản lý dự án  ",
                "public_data_confirmed": False,
            },
        )

    assert response.status_code == 200
    assert response.json()["workflow"] == "email_draft"
    assert response.json()["requested_action"] == "draft"
    assert response.json()["execution_channel"] == "local"
    assert response.json()["result"] == {"schema_version": "email_draft_result.v1"}
    assert bridge.calls == [
        (
            "execute_local",
            {
                "client_request_id": "6" * 32,
                "objective": "Soạn email cập nhật lịch họp",
                "constraints": ["Ngắn gọn"],
                "workflow": "email_draft",
                "recipient": "Chị An — quản lý dự án",
            },
        )
    ]


def test_local_runtime_preflight_failure_is_a_safe_503(tmp_path: Path) -> None:
    bridge = FakeCloudBridge(error_code="ollama_unavailable")
    app = create_app(
        _settings(tmp_path),
        orchestrator_cloud_bridge=bridge,
    )

    with TestClient(app) as client:
        response = client.post(
            "/orchestrator/cloud/handoffs",
            headers={"X-API-Key": "dashboard-key"},
            json={
                "client_request_id": "5" * 32,
                "workflow": "language_practice",
                "execution_channel": "local",
                "objective": "Luyện hội thoại local",
                "constraints": [],
                "public_data_confirmed": False,
            },
        )

    assert response.status_code == 503
    assert "Ollama" in response.json()["detail"]
    assert "ollama_unavailable" not in response.text


def test_cloud_channel_requires_confirmation_then_fails_closed_when_unavailable(
    tmp_path: Path,
) -> None:
    bridge = FakeCloudBridge()
    app = create_app(
        _settings(tmp_path),
        orchestrator_cloud_bridge=bridge,
    )
    payload = {
        "client_request_id": "6" * 32,
        "workflow": "language_practice",
        "execution_channel": "cloud",
        "objective": "Luyện ngoại ngữ qua cloud",
        "constraints": [],
        "public_data_confirmed": False,
    }

    with TestClient(app) as client:
        unconfirmed = client.post(
            "/orchestrator/cloud/handoffs",
            headers={"X-API-Key": "dashboard-key"},
            json=payload,
        )
        payload["public_data_confirmed"] = True
        unavailable = client.post(
            "/orchestrator/cloud/handoffs",
            headers={"X-API-Key": "dashboard-key"},
            json=payload,
        )

    assert unconfirmed.status_code == 422
    assert unavailable.status_code == 503
    assert "Cloud API" in unavailable.json()["detail"]
    assert bridge.calls == [("status", {})]


def test_generic_get_projects_manual_or_local_execution(tmp_path: Path) -> None:
    bridge = FakeCloudBridge()
    app = create_app(
        _settings(tmp_path),
        orchestrator_cloud_bridge=bridge,
    )

    with TestClient(app) as client:
        response = client.get(
            f"/orchestrator/cloud/handoffs/{'a' * 32}",
            headers={"X-API-Key": "dashboard-key"},
        )

    assert response.status_code == 200
    assert response.json()["execution_channel"] == "manual"
    assert bridge.calls == [("get_execution", {"execution_id": "a" * 32})]


@pytest.mark.parametrize("profile", (AccessProfile.LOCAL_FULL, AccessProfile.TAILNET_WORK_WRITE))
def test_review_center_list_filters_and_projects_only_safe_metadata(
    tmp_path: Path,
    profile: AccessProfile,
) -> None:
    bridge = FakeCloudBridge()
    app = create_app(
        _settings(tmp_path, api_auth_required=True, profile=profile),
        orchestrator_cloud_bridge=bridge,
    )

    with TestClient(app) as client:
        response = client.get(
            "/orchestrator/cloud/executions",
            params={"state": "needs_review", "limit": 10, "offset": 0},
            headers={"X-API-Key": "dashboard-key"},
        )

    assert response.status_code == 200
    assert response.json() == {
        "schema_version": "specialist_lifecycle_page.v1",
        "items": [
            {
                "execution_id": "a" * 32,
                "state": "needs_review",
                "workflow": "public_research",
                "execution_mode": "manual",
                "execution_channel": "manual",
                "provider_id": "chatgpt_manual",
                "model_id": "user_selected_unverified",
                "created_at": "2026-08-10T08:00:00+00:00",
                "updated_at": "2026-08-10T08:01:00+00:00",
                "failure_code": "specialist_execution_rebind_failed",
            }
        ],
        "state_filter": "needs_review",
        "limit": 10,
        "offset": 0,
        "next_offset": None,
    }
    assert "prompt" not in response.text
    assert "result" not in response.text
    assert bridge.calls == [
        (
            "list_executions",
            {"state": "needs_review", "limit": 10, "offset": 0},
        )
    ]


@pytest.mark.parametrize("profile", (AccessProfile.LOCAL_FULL, AccessProfile.TAILNET_WORK_WRITE))
def test_review_center_detail_is_read_only_and_payload_free(
    tmp_path: Path,
    profile: AccessProfile,
) -> None:
    bridge = FakeCloudBridge()
    app = create_app(
        _settings(tmp_path, api_auth_required=True, profile=profile),
        orchestrator_cloud_bridge=bridge,
    )

    with TestClient(app) as client:
        response = client.get(
            f"/orchestrator/cloud/executions/{'a' * 32}",
            headers={"X-API-Key": "dashboard-key"},
        )

    assert response.status_code == 200
    assert response.json()["schema_version"] == "specialist_lifecycle_detail.v1"
    assert response.json()["state"] == "waiting_for_user"
    assert response.json()["is_terminal"] is False
    assert "prompt" not in response.text
    assert "result" not in response.text
    assert bridge.calls == [("get_execution_review", {"execution_id": "a" * 32})]


def test_tailnet_work_review_requires_auth_and_keeps_full_handoff_routes_closed(
    tmp_path: Path,
) -> None:
    bridge = FakeCloudBridge()
    settings = _settings(
        tmp_path,
        api_auth_required=True,
        profile=AccessProfile.TAILNET_WORK_WRITE,
    )
    headers = {"X-API-Key": "dashboard-key"}
    review = "/orchestrator/cloud/executions"
    handoff = "/orchestrator/cloud/handoffs"
    execution_id = "a" * 32
    with TestClient(create_app(settings, orchestrator_cloud_bridge=bridge)) as client:
        projection = client.get("/access-capabilities", headers=headers).json()
        allowed = {
            (route["method"], route["path"])
            for route in projection["allowed_api_requests"]
            if route["path"].startswith("/orchestrator/cloud/")
        }
        assert allowed == {
            ("GET", "/orchestrator/cloud/status"),
            ("GET", review),
            ("GET", f"{review}/{{execution_id}}"),
            ("POST", f"{handoff}/{{execution_id}}/knowledge-proposal"),
        }
        assert client.get(review).status_code == 401
        assert (
            client.get(f"{review}/{execution_id}", headers={"X-API-Key": "wrong"}).status_code
            == 401
        )
        assert client.get(f"{review}/invalid", headers=headers).status_code == 404
        assert client.get(f"{handoff}/{execution_id}", headers=headers).status_code == 403
        assert client.post(handoff, headers=headers, json={}).status_code == 403
        assert (
            client.post(f"{handoff}/{execution_id}/result", headers=headers, json={}).status_code
            == 403
        )
    assert bridge.calls == []


def test_review_center_rejects_unbounded_pagination_before_bridge(
    tmp_path: Path,
) -> None:
    bridge = FakeCloudBridge()
    app = create_app(
        _settings(tmp_path),
        orchestrator_cloud_bridge=bridge,
    )
    with TestClient(app) as client:
        too_large = client.get(
            "/orchestrator/cloud/executions?limit=51",
            headers={"X-API-Key": "dashboard-key"},
        )
        invalid_state = client.get(
            "/orchestrator/cloud/executions?state=legacy_cancelled",
            headers={"X-API-Key": "dashboard-key"},
        )

    assert too_large.status_code == 422
    assert invalid_state.status_code == 422
    assert bridge.calls == []


def test_retired_combined_workflow_is_rejected_before_bridge(tmp_path: Path) -> None:
    bridge = FakeCloudBridge()
    app = create_app(
        _settings(tmp_path),
        orchestrator_cloud_bridge=bridge,
    )
    with TestClient(app) as client:
        response = client.post(
            "/orchestrator/cloud/handoffs",
            headers={"X-API-Key": "dashboard-key"},
            json={
                "client_request_id": "f" * 32,
                "workflow": "public_research_then_email_draft",
                "objective": "Nghiên cứu rồi soạn email",
                "constraints": [],
                "recipient": "Chị An",
                "public_data_confirmed": True,
            },
        )

    assert response.status_code == 422
    assert bridge.calls == []


def test_public_research_rejects_recipient_and_oversized_objective(tmp_path: Path) -> None:
    bridge = FakeCloudBridge()
    app = create_app(
        _settings(tmp_path),
        orchestrator_cloud_bridge=bridge,
    )
    headers = {"X-API-Key": "dashboard-key"}
    base = {
        "client_request_id": "d" * 32,
        "workflow": "public_research",
        "objective": "Nghiên cứu public",
        "constraints": [],
        "public_data_confirmed": True,
    }
    with TestClient(app) as client:
        recipient = client.post(
            "/orchestrator/cloud/handoffs",
            headers=headers,
            json={**base, "recipient": "Không được phép"},
        )
        oversized = client.post(
            "/orchestrator/cloud/handoffs",
            headers=headers,
            json={**base, "objective": "x" * 1_201},
        )

    assert recipient.status_code == 422
    assert oversized.status_code == 422
    assert bridge.calls == []


def test_import_returns_only_validated_advisory_result(tmp_path: Path) -> None:
    bridge = FakeCloudBridge()
    app = create_app(
        _settings(tmp_path),
        orchestrator_cloud_bridge=bridge,
    )
    headers = {"X-API-Key": "dashboard-key"}
    with TestClient(app) as client:
        response = client.post(
            f"/orchestrator/cloud/handoffs/{'a' * 32}/result",
            headers=headers,
            json={"raw_result": '{"synthetic":"response"}'},
        )

    assert response.status_code == 200
    assert response.json()["state"] == "completed"
    assert response.json()["result"]["summary"] == "Kết quả đã kiểm tra."
    assert response.json()["prompt"] is None


def test_import_projects_only_an_allowlisted_failure_reason(tmp_path: Path) -> None:
    class FailedCloudBridge(FakeCloudBridge):
        async def import_manual_result(
            self,
            execution_id: str,
            result_json: str,
        ) -> dict[str, Any]:
            self.calls.append(
                (
                    "import_manual_result",
                    {"execution_id": execution_id, "result_json": result_json},
                )
            )
            return {
                "execution_id": execution_id,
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
                "failure_reason": "web_research_unavailable",
                "internal_detail": "MUST_NOT_LEAK",
            }

    bridge = FailedCloudBridge()
    app = create_app(
        _settings(tmp_path),
        orchestrator_cloud_bridge=bridge,
    )
    with TestClient(app) as client:
        response = client.post(
            f"/orchestrator/cloud/handoffs/{'a' * 32}/result",
            headers={"X-API-Key": "dashboard-key"},
            json={"raw_result": '{"synthetic":"failure"}'},
        )

    assert response.status_code == 200
    assert response.json() == {
        "execution_id": "a" * 32,
        "execution_mode": "manual",
        "execution_channel": "manual",
        "provider_id": "chatgpt_manual",
        "model_id": "user_selected_unverified",
        "state": "failed",
        "workflow": "public_research",
        "requested_action": "read",
        "step_id": "s1",
        "completed_steps": 0,
        "total_steps": 1,
        "prompt": None,
        "result": None,
        "failure_reason": "web_research_unavailable",
    }
    assert "MUST_NOT_LEAK" not in response.text


def test_cloud_validation_and_size_errors_never_echo_submitted_content(
    tmp_path: Path,
) -> None:
    sentinel = "PRIVATE_RESULT_SENTINEL"
    bridge = FakeCloudBridge()
    app = create_app(
        _settings(tmp_path),
        orchestrator_cloud_bridge=bridge,
    )
    headers = {"X-API-Key": "dashboard-key"}
    with TestClient(app) as client:
        invalid = client.post(
            f"/orchestrator/cloud/handoffs/{'a' * 32}/result",
            headers=headers,
            json={"raw_result": [sentinel]},
        )
        oversized = client.post(
            f"/orchestrator/cloud/handoffs/{'a' * 32}/result",
            headers=headers,
            content='{"raw_result":"' + sentinel + ("x" * 170_000) + '"}',
        )

    assert invalid.status_code == 422
    assert sentinel not in invalid.text
    assert oversized.status_code == 413
    assert sentinel not in oversized.text
    assert bridge.calls == []


def test_low_level_binding_error_is_mapped_to_natural_language(tmp_path: Path) -> None:
    bridge = FakeCloudBridge(error_code="cloud_result_binding_mismatch")
    app = create_app(
        _settings(tmp_path),
        orchestrator_cloud_bridge=bridge,
    )
    with TestClient(app) as client:
        response = client.post(
            f"/orchestrator/cloud/handoffs/{'a' * 32}/result",
            headers={"X-API-Key": "dashboard-key"},
            json={"raw_result": "{}"},
        )

    assert response.status_code == 422
    assert "yêu cầu khác" in response.json()["detail"]
    assert "cloud_result_binding_mismatch" not in response.text


@pytest.mark.parametrize(
    ("error_code", "expected_guidance"),
    [
        ("research_result_json_invalid", "từ dấu { đầu tiên"),
        ("language_coach_result_json_invalid", "từ dấu { đầu tiên"),
        ("learning_plan_result_json_invalid", "từ dấu { đầu tiên"),
        ("research_result_size_invalid", "rút gọn"),
        ("language_coach_result_size_invalid", "rút gọn"),
        ("learning_plan_result_size_invalid", "rút gọn"),
        ("research_claim_citations_missing", "nguồn PUBLIC hợp lệ"),
        ("research_result_schema_invalid", "Đừng tự sửa JSON"),
        ("email_draft_body_invalid", "bản nháp email"),
        ("learning_plan_stage_invalid", "lộ trình học/nghiên cứu"),
        ("language_coach_feedback_invalid", "Phản hồi luyện ngoại ngữ"),
    ],
)
def test_known_result_errors_have_safe_actionable_guidance(
    tmp_path: Path,
    error_code: str,
    expected_guidance: str,
) -> None:
    bridge = FakeCloudBridge(error_code=error_code)
    app = create_app(
        _settings(tmp_path),
        orchestrator_cloud_bridge=bridge,
    )
    with TestClient(app) as client:
        response = client.post(
            f"/orchestrator/cloud/handoffs/{'a' * 32}/result",
            headers={"X-API-Key": "dashboard-key"},
            json={"raw_result": '{"private":"MUST_NOT_ECHO"}'},
        )

    assert response.status_code == 422
    assert expected_guidance in response.json()["detail"]
    assert error_code not in response.text
    assert "MUST_NOT_ECHO" not in response.text
