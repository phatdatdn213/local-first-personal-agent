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
        asset_version = re.search(r"app\.js\?v=([0-9a-f]{64})", dashboard)[1]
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
        auth_script = client.get("/static/js/auth.js").text
        focus_feature_script = client.get(
            "/static/js/features/focus/index.js",
        ).text
        pomodoro_script = client.get("/static/js/pomodoro.js").text
        pomodoro_alerts_script = client.get(
            "/static/js/pomodoro-alerts.js",
        ).text
        pomodoro_alert_channels_script = client.get(
            "/static/js/pomodoro-alert-channels.js",
        ).text
        chat_script = client.get("/static/js/chat.js").text
        approval_runtime_script = client.get(
            "/static/js/approval-runtime.js",
        ).text
        assistant_response_policy_script = client.get(
            "/static/js/assistant-response-policy.js",
        ).text
        navigation_script = client.get("/static/js/navigation.js").text
        refresh_script = client.get(
            "/static/js/refresh-coordinator.js",
        ).text
        panels_script = client.get("/static/js/panels.js").text
        panel_view_script = client.get("/static/js/panel-view.js").text
        speech_input_script = client.get(
            "/static/js/speech-input.js",
        ).text
        speech_input_state_script = client.get(
            "/static/js/speech-input-state.js",
        ).text
        speech_adapter_script = client.get(
            "/static/js/speech-recognition-adapter.js",
        ).text
        speech_output_script = client.get(
            "/static/js/speech-output.js",
        ).text
        speech_output_state_script = client.get(
            "/static/js/speech-output-state.js",
        ).text
        speech_synthesis_adapter_script = client.get(
            "/static/js/speech-synthesis-adapter.js",
        ).text
        voice_registry_script = client.get(
            "/static/js/voice-command-registry.js",
        ).text
        voice_parser_script = client.get(
            "/static/js/voice-command-parser.js",
        ).text
        voice_dialogue_script = client.get(
            "/static/js/voice-dialogue-parser.js",
        ).text
        voice_approval_script = client.get(
            "/static/js/voice-approval-state.js",
        ).text
        voice_approval_bridge_script = client.get(
            "/static/js/voice-approval-bridge.js",
        ).text
        voice_requests_script = client.get(
            "/static/js/voice-command-requests.js",
        ).text
        voice_controller_script = client.get(
            "/static/js/voice-command-controller.js",
        ).text
        voice_lifecycle_script = client.get(
            "/static/js/voice-command-lifecycle.js",
        ).text
        voice_restart_policy_script = client.get(
            "/static/js/voice-command-restart-policy.js",
        ).text
        voice_dialogue_contract_script = client.get(
            "/static/js/voice-command-dialogue.js",
        ).text
        voice_execution_script = client.get(
            "/static/js/voice-command-execution.js",
        ).text
        voice_runtime_script = client.get(
            "/static/js/voice-speech-runtime.js",
        ).text
        settings_script = client.get("/static/js/settings.js").text
        research_dynamic_script = client.get(
            "/static/js/research-dynamic-form.js",
        ).text
        knowledge_workspace_script = client.get(
            "/static/js/knowledge-workspace.js",
        ).text

    assert "Bật thông báo trên máy" in scripts
    assert 'data-feature-mount="tasks"' in dashboard
    assert 'data-feature-mount="inbox"' in dashboard
    assert 'data-panel="today"' in dashboard
    assert 'id="todayPriorityTodo"' in dashboard
    assert 'id="todayCockpitNextEvent"' in dashboard
    assert 'id="actionCenter"' in dashboard
    assert 'id="actionCenterCount"' in dashboard
    assert 'value="language_practice"' in dashboard
    assert 'id="cloudLanguageCoachFields"' in dashboard
    assert 'id="languageCoachTargetLanguage"' in dashboard
    assert 'id="languageCoachProficiencyLevel"' in dashboard
    assert "Cho phép lần này" in scripts
    assert "createRefreshCoordinator" in scripts
    assert "createNavigationController" in scripts
    assert 'showPanel("chat")' not in chat_script
    assert "createApprovalController" in approval_runtime_script
    assert "createApprovalController" not in chat_script
    assert 'setAttribute("aria-selected"' in navigation_script
    assert "Promise.allSettled" in refresh_script
    assert "delete_todo" in scripts
    assert "set_todo_reminder" in scripts
    assert "tro-li-api-key" in scripts
    assert "X-API-Key" in scripts
    assert 'data-panel="pomodoro"' in dashboard
    assert 'id="pomodoroStartPauseButton"' in dashboard
    assert "initializePomodoro" in scripts
    assert "tro-li-pomodoro-state-v4" in scripts
    assert "tro-li-pomodoro-state-v3" in scripts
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
    assert f'"/static/js/pomodoro-alert-channels.js?v={asset_version}"' in pomodoro_alerts_script
    assert 'from "./api.js"' not in pomodoro_alert_channels_script
    assert "fetch(" not in pomodoro_alert_channels_script
    assert "innerHTML" not in pomodoro_alert_channels_script
    assert "Notification" not in pomodoro_script
    assert "AudioContext" not in pomodoro_script
    assert focus_feature_script.index("initializePomodoroAlerts();") < focus_feature_script.index(
        "initializePomodoro();"
    )
    assert "createFocusFeature" in app_script
    assert 'featureRegistry.mount("focus")' in app_script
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
    assert 'id="endDailyFocusRunButton"' in dashboard
    assert 'id="focusCheckInCard"' in dashboard
    assert 'id="closeDailyFocusButton"' in dashboard
    assert 'id="progressReportPeriod"' in dashboard
    assert '<option value="month">Theo tháng</option>' in dashboard
    assert "initializeDailyFocus" in scripts
    assert "isPomodoroAutoRunActive" in focus_feature_script
    assert "autoRunFocusSessions" in daily_focus_script
    assert "tro-li-daily-focus-loop-v4" in scripts
    assert "tro-li-daily-focus-loop-v3" in scripts
    assert "tro-li-daily-focus-loop-v2" in scripts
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
    assert "createMorningBriefingsController" in scripts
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
    assert "refreshLocalResourceFeatures" in app_script
    assert 'featureRegistry.mount("calendar")' in app_script
    assert 'featureRegistry.mount("morning-briefings")' in app_script
    assert "fetchDashboardPanels" not in app_script
    assert 'id="speechInputToolbar"' in dashboard
    assert 'id="speechInputLanguage"' in dashboard
    assert 'id="installSpeechLanguageButton"' in dashboard
    assert 'id="stopSpeechInputButton"' in dashboard
    assert 'id="voiceCommandToggleButton"' in dashboard
    assert 'id="voiceCommandStatus"' in dashboard
    assert 'id="speechOutputStatus"' in dashboard
    assert 'id="speechOutputLanguage"' in dashboard
    assert 'id="speechOutputRate"' in dashboard
    assert 'id="autoReadChatResponse"' in dashboard
    assert 'id="readChatResponseButton"' in dashboard
    assert 'id="stopSpeechOutputButton"' in dashboard
    assert 'id="enableSpeechFeaturesButton"' in dashboard
    assert 'id="settingsOptionalVoiceStatus"' in dashboard
    assert re.search(r"Tự động đọc\s+mặc", dashboard)
    assert "Lệnh “Trợ lý”" in dashboard
    assert "trong 8 giây" in dashboard
    assert "sau 15 phút" in dashboard
    assert "Ngôn ngữ nhập liệu (nút Nói)" in dashboard
    assert "“Trợ lý, bắt đầu tập trung”" in dashboard
    assert "Từ kích hoạt không xác" in dashboard
    assert "nhận dạng ngay trên thiết bị" in dashboard
    assert 'id="chatInput"' in dashboard
    assert re.search(r'id="chatInput"\s+data-speech-input="true"', dashboard)
    assert 'id="cloudObjective"' in dashboard
    assert re.search(r'id="cloudObjective"\s+data-speech-input="true"', dashboard)
    assert 'id="apiKey"' in dashboard
    assert re.search(r'id="apiKey"\s+data-speech-input="off"', dashboard)
    assert 'id="cloudPromptOutput"' in dashboard
    assert re.search(r'id="cloudPromptOutput"\s+data-speech-input="off"', dashboard)
    assert 'id="cloudResultInput"' in dashboard
    assert re.search(r'id="cloudResultInput"\s+data-speech-input="off"', dashboard)
    assert "createOptionalVoiceSpeechRuntime" in app_script
    assert "createSettingsFeature" in app_script
    assert "initializeSpeechInput" not in app_script
    assert "initializeVoiceCommand" not in app_script
    assert "initializeSpeechOutput" not in app_script
    assert "onReadableAssistantResponse" in app_script
    assert voice_runtime_script.count("speechOutputController?.stop(") >= 2
    assert "speechInputController?.abort" in voice_runtime_script
    assert "voiceController?.disable" in voice_runtime_script
    assert 'purpose !== "voice_dialogue"' in voice_runtime_script
    assert "speakMessage(message, options)" in voice_runtime_script
    assert "{ voice: true }" in voice_runtime_script
    assert f'import("/static/js/speech-input.js?v={asset_version}")' in voice_runtime_script
    assert f'import("/static/js/speech-output.js?v={asset_version}")' in voice_runtime_script
    assert (
        f'import("/static/js/voice-command-execution.js?v={asset_version}")' in voice_runtime_script
    )
    assert (
        f'import("/static/js/voice-command-controller.js?v={asset_version}")'
        in voice_runtime_script
    )
    assert (
        f'import("/static/js/voice-command-requests.js?v={asset_version}")' in voice_runtime_script
    )
    assert 'from "./speech-input.js' not in app_script
    assert "optionalVoiceRuntime.initialize()" not in app_script
    assert "voiceRuntime.initialize()" in settings_script
    assert "voiceRuntime.destroy()" in settings_script
    assert "fetch(" not in voice_runtime_script
    assert "api(" not in voice_runtime_script
    assert "console." not in voice_runtime_script
    assert "console." not in auth_script
    assert "createVoiceCommandLifecycle" in voice_lifecycle_script
    assert "session_quota" in voice_restart_policy_script
    assert "normalizeVoiceCommandResult" in voice_dialogue_contract_script
    assert "createVoiceCommandExecutor" in voice_execution_script
    assert "reloadAll: reloadAfterAuthChange" in app_script
    assert "await specialistWorkspaceController.refresh()" in app_script
    assert "initializeKnowledgeWorkspace" in app_script
    assert "initializeKnowledgeSearch(" not in app_script
    assert "initializeAskMyKnowledge(" not in app_script
    assert "initializeResearchLibrary(" not in app_script
    assert "subscribeSpecialistAvailability" in knowledge_workspace_script
    assert "fetch(" not in knowledge_workspace_script
    assert "api(" not in knowledge_workspace_script
    assert "dataset.speechInput" in research_dynamic_script
    assert "processLocally = true" in speech_adapter_script
    assert "processLocally: true" in speech_adapter_script
    assert "webkitSpeechRecognition" not in speech_adapter_script
    assert "localService !== true" in speech_synthesis_adapter_script
    assert "prepareSpeechOutputText" in speech_output_script
    assert "parseVoiceApprovalReply" in voice_dialogue_script
    assert "selectVoiceApprovalCandidate" in voice_approval_script
    assert "createBoundVoiceApproval" in voice_approval_bridge_script
    assert "MAX_OUTPUT_CHARACTERS" in speech_output_state_script
    assert "isReadableAssistantResponse" in chat_script
    assert "createBoundVoiceApproval" in approval_runtime_script
    assert "createBoundVoiceApproval" not in chat_script
    assert "finished === true" in assistant_response_policy_script
    assert "pendingApprovals.length === 0" in assistant_response_policy_script
    assert "sendVoiceQuestion" not in chat_script
    assert "queueVoiceAgentCommand" not in chat_script
    assert '"trợ lý"' in voice_registry_script
    assert '"trợ lí"' not in voice_registry_script
    assert 'type: "add_todo"' in voice_parser_script
    assert 'type: "add_calendar_event"' in voice_parser_script
    assert 'type: "research_draft"' in voice_parser_script
    assert 'type: "ask"' not in voice_parser_script
    assert "parseVoiceCommandTranscript" in voice_controller_script
    assert "queueAgentCommand" not in voice_execution_script
    assert "buildVoiceTodoRequest" in voice_requests_script
    assert "buildVoiceCalendarRequest" in voice_requests_script
    assert "delete_todo" not in voice_registry_script
    assert "approve" not in voice_registry_script.lower()
    for local_script in (
        speech_input_script,
        speech_input_state_script,
        speech_adapter_script,
        speech_output_script,
        speech_output_state_script,
        speech_synthesis_adapter_script,
        assistant_response_policy_script,
        voice_registry_script,
        voice_parser_script,
        voice_dialogue_script,
        voice_approval_script,
        voice_approval_bridge_script,
        voice_execution_script,
        voice_requests_script,
        voice_controller_script,
    ):
        assert 'from "./api.js"' not in local_script
        assert "fetch(" not in local_script
        assert "localStorage" not in local_script
        assert "sessionStorage" not in local_script
        assert "console." not in local_script


