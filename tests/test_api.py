"""Tests for FastAPI."""

import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi.testclient import TestClient
import pytest

from src.interfaces import api as api_module
from src.config.settings import Settings
from src.core.agent import Agent
from src.core.approval import ToolExecutionPolicy
from src.core.types import (
    AgentInteractionResult,
    DataClassification,
    Message,
    SessionMode,
    ToolCall,
)
from src.interfaces.api import create_app
from src.llm.provider import LLMProvider
from src.memory.session import SessionMemory
from src.tools.builtin.todo_tools import CompleteTodoTool
from src.tools.registry import ToolRegistry, create_store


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


def test_api_host_is_restricted_to_loopback() -> None:
    with pytest.raises(ValueError, match="API host phải"):
        Settings(_env_file=None, api_host="0.0.0.0")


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


def test_todos_endpoint_filters_lifecycle_status(tmp_path: Path):
    app = create_app(make_test_settings(tmp_path, api_auth_required=False))
    with TestClient(app) as client:
        store = app.state.store
        active_id = store.insert_todo("Active")
        completed_id = store.insert_todo("Completed")
        archived_id = store.insert_todo("Archived")
        assert store.complete_todo(completed_id)
        assert store.complete_todo(archived_id)
        assert store.archive_todo(archived_id)

        assert [item["id"] for item in client.get("/todos?status=active").json()] == [active_id]
        assert [item["id"] for item in client.get("/todos?status=completed").json()] == [
            completed_id
        ]
        assert [item["id"] for item in client.get("/todos?status=archived").json()] == [archived_id]
        assert len(client.get("/todos?status=all").json()) == 3
        assert client.get("/todos?status=unknown").status_code == 422


