"""Characterize owner precedence before changing HTTP approval composition."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from fastapi.testclient import TestClient
import pytest

from src.core.access_profile import AccessProfile
from src.core.types import AgentInteractionResult, DataClassification, SessionMode
from src.interfaces.api import create_app
from src.services.remote_todo_write import RemoteTodoWriteService
from src.services.remote_inbox_capture import RemoteInboxCaptureService
from src.services.calendar import RemoteCalendarWriteService
from src.services.activity_history import RemoteActivityWriteService
from src.services.context_exchange import ContextExchangeError
from src.services.remote_knowledge_storage import RemoteKnowledgeStorageService
from tests.test_api import make_test_settings


@pytest.mark.parametrize("operation", ["pending", "approve", "reject"])
@pytest.mark.parametrize(
    "selected,profile,secretary",
    [
        ("context", AccessProfile.LOCAL_FULL, False),
        ("knowledge", AccessProfile.LOCAL_FULL, False),
        ("inbox", AccessProfile.LOCAL_FULL, True),
        ("todo", AccessProfile.LOCAL_FULL, True),
        ("project", AccessProfile.LOCAL_FULL, True),
        ("inbox", AccessProfile.TAILNET_WORK_WRITE, False),
        ("calendar", AccessProfile.TAILNET_WORK_WRITE, False),
        ("activity", AccessProfile.TAILNET_WORK_WRITE, False),
        ("todo", AccessProfile.TAILNET_WORK_WRITE, False),
        ("project", AccessProfile.TAILNET_WORK_WRITE, False),
        ("todo", AccessProfile.TAILNET_TODO_WRITE, False),
    ],
)
def test_ordered_domain_owner_is_called_once(
    tmp_path, monkeypatch, selected, profile, secretary, operation
):
    settings = make_test_settings(tmp_path, api_key="synthetic-key").model_copy(
        update={
            "access_profile": profile,
            "remote_write_backup_snapshot_id": "c" * 32,
        }
    )
    app = create_app(settings)
    result = AgentInteractionResult(
        "synthetic terminal",
        True,
        (),
        "run",
        "trace",
        SessionMode.LOCAL_ASSISTANT,
        DataClassification.LOCAL_ONLY,
    )
    names = {
        "context": "context_exchange_service",
        "knowledge": "remote_knowledge_storage_service",
        "inbox": "remote_inbox_capture_service",
        "todo": "remote_todo_write_service",
        "project": "remote_project_write_service",
        "calendar": "remote_calendar_write_service",
        "activity": "remote_activity_write_service",
    }
    with TestClient(app) as client:
        app.state.secretary_proposal_service = object() if secretary else None
        fakes = {}
        for name, state in names.items():
            fake = Mock(
                spec=RemoteKnowledgeStorageService if name == "knowledge" else None,
                owns_session=Mock(return_value=name == selected),
                owns_action=Mock(return_value=name == selected),
                pending=Mock(return_value=[]),
                approve=AsyncMock(return_value=result)
                if name == "knowledge"
                else Mock(return_value=result),
                reject=Mock(return_value=result),
            )
            setattr(app.state, state, fake)
            fakes[name] = fake
        for name, cls in [
            ("inbox", RemoteInboxCaptureService),
            ("todo", RemoteTodoWriteService),
            ("calendar", RemoteCalendarWriteService),
            ("activity", RemoteActivityWriteService),
        ]:
            monkeypatch.setattr(
                cls, "owns_action", staticmethod(lambda action, name=name: name == selected)
            )
        headers = {"X-API-Key": "synthetic-key", "X-Session-ID": "synthetic-session"}
        if operation == "pending":
            response = client.get("/approvals", headers=headers)
        else:
            response = client.post(
                "/approvals/synthetic-action/" + operation,
                headers=headers,
                **({"json": {"always_allow": False}} if operation == "approve" else {}),
            )
        assert response.status_code == 200, response.text
        for name, fake in fakes.items():
            assert getattr(fake, operation).call_count == (1 if name == selected else 0)
        if operation == "approve":
            assert fakes[selected].approve.call_args.kwargs["always_allow"] is False


def test_owner_error_does_not_fall_through_to_another_domain(tmp_path):
    app = create_app(make_test_settings(tmp_path, api_key="synthetic-key"))
    with TestClient(app) as client:
        denied = Mock(side_effect=ContextExchangeError("synthetic_session_mismatch", 403))
        app.state.context_exchange_service = SimpleNamespace(
            owns_action=lambda _: True, approve=denied
        )
        downstream = Mock()
        app.state.remote_knowledge_storage_service = downstream
        response = client.post(
            "/approvals/synthetic/approve",
            json={},
            headers={"X-API-Key": "synthetic-key", "X-Session-ID": "wrong-session"},
        )
        assert response.status_code == 403
        assert response.json()["detail"]["error_code"] == "synthetic_session_mismatch"
        assert denied.call_count == 1
        assert downstream.mock_calls == []