def test_dashboard_has_external_assets_and_no_inline_handlers(tmp_path: Path):
    app = create_app(make_test_settings(tmp_path))
    with TestClient(app) as client:
        response = client.get("/dashboard")
        direct_static_response = client.get("/static/dashboard.html")
        todo_view_response = client.get("/static/js/todo-view.js")
        dashboard = response.text

    assert response.headers["cache-control"] == "no-store"
    assert (
        response.headers["permissions-policy"]
        == "microphone=(self), on-device-speech-recognition=(self)"
    )
    assert direct_static_response.headers["cache-control"] == "no-store"
    assert (
        direct_static_response.headers["content-security-policy"]
        == response.headers["content-security-policy"]
    )
    assert (
        direct_static_response.headers["permissions-policy"]
        == response.headers["permissions-policy"]
    )
    assert re.search(r'href="/static/dashboard-ux\.css\?v=[0-9a-f]{64}"', dashboard)
    assert 'href="/static/dashboard.css' not in dashboard
    assert re.search(r'src="/static/js/app\.js\?v=[a-zA-Z0-9._-]+"', dashboard)
    assert "<style" not in dashboard.lower()
    assert not re.search(r"<script(?![^>]*\bsrc=)", dashboard, re.IGNORECASE)
    assert not re.search(r"\son[a-z]+\s*=", dashboard, re.IGNORECASE)
    assert not re.search(r"\sstyle\s*=", dashboard, re.IGNORECASE)
    assert "HUMAN-IN-THE-LOOP" not in dashboard
    assert dashboard.count("<summary>Chi tiết kỹ thuật</summary>") == 2
    assert 'data-panel="cloud-handoff"' in dashboard
    assert "data-today-cockpit" in dashboard
    assert 'id="todayPriorityTodo"' in dashboard
    assert 'id="cloudHandoffForm"' in dashboard
    assert 'id="cloudPromptOutput"' in dashboard
    assert 'id="cloudPromptPreview"' in dashboard
    assert 'id="cloudTechnicalContract"' in dashboard
    assert 'id="cloudResearchFields"' in dashboard
    assert 'id="cloudRecipient"' in dashboard
    assert 'value="public_research_then_email_draft"' not in dashboard
    assert 'id="cloudExecutionProgress"' in dashboard
    assert 'id="researchCommonFields"' in dashboard
    assert 'id="researchIntentFields"' in dashboard
    assert 'id="researchAdvancedFields"' in dashboard
    assert 'id="researchAdvancedFieldList"' in dashboard
    assert 'id="cloudEmailFields"' in dashboard
    assert "Kiến thức &amp; Nghiên cứu" in dashboard
    assert 'data-feature-mount="knowledge-workspace"' in dashboard
    assert "Nghiên cứu với ChatGPT" not in dashboard
    assert "Trợ lý chuyên môn" in dashboard
    assert 'id="cloudExecutionChannel"' in dashboard
    assert "Trên máy (Local)" in dashboard
    assert "Bản xem trước trên không phải toàn bộ yêu cầu" in dashboard
    assert "Sao chép yêu cầu đầy đủ" in dashboard
    assert "Tạo prompt an toàn" not in dashboard
    assert "ChatGPT" not in dashboard
    assert 'id="prepareCloudPromptButton"' in dashboard
    assert re.search(
        r'id="prepareCloudPromptButton"[\s\S]*?type="submit"[\s\S]*?disabled',
        dashboard,
    )
    assert 'id="cloudResultInput"' in dashboard
    assert 'data-panel="research-library"' not in dashboard
    assert 'data-knowledge-workspace-tab="library"' in dashboard
    assert 'id="publicResearchSurface"' in dashboard
    assert 'id="publicResearchCapabilityStatus"' in dashboard
    assert 'id="researchSearchForm"' in dashboard
    assert 'id="researchList"' in dashboard
    assert 'id="researchDetailCard"' in dashboard
    assert "Cloud AI API chưa được cấu hình" not in dashboard

    element_ids = re.findall(r"""\bid=["']([^"']+)["']""", dashboard)
    assert len(element_ids) == len(set(element_ids))
    assert todo_view_response.status_code == 200
    assert todo_view_response.text.count("Bật thông báo trên máy") == 1


