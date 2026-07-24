"""Tests for FastAPI."""

from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from src.config.settings import Settings
from src.core.types import AgentInteractionResult
from src.interfaces.api import create_app


def make_test_settings(
    tmp_path: Path,
    api_key: str = "",
    api_auth_required: bool = True,
) -> Settings:
    return Settings(
        _env_file=None,
        llm_provider="disabled",
        data_dir=tmp_path,
        notes_dir=tmp_path / "notes",
        approval_grants_path=tmp_path / "approvals.json",
        scheduler_enabled=False,
        api_key=api_key,
        api_auth_required=api_auth_required,
    )


def test_health_endpoint(tmp_path: Path):
    app = create_app(make_test_settings(tmp_path))
    with TestClient(app) as client:
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"


def test_todos_endpoint_without_api_key(tmp_path: Path):
    app = create_app(make_test_settings(tmp_path, api_auth_required=False))
    with TestClient(app) as client:
        resp = client.get("/todos")
        assert resp.status_code == 200


def test_data_api_fails_closed_without_configured_key(tmp_path: Path):
    app = create_app(make_test_settings(tmp_path))
    with TestClient(app) as client:
        resp = client.get("/todos")
        assert resp.status_code == 503


def test_dashboard_endpoint(tmp_path: Path):
    app = create_app(make_test_settings(tmp_path))
    with TestClient(app) as client:
        resp = client.get("/dashboard")
        assert resp.status_code == 200
        assert "text/html" in resp.headers.get("content-type", "")


def test_http_approval_requires_configured_api_key(tmp_path: Path):
    app = create_app(make_test_settings(tmp_path))
    with TestClient(app) as client:
        resp = client.get("/approvals")
        assert resp.status_code == 503


def test_http_approval_rejects_wrong_api_key(tmp_path: Path):
    app = create_app(make_test_settings(tmp_path, api_key="expected"))
    with TestClient(app) as client:
        resp = client.get("/approvals", headers={"X-API-Key": "wrong"})
        assert resp.status_code == 401


def test_http_approval_flow_uses_server_side_pending_action(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    class FakeAgent:
        def __init__(self) -> None:
            self.state = SimpleNamespace(finished=False)
            self.pending_approvals = [
                {
                    "id": "opaque-id",
                    "tool": "local_write",
                    "arguments": {"safe": True},
                    "risk": "local_write",
                    "scope": "default",
                    "reason": "approval required",
                    "origin": "interactive",
                    "created_at": "2026-01-01T00:00:00+00:00",
                    "allow_always": True,
                }
            ]
            self.approval_grants = []
            self.approved: tuple[str, bool] | None = None

        def fork_session(self, session_ref: str):
            return self

        async def run_result(self, message: str) -> AgentInteractionResult:
            return AgentInteractionResult(
                response="pending",
                finished=False,
                pending_approvals=tuple(self.pending_approvals),
                run_id="run-id",
                trace_id="trace-id",
            )

        async def approve_result(
            self,
            action_id: str,
            always_allow: bool = False,
        ) -> AgentInteractionResult:
            self.approved = (action_id, always_allow)
            self.pending_approvals = []
            self.state.finished = True
            return AgentInteractionResult(
                response="approved",
                finished=True,
                pending_approvals=(),
                run_id="run-id",
                trace_id="trace-id",
            )

        async def close(self) -> None:
            pass

    class FakeScheduler:
        async def stop(self) -> None:
            pass

    fake_agent = FakeAgent()

    async def fake_bootstrap(settings: Settings):
        return fake_agent, FakeScheduler()

    monkeypatch.setattr("src.interfaces.api.bootstrap", fake_bootstrap)
    settings = make_test_settings(tmp_path, api_key="expected")
    settings.llm_provider = "ollama"
    settings.llm_model = "test-model"
    app = create_app(settings)

    with TestClient(app) as client:
        chat_response = client.post(
            "/chat",
            headers={"X-API-Key": "expected"},
            json={"message": "start"},
        )
        session_id = chat_response.json()["session_id"]
        response = client.post(
            "/approvals/opaque-id/approve",
            headers={
                "X-API-Key": "expected",
                "X-Session-ID": session_id,
            },
            json={"always_allow": True},
        )

    assert response.status_code == 200
    assert response.json()["response"] == "approved"
    assert response.json()["pending_approvals"] == []
    assert fake_agent.approved == ("opaque-id", True)