def test_dashboard_complete_todo_command_uses_approval_without_model(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class NeverCalledLLM(LLMProvider):
        def __init__(self) -> None:
            self.call_count = 0

        async def chat(
            self,
            messages: list[Message],
            tools: list[dict[str, Any]] | None = None,
        ) -> tuple[str | None, list[ToolCall]]:
            self.call_count += 1
            raise AssertionError("Dashboard completion must not call the model.")

    class StaticContext:
        async def build_system_prompt(
            self,
            user_input: str,
            *,
            include_local_context: bool = True,
        ) -> str:
            return "system"

    settings = make_test_settings(tmp_path, api_key="expected")
    settings.llm_provider = "ollama"
    settings.llm_model = "never-called"
    store, profile_store = create_store(settings)
    todo_id = store.insert_todo("Hoàn thành qua dashboard")
    llm = NeverCalledLLM()
    registry = ToolRegistry()
    registry.register(CompleteTodoTool(store))
    agent = Agent(
        llm=llm,
        tools=registry,
        memory=SessionMemory(),
        context=StaticContext(),  # type: ignore[arg-type]
        settings=settings,
        execution_policy=ToolExecutionPolicy(settings.approval_grants_path),
    )

    async def fake_bootstrap(_: Settings):
        return agent, None

    monkeypatch.setattr(api_module, "bootstrap", fake_bootstrap)
    monkeypatch.setattr(
        api_module,
        "create_store",
        lambda _: (store, profile_store),
    )

    with TestClient(create_app(settings)) as client:
        chat_response = client.post(
            "/chat",
            headers={"X-API-Key": "expected"},
            json={"message": f"complete_todo #{todo_id}"},
        )
        session_id = chat_response.json()["session_id"]
        action = chat_response.json()["pending_approvals"][0]
        before = client.get(
            "/todos?status=active",
            headers={"X-API-Key": "expected"},
        )
        approval_response = client.post(
            f"/approvals/{action['id']}/approve",
            headers={
                "X-API-Key": "expected",
                "X-Session-ID": session_id,
            },
            json={"always_allow": False},
        )
        after = client.get(
            "/todos?status=completed",
            headers={"X-API-Key": "expected"},
        )

    assert chat_response.status_code == 200
    assert chat_response.json()["finished"] is False
    assert set(action) == {"id", "allow_always", "presentation"}
    assert action["presentation"]["title"] == "Đánh dấu việc là đã hoàn thành"
    assert action["presentation"]["can_approve"] is True
    assert "complete_todo" not in chat_response.json()["response"]
    assert "local_write" not in chat_response.json()["response"]
    assert "args=" not in chat_response.json()["response"]
    assert [item["id"] for item in before.json()] == [todo_id]
    assert approval_response.status_code == 200
    assert approval_response.json()["response"] == f"Đã hoàn thành việc #{todo_id}"
    assert approval_response.json()["finished"] is True
    assert approval_response.json()["pending_approvals"] == []
    assert [item["id"] for item in after.json()] == [todo_id]
    assert llm.call_count == 0


def test_calendar_data_endpoint_never_bootstraps_google(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    from src.services.calendar import CalendarService

    settings = make_test_settings(tmp_path, api_auth_required=False)
    settings.google_calendar_enabled = True

    def forbidden_google(self: CalendarService):
        raise AssertionError("GET /calendar must remain local-only")

    monkeypatch.setattr(CalendarService, "_get_google", forbidden_google)

    with TestClient(create_app(settings)) as client:
        resp = client.get("/calendar")

    assert resp.status_code == 200
    assert resp.json() == []


def test_morning_briefings_endpoint_is_local_authenticated_data(tmp_path: Path):
    settings = make_test_settings(
        tmp_path,
        api_key="expected",
        api_auth_required=True,
    )
    app = create_app(settings)
    with TestClient(app) as client:
        store = app.state.store
        created = store.insert_morning_briefing_if_absent(
            local_date="2026-07-27",
            timezone_name="Asia/Ho_Chi_Minh",
            events=[
                {
                    "id": 1,
                    "title": "Lịch local",
                    "start_at": "2026-07-27T09:00:00+07:00",
                    "end_at": None,
                    "location": "",
                    "source": "local",
                }
            ],
            event_count=1,
            upcoming_count=1,
            first_upcoming_at="2026-07-27T09:00:00+07:00",
            created_at="2026-07-27T00:00:00+00:00",
        )
        assert created is not None

        unauthorized = client.get("/morning-briefings")
        response = client.get(
            "/morning-briefings?limit=1",
            headers={"X-API-Key": "expected"},
        )
        invalid_limit = client.get(
            "/morning-briefings?limit=91",
            headers={"X-API-Key": "expected"},
        )

    assert unauthorized.status_code == 401
    assert response.status_code == 200
    assert response.json()[0]["local_date"] == "2026-07-27"
    assert response.json()[0]["events"][0]["title"] == "Lịch local"
    assert "events_json" not in response.json()[0]
    assert invalid_limit.status_code == 422


def test_data_api_fails_closed_without_configured_key(tmp_path: Path):
    app = create_app(make_test_settings(tmp_path))
    with TestClient(app) as client:
        resp = client.get("/todos")
        assert resp.status_code == 503


def test_dashboard_endpoint(
    tmp_path: Path,
    dashboard_assets,
):
    app = create_app(make_test_settings(tmp_path))
    with TestClient(app) as client:
        dashboard, scripts = dashboard_assets(client)
        focus_session_script = client.get(
            "/static/js/focus-session.js",
        ).text
        daily_focus_script = client.get(
            "/static/js/daily-focus.js",
        ).text
        daily_focus_state_script = client.get(
            "/static/js/daily-focus-state.js",
        ).text
        daily_focus_view_script = client.get(
            "/static/js/daily-focus-view.js",
        ).text
        daily_focus_actions_script = client.get(
            "/static/js/daily-focus-actions.js",
        ).text
        app_script = client.get("/static/js/app.js").text
        pomodoro_script = client.get("/static/js/pomodoro.js").text
        pomodoro_alerts_script = client.get(
            "/static/js/pomodoro-alerts.js",
        ).text
        pomodoro_alert_channels_script = client.get(
            "/static/js/pomodoro-alert-channels.js",
        ).text
        chat_script = client.get("/static/js/chat.js").text
        navigation_script = client.get("/static/js/navigation.js").text
        refresh_script = client.get(
            "/static/js/refresh-coordinator.js",
        ).text
        panels_script = client.get("/static/js/panels.js").text
        panel_view_script = client.get("/static/js/panel-view.js").text

    assert "Bật thông báo trên máy" in dashboard
    assert 'data-panel="today"' in dashboard
    assert 'id="todayTodoList"' in dashboard
    assert 'id="todayNextEvent"' in dashboard
    assert 'id="actionCenter"' in dashboard
    assert 'id="actionCenterCount"' in dashboard
    assert "Cho phép lần này" in scripts
    assert "createRefreshCoordinator" in scripts
    assert "createNavigationController" in scripts
    assert 'showPanel("chat")' not in chat_script
    assert "createApprovalController" in chat_script
    assert 'setAttribute("aria-selected"' in navigation_script
    assert "Promise.allSettled" in refresh_script
    assert "delete_todo" in scripts
    assert "set_todo_reminder" in scripts
    assert "tro-li-api-key" in scripts
    assert "X-API-Key" in scripts
    assert 'data-panel="pomodoro"' in dashboard
    assert 'id="pomodoroStartPauseButton"' in dashboard
    assert "initializePomodoro" in scripts
    assert "tro-li-pomodoro-state-v2" in scripts
    assert "tro-li-pomodoro-state-v1" in scripts
    assert "isPomodoroStateForCurrentDay" in pomodoro_script
    assert "day_boundary" in scripts
    assert "Hôm nay đã hoàn thành" in dashboard
    assert "Dừng &amp; đặt lại" in dashboard
    assert 'id="pomodoroPhaseAlert"' in dashboard
    assert 'id="pomodoroSoundEnabled"' in dashboard
    assert 'id="pomodoroSoundVolume"' in dashboard
    assert 'id="pomodoroTestSoundButton"' in dashboard
    assert "Thử chuông kết thúc" in dashboard
    assert 'role="alert"' in dashboard
    assert "initializePomodoroAlerts" in scripts
    assert "tro-li-pomodoro-alert-settings-v1" in scripts
    assert "subscribePomodoroEvents" in pomodoro_alerts_script
    assert 'from "./api.js"' not in pomodoro_alerts_script
    assert "fetch(" not in pomodoro_alerts_script
    assert "innerHTML" not in pomodoro_alerts_script
    assert "AudioContext" in pomodoro_alert_channels_script
    assert "Notification" in pomodoro_alert_channels_script
    assert '"./pomodoro-alert-channels.js?v=20260728-pomodoro-chime-2"' in pomodoro_alerts_script
    assert 'from "./api.js"' not in pomodoro_alert_channels_script
    assert "fetch(" not in pomodoro_alert_channels_script
    assert "innerHTML" not in pomodoro_alert_channels_script
    assert "Notification" not in pomodoro_script
    assert "AudioContext" not in pomodoro_script
    assert app_script.index("initializePomodoroAlerts();") < app_script.index(
        "initializePomodoro();"
    )
    assert 'id="focusTodoSelect"' in dashboard
    assert 'id="focusSessionHistory"' in dashboard
    assert 'id="focusSessionDailySummary"' in dashboard
    assert "initializeFocusSession" in scripts
    assert "tro-li-focus-sessions-v1" in scripts
    assert "phase_completed" in scripts
    assert 'from "./api.js"' not in focus_session_script
    assert "queueTodoCommand" not in focus_session_script
    assert "Notification" not in focus_session_script
    assert "innerHTML" not in focus_session_script
    assert 'id="dailyFocusTodoSelect"' in dashboard
    assert 'id="focusCheckInCard"' in dashboard
    assert 'id="closeDailyFocusButton"' in dashboard
    assert 'id="progressReportPeriod"' in dashboard
    assert '<option value="month">Theo tháng</option>' in dashboard
    assert "initializeDailyFocus" in scripts
    assert "tro-li-daily-focus-loop-v1" in scripts
    assert "focus_session.completed" in scripts
    assert "aggregateDailyFocusReport" in scripts
    assert 'from "./api.js"' not in daily_focus_script
    assert "fetch(" not in daily_focus_script
    assert "Notification" not in daily_focus_script
    assert "queueTodoCommand" not in daily_focus_script
    assert "innerHTML" not in daily_focus_script
    assert 'from "./api.js"' not in daily_focus_state_script
    assert "innerHTML" not in daily_focus_view_script
    assert 'from "./api.js"' not in daily_focus_actions_script
    assert "fetch(" not in daily_focus_actions_script
    assert "queueTodoCommand" not in daily_focus_actions_script
    assert 'data-panel="morning-briefings"' in dashboard
    assert 'id="morningBriefingsList"' in dashboard
    assert 'id="morningBriefingStatus"' in dashboard
    assert "initializeMorningBriefings" in scripts
    assert 'api("/morning-briefings?limit=30")' in scripts
    assert dashboard.count('data-panel="calendar"') == 1
    assert 'data-panel="scheduled"' not in dashboard
    assert 'id="scheduled"' not in dashboard
    assert "Lịch &amp; nhắc" in dashboard
    assert "Ghi chú &amp; ý tưởng" in dashboard
    assert 'id="calendarEventsHeading"' in dashboard
    assert 'id="scheduledTasksHeading"' in dashboard
    assert 'id="scheduled-list"' in dashboard
    assert "delete_calendar_event" in scripts
    assert "delete_note" in scripts
    assert "delete_memory" in scripts
    assert "cancel_scheduled_task" in scripts
    assert "delete_scheduled_task" in scripts
    assert "resourceCommand" in panels_script
    assert 'method: "DELETE"' not in panels_script
    assert "innerHTML" not in panel_view_script
    assert ".textContent" in panel_view_script
    assert "queueAgentCommand" in app_script
    assert "fetchDashboardPanels" in app_script


def test_dashboard_has_external_assets_and_no_inline_handlers(tmp_path: Path):
    app = create_app(make_test_settings(tmp_path))
    with TestClient(app) as client:
        response = client.get("/dashboard")
        dashboard = response.text

    assert response.headers["cache-control"] == "no-store"
    assert 'href="/static/dashboard.css?v=workspace-1"' in dashboard
    assert 'href="/static/dashboard-ux.css?v=workspace-1"' in dashboard
    assert 'src="/static/js/app.js?v=workspace-1"' in dashboard
    nav = re.search(r'<nav\b[^>]*id="primaryNavigation"[^>]*>(.*?)</nav>', dashboard, re.S)
    assert nav is not None
    buttons = re.findall(r'<button\b[^>]*data-panel="[^"]+"[^>]*>(.*?)</button>', nav[1], re.S)
    assert buttons and all(button.count('class="nav-icon" aria-hidden="true"') == 1 for button in buttons)
    assert "<style" not in dashboard.lower()
    assert not re.search(r"<script(?![^>]*\bsrc=)", dashboard, re.IGNORECASE)
    assert not re.search(r"\son[a-z]+\s*=", dashboard, re.IGNORECASE)
    assert not re.search(r"\sstyle\s*=", dashboard, re.IGNORECASE)
    assert "HUMAN-IN-THE-LOOP" not in dashboard
    assert "Chi tiết kỹ thuật" not in dashboard

    element_ids = re.findall(r"""\bid=["']([^"']+)["']""", dashboard)
    assert len(element_ids) == len(set(element_ids))
    assert dashboard.count("Bật thông báo trên máy") == 1


def test_static_assets_have_expected_mime_types(
    tmp_path: Path,
):
    app = create_app(make_test_settings(tmp_path))
    with TestClient(app) as client:
        css = client.get("/static/dashboard.css")
        ux_css = client.get("/static/dashboard-ux.css")
        ux_shell_css = client.get("/static/css/ux-shell.css")
        ux_responsive_css = client.get("/static/css/ux-responsive.css")
        javascript = client.get("/static/js/app.js")

    assert css.status_code == 200
    assert css.headers.get("content-type", "").startswith("text/css")
    assert ux_css.status_code == 200
    assert ux_css.headers.get("content-type", "").startswith("text/css")
    assert ux_shell_css.status_code == 200
    assert ux_shell_css.headers.get("content-type", "").startswith("text/css")
    assert ux_responsive_css.status_code == 200
    assert ux_responsive_css.headers.get("content-type", "").startswith("text/css")
    assert javascript.status_code == 200
    assert "javascript" in javascript.headers.get("content-type", "")
    assert javascript.headers["cache-control"] == "no-cache, must-revalidate"


def test_static_assets_reject_path_traversal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    static_dir = tmp_path / "static"
    static_dir.mkdir()
    secret = "must-not-be-served"
    (tmp_path / "secret.js").write_text(secret, encoding="utf-8")
    monkeypatch.setattr(api_module, "STATIC_DIR", static_dir)

    app = create_app(make_test_settings(tmp_path))
    with TestClient(app) as client:
        response = client.get("/static/%2e%2e%2fsecret.js")

    assert response.status_code == 404
    assert secret not in response.text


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
                    "presentation": {
                        "title": "Lưu thay đổi trên máy",
                        "description": "Lưu nội dung đã mô tả vào dữ liệu local.",
                        "impact": "Dữ liệu trên máy này sẽ được thay đổi.",
                        "fields": [{"label": "Nội dung", "value": "Bản ghi đã chọn"}],
                        "can_approve": True,
                    },
                }
            ]
            self.approval_grants = []
            self.approved: tuple[str, bool] | None = None
            self.session_modes: list[SessionMode] = []
            self.session_mode = SessionMode.LOCAL_ASSISTANT

        def fork_session(self, session_ref: str):
            return self

        async def pending_approvals_snapshot(self) -> list[dict[str, Any]]:
            return list(self.pending_approvals)

        async def run_result(
            self,
            message: str,
            *,
            session_mode: SessionMode = SessionMode.LOCAL_ASSISTANT,
        ) -> AgentInteractionResult:
            self.session_modes.append(session_mode)
            self.session_mode = session_mode
            return AgentInteractionResult(
                response=(
                    "Cần phê duyệt: opaque-id — local_write "
                    "[local_write/default] args={'safe': True}"
                ),
                finished=False,
                pending_approvals=tuple(self.pending_approvals),
                run_id="run-id",
                trace_id="trace-id",
                session_mode=session_mode,
                effective_classification=(
                    DataClassification.LOCAL_ONLY
                    if session_mode == SessionMode.LOCAL_ASSISTANT
                    else DataClassification.PUBLIC
                ),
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
                session_mode=self.session_mode,
                effective_classification=(
                    DataClassification.LOCAL_ONLY
                    if self.session_mode == SessionMode.LOCAL_ASSISTANT
                    else DataClassification.PUBLIC
                ),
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
        invalid_mode = client.post(
            "/chat",
            headers={"X-API-Key": "expected"},
            json={"message": "invalid", "session_mode": "unknown"},
        )
        session_id = chat_response.json()["session_id"]
        approvals = client.get(
            "/approvals",
            headers={
                "X-API-Key": "expected",
                "X-Session-ID": session_id,
            },
        )
        response = client.post(
            "/approvals/opaque-id/approve",
            headers={
                "X-API-Key": "expected",
                "X-Session-ID": session_id,
            },
            json={"always_allow": True},
        )
        public_response = client.post(
            "/chat",
            headers={"X-API-Key": "expected"},
            json={"message": "research", "session_mode": "public_research"},
        )

    assert chat_response.status_code == 200
    assert chat_response.json()["response"] == api_module.PENDING_APPROVAL_NOTICE
    assert set(chat_response.json()["pending_approvals"][0]) == {
        "id",
        "allow_always",
        "presentation",
    }
    serialized_chat = chat_response.text
    assert "args=" not in serialized_chat
    assert "local_write" not in serialized_chat
    assert "'safe'" not in serialized_chat
    assert chat_response.json()["session_mode"] == "local_assistant"
    assert chat_response.json()["effective_classification"] == "local_only"
    assert approvals.status_code == 200
    assert approvals.json() == chat_response.json()["pending_approvals"]
    assert invalid_mode.status_code == 422
    assert response.status_code == 200
    assert response.json()["response"] == "approved"
    assert response.json()["pending_approvals"] == []
    assert fake_agent.approved == ("opaque-id", True)
    assert public_response.status_code == 200
    assert public_response.json()["session_mode"] == "public_research"
    assert public_response.json()["effective_classification"] == "public"
    assert fake_agent.session_modes == [
        SessionMode.LOCAL_ASSISTANT,
        SessionMode.PUBLIC_RESEARCH,
    ]