def test_static_assets_have_expected_mime_types(
    tmp_path: Path,
):
    app = create_app(make_test_settings(tmp_path))
    with TestClient(app) as client:
        asset_version = re.search(r"app\.js\?v=([0-9a-f]{64})", client.get("/dashboard").text)[1]
        ux_css = client.get("/static/dashboard-ux.css")
        versioned_ux_css = client.get(
            f"/static/dashboard-ux.css?v={asset_version}",
        )
        local_capabilities_css = client.get(
            "/static/css/ux-local-capabilities.css",
        )
        tokens_css = client.get("/static/css/tokens.css")
        base_css = client.get("/static/css/base.css")
        components_css = client.get("/static/css/components.css")
        ux_shell_css = client.get("/static/css/ux-shell.css")
        ux_responsive_css = client.get("/static/css/ux-responsive.css")
        ux_cloud_handoff_css = client.get("/static/css/ux-cloud-handoff.css")
        ux_research_css = client.get("/static/css/ux-research-library.css")
        ux_knowledge_css = client.get("/static/css/ux-knowledge-workspace.css")
        ux_speech_css = client.get("/static/css/ux-speech-input.css")
        ux_settings_css = client.get("/static/css/ux-settings.css")
        javascript = client.get("/static/js/app.js")
        versioned_javascript = client.get(
            f"/static/js/app.js?v={asset_version}",
        )
        malformed_version_javascript = client.get(
            "/static/js/app.js?v=not%20a%20safe%20version",
        )
        non_ascii_version_javascript = client.get(
            "/static/js/app.js?v=phi%C3%AAn-b%E1%BA%A3n",
        )
        approval_runtime_javascript = client.get("/static/js/approval-runtime.js")
        assistant_response_policy_javascript = client.get("/static/js/assistant-response-policy.js")
        speech_javascript = client.get("/static/js/speech-input.js")
        speech_state_javascript = client.get("/static/js/speech-input-state.js")
        speech_adapter_javascript = client.get("/static/js/speech-recognition-adapter.js")
        speech_output_javascript = client.get("/static/js/speech-output.js")
        speech_output_state_javascript = client.get("/static/js/speech-output-state.js")
        speech_synthesis_adapter_javascript = client.get("/static/js/speech-synthesis-adapter.js")
        voice_registry_javascript = client.get("/static/js/voice-command-registry.js")
        voice_parser_javascript = client.get("/static/js/voice-command-parser.js")
        voice_dialogue_javascript = client.get("/static/js/voice-dialogue-parser.js")
        voice_approval_javascript = client.get("/static/js/voice-approval-state.js")
        voice_approval_bridge_javascript = client.get("/static/js/voice-approval-bridge.js")
        voice_requests_javascript = client.get("/static/js/voice-command-requests.js")
        voice_controller_javascript = client.get("/static/js/voice-command-controller.js")
        voice_lifecycle_javascript = client.get("/static/js/voice-command-lifecycle.js")
        voice_restart_policy_javascript = client.get("/static/js/voice-command-restart-policy.js")
        voice_dialogue_contract_javascript = client.get("/static/js/voice-command-dialogue.js")
        voice_execution_javascript = client.get("/static/js/voice-command-execution.js")
        voice_runtime_javascript = client.get("/static/js/voice-speech-runtime.js")
        settings_javascript = client.get("/static/js/settings.js")
        cloud_javascript = client.get("/static/js/cloud-handoff.js")
        cloud_confirmation_javascript = client.get("/static/js/cloud-handoff-confirmation.js")
        cloud_preview_javascript = client.get("/static/js/cloud-prompt-preview.js")
        cloud_copy_javascript = client.get("/static/js/cloud-handoff-copy.js")
        cloud_operation_javascript = client.get("/static/js/cloud-handoff-operation.js")
        cloud_request_javascript = client.get("/static/js/cloud-handoff-request.js")
        cloud_presentation_javascript = client.get("/static/js/cloud-handoff-presentation.js")
        language_coach_registry_javascript = client.get("/static/js/language-coach-registry.js")
        language_coach_request_javascript = client.get("/static/js/language-coach-request.js")
        research_dynamic_javascript = client.get("/static/js/research-dynamic-form.js")
        research_registry_javascript = client.get("/static/js/research-intent-registry.js")
        research_state_javascript = client.get("/static/js/research-form-state.js")
        research_builder_javascript = client.get("/static/js/research-request-builder.js")
        research_javascript = client.get("/static/js/research-library.js")
        research_view_javascript = client.get("/static/js/research-library-view.js")
        knowledge_workspace_javascript = client.get("/static/js/knowledge-workspace.js")
        knowledge_workspace_view_javascript = client.get("/static/js/knowledge-workspace-view.js")
        knowledge_source_view_javascript = client.get("/static/js/knowledge-source-view.js")

    assert ux_css.status_code == 200
    assert ux_css.headers.get("content-type", "").startswith("text/css")
    assert local_capabilities_css.status_code == 200
    assert local_capabilities_css.headers.get("content-type", "").startswith("text/css")
    assert tokens_css.status_code == 200
    assert tokens_css.headers.get("content-type", "").startswith("text/css")
    assert base_css.status_code == 200
    assert base_css.headers.get("content-type", "").startswith("text/css")
    assert components_css.status_code == 200
    assert components_css.headers.get("content-type", "").startswith("text/css")
    assert ux_shell_css.status_code == 200
    assert ux_shell_css.headers.get("content-type", "").startswith("text/css")
    assert ux_responsive_css.status_code == 200
    assert ux_responsive_css.headers.get("content-type", "").startswith("text/css")
    assert ux_cloud_handoff_css.status_code == 200
    assert ux_cloud_handoff_css.headers.get("content-type", "").startswith("text/css")
    assert ux_research_css.status_code == 200
    assert ux_research_css.headers.get("content-type", "").startswith("text/css")
    assert ux_knowledge_css.status_code == 200
    assert ux_knowledge_css.headers.get("content-type", "").startswith("text/css")
    assert ux_speech_css.status_code == 200
    assert ux_speech_css.headers.get("content-type", "").startswith("text/css")
    assert ux_settings_css.status_code == 200
    assert ux_settings_css.headers.get("content-type", "").startswith("text/css")
    assert javascript.status_code == 200
    assert "javascript" in javascript.headers.get("content-type", "")
    assert javascript.headers["cache-control"] == "no-cache, must-revalidate"
    assert versioned_javascript.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert versioned_ux_css.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert malformed_version_javascript.headers["cache-control"] == "no-cache, must-revalidate"
    assert non_ascii_version_javascript.headers["cache-control"] == "no-cache, must-revalidate"
    assert approval_runtime_javascript.status_code == 200
    assert "javascript" in approval_runtime_javascript.headers.get("content-type", "")
    assert assistant_response_policy_javascript.status_code == 200
    assert "javascript" in assistant_response_policy_javascript.headers.get("content-type", "")
    assert speech_javascript.status_code == 200
    assert "javascript" in speech_javascript.headers.get("content-type", "")
    assert speech_state_javascript.status_code == 200
    assert "javascript" in speech_state_javascript.headers.get("content-type", "")
    assert speech_adapter_javascript.status_code == 200
    assert "javascript" in speech_adapter_javascript.headers.get("content-type", "")
    assert speech_output_javascript.status_code == 200
    assert "javascript" in speech_output_javascript.headers.get("content-type", "")
    assert speech_output_state_javascript.status_code == 200
    assert "javascript" in speech_output_state_javascript.headers.get("content-type", "")
    assert speech_synthesis_adapter_javascript.status_code == 200
    assert "javascript" in speech_synthesis_adapter_javascript.headers.get("content-type", "")
    assert voice_registry_javascript.status_code == 200
    assert "javascript" in voice_registry_javascript.headers.get("content-type", "")
    assert voice_parser_javascript.status_code == 200
    assert "javascript" in voice_parser_javascript.headers.get("content-type", "")
    assert voice_dialogue_javascript.status_code == 200
    assert "javascript" in voice_dialogue_javascript.headers.get("content-type", "")
    assert voice_approval_javascript.status_code == 200
    assert "javascript" in voice_approval_javascript.headers.get("content-type", "")
    assert voice_approval_bridge_javascript.status_code == 200
    assert "javascript" in voice_approval_bridge_javascript.headers.get("content-type", "")
    assert voice_requests_javascript.status_code == 200
    assert "javascript" in voice_requests_javascript.headers.get("content-type", "")
    assert voice_controller_javascript.status_code == 200
    assert "javascript" in voice_controller_javascript.headers.get("content-type", "")
    assert voice_lifecycle_javascript.status_code == 200
    assert "javascript" in voice_lifecycle_javascript.headers.get("content-type", "")
    assert voice_restart_policy_javascript.status_code == 200
    assert "javascript" in voice_restart_policy_javascript.headers.get("content-type", "")
    assert voice_dialogue_contract_javascript.status_code == 200
    assert "javascript" in voice_dialogue_contract_javascript.headers.get("content-type", "")
    assert voice_execution_javascript.status_code == 200
    assert "javascript" in voice_execution_javascript.headers.get("content-type", "")
    assert voice_runtime_javascript.status_code == 200
    assert "javascript" in voice_runtime_javascript.headers.get("content-type", "")
    assert settings_javascript.status_code == 200
    assert "javascript" in settings_javascript.headers.get("content-type", "")
    assert cloud_javascript.status_code == 200
    assert "javascript" in cloud_javascript.headers.get("content-type", "")
    assert cloud_confirmation_javascript.status_code == 200
    assert "javascript" in cloud_confirmation_javascript.headers.get("content-type", "")
    assert cloud_preview_javascript.status_code == 200
    assert "javascript" in cloud_preview_javascript.headers.get("content-type", "")
    assert cloud_copy_javascript.status_code == 200
    assert "javascript" in cloud_copy_javascript.headers.get("content-type", "")
    assert cloud_operation_javascript.status_code == 200
    assert "javascript" in cloud_operation_javascript.headers.get("content-type", "")
    assert cloud_request_javascript.status_code == 200
    assert "javascript" in cloud_request_javascript.headers.get("content-type", "")
    assert cloud_presentation_javascript.status_code == 200
    assert "javascript" in cloud_presentation_javascript.headers.get("content-type", "")
    assert language_coach_registry_javascript.status_code == 200
    assert "javascript" in language_coach_registry_javascript.headers.get("content-type", "")
    assert language_coach_request_javascript.status_code == 200
    assert "javascript" in language_coach_request_javascript.headers.get("content-type", "")
    assert research_dynamic_javascript.status_code == 200
    assert "javascript" in research_dynamic_javascript.headers.get("content-type", "")
    assert research_registry_javascript.status_code == 200
    assert "javascript" in research_registry_javascript.headers.get("content-type", "")
    assert research_state_javascript.status_code == 200
    assert "javascript" in research_state_javascript.headers.get("content-type", "")
    assert research_builder_javascript.status_code == 200
    assert "javascript" in research_builder_javascript.headers.get("content-type", "")
    assert research_javascript.status_code == 200
    assert "javascript" in research_javascript.headers.get("content-type", "")
    assert 'openPanel("cloud-handoff", { focus: true })' not in research_javascript.text
    assert "researchStartCloudButton" not in research_javascript.text
    assert "/orchestrator/cloud" not in research_javascript.text
    assert research_view_javascript.status_code == 200
    assert "javascript" in research_view_javascript.headers.get("content-type", "")
    assert knowledge_workspace_javascript.status_code == 200
    assert "javascript" in knowledge_workspace_javascript.headers.get("content-type", "")
    assert 'openPanel("cloud-handoff")' in knowledge_workspace_javascript.text
    assert 'element("cloudWorkflow")' in knowledge_workspace_javascript.text
    assert "fetch(" not in knowledge_workspace_javascript.text
    assert "api(" not in knowledge_workspace_javascript.text
    assert knowledge_workspace_view_javascript.status_code == 200
    assert "javascript" in knowledge_workspace_view_javascript.headers.get("content-type", "")
    assert knowledge_source_view_javascript.status_code == 200
    assert "javascript" in knowledge_source_view_javascript.headers.get("content-type", "")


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

    assert response.status_code == 403
    assert response.json()["error_code"] == "access_profile_denied"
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
