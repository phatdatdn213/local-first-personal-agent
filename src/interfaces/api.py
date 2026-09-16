"""FastAPI REST interface."""

from __future__ import annotations

import re

from collections.abc import Iterable, Mapping
from contextlib import asynccontextmanager
from pathlib import Path
from secrets import compare_digest
from typing import Any, Literal, cast

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from src.config.settings import Settings, get_settings
from src.core.agent import Agent
from src.core.access_profile import (
    AccessProfile,
    activity_action_allowed,
    build_route_matrix,
    calendar_action_allowed,
    capability_projection,
    decide_access,
    inbox_action_allowed,
    todo_action_allowed,
)
from src.core.bootstrap import bootstrap
from src.core.observability import EventTimer, emit_event, operation_context
from src.core.sessions import (
    SessionCapacityError,
    SessionManager,
    SessionNotFoundError,
)
from src.core.types import (
    AgentInteractionResult,
    DataClassification,
    SessionMode,
)
from src.delegation import AgentConnectorRegistry
from src.integrations.orchestrator_cloud import (
    OrchestratorCloudBridge,
    OrchestratorCloudBridgeError,
    build_default_orchestrator_cloud_bridge,
)
from src.interfaces.activity_history_api import create_activity_history_router
from src.interfaces.ask_my_knowledge_api import create_ask_my_knowledge_router
from src.interfaces.cloud_handoff_api import create_cloud_handoff_router
from src.interfaces.context_exchange_api import (
    create_context_exchange_router,
    create_personal_os_result_router,
    create_personal_os_local_router,
)
from src.services.personal_os import PersonalOSService, personal_os_error
from src.interfaces.knowledge_search_api import create_knowledge_search_router
from src.interfaces.inbox_api import create_inbox_router
from src.interfaces.mentor_project_execution_api import (
    create_mentor_project_execution_router,
)
from src.interfaces.projects_api import create_projects_router
from src.interfaces.research_api import create_research_router
from src.interfaces.secretary_api import create_secretary_router
from src.interfaces.secretary_automation_api import create_secretary_automation_router
from src.interfaces.secretary_proposal_api import create_secretary_proposal_router
from src.memory.profile import ProfileStore
from src.memory.store import DataStore
from src.services.activity_history import (
    ActivityHistoryService,
    RemoteActivityWriteError,
    RemoteActivityWriteService,
)
from src.services.calendar import (
    MAX_CALENDAR_DAYS_AHEAD,
    MAX_CALENDAR_EVENTS_PER_PAGE,
    MAX_CALENDAR_OFFSET,
    CalendarService,
    RemoteCalendarWriteError,
    RemoteCalendarWriteService,
)
from src.core.calendar_request import (
    MAX_LOCAL_CALENDAR_DESCRIPTION_CHARS,
    MAX_LOCAL_CALENDAR_LOCATION_CHARS,
    MAX_LOCAL_CALENDAR_TIMESTAMP_CHARS,
    MAX_LOCAL_CALENDAR_TITLE_CHARS,
)
from src.services.inbox import InboxService
from src.services.remote_inbox_capture import (
    RemoteInboxCaptureError,
    RemoteInboxCaptureService,
)
from src.services.ask_my_knowledge import AskMyKnowledgeService
from src.services.scheduler import SchedulerService
from src.services.knowledge_search import KnowledgeSearchService
from src.services.mentor_todo_proposals import (
    MAX_MENTOR_TODO_PROPOSALS,
    MentorTodoProposalError,
    MentorTodoSelection,
    build_mentor_todo_proposals,
)
from src.services.projects import ProjectService
from src.services.remote_project_write import (
    RemoteProjectWriteError,
    RemoteProjectWriteService,
)
from src.services.notes import (
    MAX_NOTE_SLUG_CHARS,
    MAX_REMOTE_NOTES_OFFSET,
    MAX_REMOTE_NOTES_PER_PAGE,
    NotesService,
)
from src.services.managed_markdown import VaultHealthScanner
from src.services.remote_knowledge_storage import (
    RemoteKnowledgeStorageError,
    RemoteKnowledgeStorageService,
)
from src.services.todos import TodoService, TodoStatus
from src.services.secretary_read import SecretaryReadError, SecretaryReadService
from src.services.daily_secretary_automation import (
    DailySecretaryAutomationService,
    LocalNotificationSink,
)
from src.services.secretary_automation_receipts import SecretaryAutomationReceiptStore
from src.services.secretary_proposals import SecretaryProposal, SecretaryProposalService
from src.integrations.macos_notification import load_daily_secretary_notification_sink
from src.services.context_exchange import (
    PersonalOSContextExchange,
    CanonicalContextSourceResolver,
    ContextExchangeError,
    ContextExchangeService,
    ContextSourceResolver,
)
from src.services.remote_todo_write import (
    MAX_REMOTE_TODO_DESCRIPTION_CHARS,
    RemoteTodoWriteError,
    RemoteTodoWriteService,
)
from src.core.types import ToolCall
from src.tools.registry import create_store

STATIC_DIR = Path(__file__).parent / "static"
DASHBOARD_PATH = STATIC_DIR / "dashboard.html"
PENDING_APPROVAL_NOTICE = (
    "Có hành động đang chờ bạn kiểm tra trong mục Hành động. Chưa có dữ liệu nào bị thay đổi."
)


def _approval_text(value: object, *, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:limit]


def _approval_presentation_for_http(value: object) -> dict[str, Any]:
    fallback = {
        "title": "Hành động chưa có mô tả an toàn",
        "description": (
            "Giao diện chưa thể giải thích rõ hành động này. "
            "Hành động chưa được thực hiện; hãy từ chối."
        ),
        "impact": "Hệ thống chưa xác định được tác động của hành động này.",
        "fields": [],
        "can_approve": False,
    }
    if not isinstance(value, Mapping):
        return fallback

    title = _approval_text(value.get("title"), limit=180)
    description = _approval_text(value.get("description"), limit=500)
    impact = _approval_text(value.get("impact"), limit=500)
    if not title or not description or not impact:
        return fallback

    fields: list[dict[str, Any]] = []
    raw_fields = value.get("fields")
    if isinstance(raw_fields, list) and len(raw_fields) > 12:
        return fallback
    if isinstance(raw_fields, list):
        for raw_field in raw_fields[:12]:
            if not isinstance(raw_field, Mapping):
                continue
            label = _approval_text(raw_field.get("label"), limit=80)
            is_diff = raw_field.get("format") == "diff"
            raw_value = raw_field.get("value")
            if is_diff and (
                not isinstance(raw_value, str)
                or not raw_value
                or len(raw_value) > 512 * 1024
                or re.search(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", raw_value)
            ):
                return fallback
            field_value = str(raw_value) if is_diff else _approval_text(raw_value, limit=1_200)
            if label and field_value:
                field: dict[str, Any] = {"label": label, "value": field_value}
                if raw_field.get("detail") is True:
                    field["detail"] = True
                if is_diff:
                    field["format"] = "diff"
                fields.append(field)

    return {
        "title": title,
        "description": description,
        "impact": impact,
        "fields": fields,
        "can_approve": value.get("can_approve") is True,
        "destructive": value.get("destructive") is True,
        "approve_label": _approval_text(value.get("approve_label"), limit=80),
    }


def _pending_approvals_for_http(
    actions: Iterable[object],
) -> list[dict[str, Any]]:
    """Project internal approval records onto the human-facing HTTP contract."""

    public_actions: list[dict[str, Any]] = []
    for action in actions:
        if not isinstance(action, Mapping):
            continue
        action_id = _approval_text(action.get("id"), limit=128)
        if not action_id:
            continue
        presentation = _approval_presentation_for_http(action.get("presentation"))
        public_actions.append(
            {
                "id": action_id,
                "allow_always": (
                    presentation["can_approve"] is True and action.get("allow_always") is True
                ),
                "presentation": presentation,
            }
        )
    return public_actions


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=20_000)
    session_mode: SessionMode = SessionMode.LOCAL_ASSISTANT


class ChatResponse(BaseModel):
    response: str
    finished: bool
    pending_approvals: list[dict[str, Any]] = Field(default_factory=list)
    session_id: str
    session_mode: SessionMode
    effective_classification: DataClassification
    run_id: str
    trace_id: str


class ApprovalRequest(BaseModel):
    always_allow: bool = False


class TodoProposalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal[
        "create_todo",
        "update_todo",
        "complete_todo",
        "archive_todo",
        "restore_todo",
    ] = "create_todo"
    todo_id: int | None = Field(default=None, ge=1)
    title: str = Field(default="", max_length=256)
    description: str = Field(default="", max_length=MAX_REMOTE_TODO_DESCRIPTION_CHARS)
    due_at: str | None = Field(default=None, max_length=64)


class TodoProposalResponse(BaseModel):
    session_id: str
    pending_approval: dict[str, Any]


class CalendarItemResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    title: str
    start_at: str
    source: str


class CalendarLocalActionRequest(BaseModel):
    """Browser input only; destination and external-sync authority are omitted."""

    model_config = ConfigDict(extra="forbid")

    action: Literal[
        "create_local_calendar_event",
        "update_local_calendar_event",
        "delete_local_calendar_event",
    ]
    event_id: int | None = Field(default=None, ge=1)
    title: str | None = Field(default=None, max_length=MAX_LOCAL_CALENDAR_TITLE_CHARS)
    start_at: str | None = Field(default=None, max_length=MAX_LOCAL_CALENDAR_TIMESTAMP_CHARS)
    end_at: str | None = Field(
        default=None,
        max_length=MAX_LOCAL_CALENDAR_TIMESTAMP_CHARS,
    )
    description: str | None = Field(
        default=None,
        max_length=MAX_LOCAL_CALENDAR_DESCRIPTION_CHARS,
    )
    location: str | None = Field(default=None, max_length=MAX_LOCAL_CALENDAR_LOCATION_CHARS)


class CalendarActionProposalResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str
    pending_approval: dict[str, Any]


class NoteSummaryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    title: str
    slug: str
    tags: list[str]
    created_at: str
    updated_at: str


class NoteDetailResponse(NoteSummaryResponse):
    content: str


class KnowledgeProposalResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str
    pending_approval: dict[str, Any]


class NoteMetadataReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["review_metadata"]
    slug: str = Field(min_length=1, max_length=MAX_NOTE_SLUG_CHARS)
    fingerprint: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")


class ScheduledTaskResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    title: str
    run_at: str | None = None
    cron: str | None = None
    channel: str
    status: str
    created_at: str
    last_run_at: str | None = None


class MentorTodoSelectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage_id: str = Field(min_length=2, max_length=2, pattern=r"^p[1-8]$")
    activity_index: int = Field(ge=0, le=7)
    due_at: str | None = Field(default=None, max_length=64)


class MentorTodoProposalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    selections: list[MentorTodoSelectionRequest] = Field(
        min_length=1,
        max_length=MAX_MENTOR_TODO_PROPOSALS,
    )


class MentorTodoProposalResponse(BaseModel):
    session_id: str
    proposals: list[dict[str, Any]]
    pending_approvals: list[dict[str, Any]]


def create_app(
    settings: Settings | None = None,
    *,
    connector_registry: AgentConnectorRegistry | None = None,
    orchestrator_cloud_bridge: OrchestratorCloudBridge | None = None,
    knowledge_search_service: KnowledgeSearchService | None = None,
    ask_my_knowledge_service: AskMyKnowledgeService | None = None,
    inbox_service: InboxService | None = None,
    context_source_resolver: ContextSourceResolver | None = None,
    personal_os_service: PersonalOSService | None = None,
    secretary_automation_service: DailySecretaryAutomationService | None = None,
    secretary_notification_sink: LocalNotificationSink | None = None,
) -> FastAPI:
    _settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.agent = None
        app.state.sessions = None
        app.state.scheduler = None
        app.state.remote_todo_write_service = None
        app.state.remote_project_write_service = None
        app.state.remote_calendar_write_service = None
        app.state.remote_inbox_capture_service = None
        app.state.remote_activity_write_service = None
        app.state.remote_knowledge_storage_service = None
        app.state.secretary_proposal_service = None
        app.state.context_exchange_service = None
        app.state.secretary_automation_service = None
        app.state.orchestrator_cloud_bridge = (
            orchestrator_cloud_bridge or build_default_orchestrator_cloud_bridge()
        )
        store, profile_store = create_store(_settings)
        app.state.store = store
        app.state.profile_store = profile_store
        app.state.knowledge_search_service = knowledge_search_service or KnowledgeSearchService(
            store,
            notes_dir=_settings.notes_dir,
            allowed_roots=_settings.allowed_read_roots,
        )
        app.state.ask_my_knowledge_service = ask_my_knowledge_service or AskMyKnowledgeService(
            app.state.knowledge_search_service,
            app.state.orchestrator_cloud_bridge,
        )
        app.state.inbox_service = inbox_service or InboxService(
            store,
            NotesService(store, _settings.notes_dir),
        )

        async def get_specialist_execution(execution_id: str) -> dict[str, Any]:
            getter = getattr(app.state.orchestrator_cloud_bridge, "get_execution", None)
            if not callable(getter):
                raise RemoteKnowledgeStorageError("specialist_result_unavailable", 503)
            return cast(dict[str, Any], await getter(execution_id))

        async def list_specialist_executions(**values: Any) -> dict[str, Any]:
            getter = getattr(app.state.orchestrator_cloud_bridge, "list_executions", None)
            if not callable(getter):
                raise SecretaryReadError("secretary_work_results_unavailable")
            return cast(dict[str, Any], await getter(**values))

        app.state.remote_knowledge_storage_service = RemoteKnowledgeStorageService(
            NotesService(store, _settings.notes_dir),
            VaultHealthScanner(store, _settings.notes_dir),
            get_specialist_execution,
            personal_os=personal_os_service,
        )
        app.state.personal_os_context_exchange = (
            PersonalOSContextExchange(
                personal_os_service, app.state.remote_knowledge_storage_service
            )
            if personal_os_service is not None
            else None
        )
        app.state.secretary_read_service = SecretaryReadService(
            store,
            NotesService(store, _settings.notes_dir),
            list_specialist_executions,
            get_specialist_execution,
            lambda: (
                ()
                if getattr(app.state, "secretary_proposal_service", None) is None
                else app.state.secretary_proposal_service.list_pending()
            ),
        )
        app.state.context_exchange_service = ContextExchangeService(
            context_source_resolver
            or CanonicalContextSourceResolver(
                store,
                NotesService(store, _settings.notes_dir),
            )
        )
        if _settings.access_profile is AccessProfile.TAILNET_TODO_WRITE:
            app.state.remote_todo_write_service = RemoteTodoWriteService(
                TodoService(store),
                backup_snapshot_id=_settings.remote_write_backup_snapshot_id,
            )
        secretary_offline_write = (
            _settings.access_profile is AccessProfile.LOCAL_FULL
            and len(_settings.remote_write_backup_snapshot_id) == 32
            and all(
                character in "0123456789abcdef"
                for character in _settings.remote_write_backup_snapshot_id
            )
        )
        if _settings.access_profile is AccessProfile.TAILNET_WORK_WRITE or secretary_offline_write:
            app.state.remote_todo_write_service = RemoteTodoWriteService(
                TodoService(store),
                backup_snapshot_id=_settings.remote_write_backup_snapshot_id,
            )
            app.state.remote_project_write_service = RemoteProjectWriteService(
                ProjectService(store),
                backup_snapshot_id=_settings.remote_write_backup_snapshot_id,
            )
            app.state.remote_calendar_write_service = RemoteCalendarWriteService(
                CalendarService(store, _settings),
                backup_snapshot_id=_settings.remote_write_backup_snapshot_id,
            )
            app.state.remote_inbox_capture_service = RemoteInboxCaptureService(
                app.state.inbox_service,
                backup_snapshot_id=_settings.remote_write_backup_snapshot_id,
            )
            app.state.remote_activity_write_service = RemoteActivityWriteService(
                ActivityHistoryService(store),
                backup_snapshot_id=_settings.remote_write_backup_snapshot_id,
            )
            app.state.secretary_proposal_service = SecretaryProposalService(
                inbox_writer=app.state.remote_inbox_capture_service,
                todo_writer=app.state.remote_todo_write_service,
                projects=ProjectService(store),
                project_writer=app.state.remote_project_write_service,
                knowledge_writer=app.state.remote_knowledge_storage_service,
            )
        app.state.secretary_automation_service = (
            secretary_automation_service
            or DailySecretaryAutomationService(
                reads=app.state.secretary_read_service,
                activity=ActivityHistoryService(store),
                receipts=SecretaryAutomationReceiptStore(
                    _settings.data_dir / "secretary-automation-receipts.json"
                ),
                proposals=app.state.secretary_proposal_service,
                notification_sink=(
                    secretary_notification_sink
                    if secretary_notification_sink is not None
                    else load_daily_secretary_notification_sink(_settings.data_dir)
                ),
            )
        )
        if _settings.llm_configured:
            if connector_registry is None:
                agent, boot_scheduler = await bootstrap(_settings)
            else:
                agent, boot_scheduler = await bootstrap(
                    _settings,
                    connector_registry=connector_registry,
                )
            app.state.agent = agent
            app.state.sessions = SessionManager(
                agent,
                max_count=_settings.session_max_count,
                ttl_seconds=_settings.session_ttl_minutes * 60,
            )
            app.state.scheduler = boot_scheduler
        yield
        active_sessions = cast(SessionManager | None, getattr(app.state, "sessions", None))
        active_scheduler = cast(
            SchedulerService | None,
            getattr(app.state, "scheduler", None),
        )
        active_cloud_bridge = cast(
            OrchestratorCloudBridge | None,
            getattr(app.state, "orchestrator_cloud_bridge", None),
        )
        if active_scheduler:
            await active_scheduler.stop()
            app.state.scheduler = None
        if active_sessions:
            await active_sessions.close()
            app.state.sessions = None
            app.state.agent = None
        if active_cloud_bridge:
            await active_cloud_bridge.close()
            app.state.orchestrator_cloud_bridge = None
        app.state.remote_todo_write_service = None
        app.state.remote_project_write_service = None
        app.state.remote_calendar_write_service = None
        app.state.remote_inbox_capture_service = None
        app.state.remote_activity_write_service = None
        app.state.secretary_read_service = None
        app.state.secretary_proposal_service = None
        app.state.context_exchange_service = None
        app.state.secretary_automation_service = None

    app = FastAPI(
        title="Trợ Lý Cá Nhân API",
        version="0.3.0",
        lifespan=lifespan,
    )
    app.mount(
        "/static",
        StaticFiles(directory=STATIC_DIR, html=False, follow_symlink=False),
        name="static",
    )
    access_route_matrix = build_route_matrix(
        STATIC_DIR, personal_os_enabled=personal_os_service is not None
    )

    @app.middleware("http")
    async def trace_http_request(request: Request, call_next):
        timer = EventTimer()
        with operation_context() as trace:
            try:
                request_host = (request.url.hostname or "").lower().rstrip(".")
                if request_host not in _settings.allowed_api_hosts:
                    response = JSONResponse(
                        status_code=400,
                        content={"detail": "Host không được phép.", "error_code": "host_denied"},
                    )
                else:
                    access_decision = decide_access(
                        _settings.access_profile,
                        access_route_matrix,
                        method=request.method,
                        path=request.url.path,
                    )
                    if not access_decision.allowed:
                        response = JSONResponse(
                            status_code=403,
                            content={
                                "detail": "Yêu cầu không được access profile hiện tại cho phép.",
                                "error_code": access_decision.error_code,
                            },
                        )
                    else:
                        content_length = request.headers.get("content-length")
                        oversized_cloud_request = False
                        if (
                            request.method in {"POST", "PUT", "PATCH"}
                            and request.url.path.startswith("/orchestrator/cloud")
                            and content_length is not None
                        ):
                            try:
                                oversized_cloud_request = int(content_length) > 160 * 1024
                            except ValueError:
                                oversized_cloud_request = True
                        if oversized_cloud_request:
                            response = JSONResponse(
                                status_code=413,
                                content={
                                    "detail": "Nội dung gửi tới Orchestrator vượt quá giới hạn."
                                },
                            )
                        else:
                            response = await call_next(request)
            except Exception as error:
                route = getattr(request.scope.get("route"), "path", "unmatched")
                emit_event(
                    "http.request.end",
                    method=request.method,
                    route=route,
                    status="error",
                    duration_ms=timer.elapsed_ms,
                    error_type=type(error).__name__,
                )
                raise
            route = getattr(request.scope.get("route"), "path", "unmatched")
            emit_event(
                "http.request.end",
                method=request.method,
                route=route,
                status="ok",
                status_code=response.status_code,
                duration_ms=timer.elapsed_ms,
            )
            response.headers["X-Trace-ID"] = trace.trace_id
            if not request.url.path.startswith("/static/"):
                response.headers["Cache-Control"] = "no-store"
            if request.url.path in {"/dashboard", "/static/dashboard.html"}:
                response.headers["Cache-Control"] = "no-store"
                response.headers["Content-Security-Policy"] = (
                    "default-src 'self'; connect-src 'self'; img-src 'self' data:; "
                    "style-src 'self'; script-src 'self'; base-uri 'none'; "
                    "frame-ancestors 'none'; form-action 'self'"
                )
                response.headers["Permissions-Policy"] = (
                    "microphone=(self), on-device-speech-recognition=(self)"
                )
            elif request.url.path == "/access-capabilities":
                response.headers["Cache-Control"] = "no-store"
            elif request.url.path.startswith("/orchestrator/cloud"):
                response.headers["Cache-Control"] = "no-store"
            elif request.url.path.startswith(("/research-notes", "/knowledge-search")):
                response.headers["Cache-Control"] = "no-store"
            elif request.url.path.startswith("/projects"):
                response.headers["Cache-Control"] = "no-store"
            elif request.url.path.startswith("/static/"):
                asset_version = request.query_params.get("v")
                version_is_safe = (
                    asset_version is not None
                    and 0 < len(asset_version) <= 80
                    and all(
                        character.isascii() and (character.isalnum() or character in "._-")
                        for character in asset_version
                    )
                )
                response.headers["Cache-Control"] = (
                    "public, max-age=31536000, immutable"
                    if version_is_safe
                    else "no-cache, must-revalidate"
                )
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["Referrer-Policy"] = "no-referrer"
            response.headers["X-Frame-Options"] = "DENY"
            return response

    @app.exception_handler(RequestValidationError)
    async def stable_request_validation_error(
        request: Request,
        error: RequestValidationError,
    ):
        if request.url.path.startswith(
            (
                "/orchestrator/cloud",
                "/research-notes",
                "/knowledge-search",
                "/projects",
                "/activity-history",
                "/inbox",
                "/todos/proposals",
                "/calendar/actions",
            )
        ):
            return JSONResponse(
                status_code=422,
                content={"detail": "Dữ liệu gửi lên không đúng định dạng."},
            )
        return await request_validation_exception_handler(request, error)

    def verify_api_key(x_api_key: str | None = Header(default=None)) -> None:
        if _settings.api_auth_required and not _settings.api_key:
            raise HTTPException(
                status_code=503,
                detail="Cần cấu hình API_KEY trước khi dùng API.",
            )
        if _settings.api_key and (
            x_api_key is None or not compare_digest(x_api_key, _settings.api_key)
        ):
            raise HTTPException(status_code=401, detail="Invalid API key")

    def verify_approval_access(x_api_key: str | None = Header(default=None)) -> None:
        if not _settings.api_key:
            raise HTTPException(
                status_code=503,
                detail="Cần cấu hình API_KEY trước khi phê duyệt qua HTTP.",
            )
        verify_api_key(x_api_key)

    def verify_cloud_access(x_api_key: str | None = Header(default=None)) -> None:
        if not _settings.api_key:
            raise HTTPException(
                status_code=503,
                detail="Cần cấu hình API_KEY trước khi dùng Cloud handoff.",
            )
        verify_api_key(x_api_key)

    def verify_research_access(x_api_key: str | None = Header(default=None)) -> None:
        if not _settings.api_key:
            raise HTTPException(
                status_code=503,
                detail="Cần cấu hình API_KEY trước khi đọc kho nghiên cứu.",
            )
        verify_api_key(x_api_key)

    def verify_knowledge_access(x_api_key: str | None = Header(default=None)) -> None:
        if not _settings.api_key:
            raise HTTPException(
                status_code=503,
                detail="Cần cấu hình API_KEY trước khi tìm kiến thức local.",
            )
        verify_api_key(x_api_key)

    def verify_projects_access(x_api_key: str | None = Header(default=None)) -> None:
        if not _settings.api_key:
            raise HTTPException(
                status_code=503,
                detail="Cần cấu hình API_KEY trước khi dùng Projects & Goals.",
            )
        verify_api_key(x_api_key)

    def verify_activity_access(x_api_key: str | None = Header(default=None)) -> None:
        if not _settings.api_key:
            raise HTTPException(
                status_code=503,
                detail="Cần cấu hình API_KEY trước khi dùng Activity History.",
            )
        verify_api_key(x_api_key)

    def verify_inbox_access(x_api_key: str | None = Header(default=None)) -> None:
        if not _settings.api_key:
            raise HTTPException(
                status_code=503,
                detail="Cần cấu hình API_KEY trước khi dùng Local Inbox.",
            )
        verify_api_key(x_api_key)

    def verify_secretary_access(x_api_key: str | None = Header(default=None)) -> None:
        if not _settings.api_key:
            raise HTTPException(
                status_code=503,
                detail="Cần cấu hình API_KEY trước khi dùng Secretary API.",
            )
        verify_api_key(x_api_key)

    def current_sessions() -> SessionManager:
        sessions = cast(SessionManager | None, getattr(app.state, "sessions", None))
        if sessions is None:
            raise HTTPException(status_code=503, detail="Agent chưa sẵn sàng")
        return sessions

    def root_agent() -> Agent:
        return current_sessions().root_agent

    def current_store() -> DataStore:
        store = cast(DataStore | None, getattr(app.state, "store", None))
        if store is None:
            raise HTTPException(status_code=503, detail="Data store chưa sẵn sàng")
        return store

    def current_cloud_bridge() -> OrchestratorCloudBridge:
        bridge = cast(
            OrchestratorCloudBridge | None,
            getattr(app.state, "orchestrator_cloud_bridge", None),
        )
        if bridge is None:
            raise HTTPException(status_code=503, detail="Orchestrator chưa sẵn sàng")
        return bridge

    def current_profile_store() -> ProfileStore:
        profile_store = cast(
            ProfileStore | None,
            getattr(app.state, "profile_store", None),
        )
        if profile_store is None:
            raise HTTPException(status_code=503, detail="Profile store chưa sẵn sàng")
        return profile_store

    def current_knowledge_search_service() -> KnowledgeSearchService:
        service = cast(
            KnowledgeSearchService | None,
            getattr(app.state, "knowledge_search_service", None),
        )
        if service is None:
            raise HTTPException(
                status_code=503,
                detail="Tìm kiếm kiến thức local chưa sẵn sàng.",
            )
        return service

    def current_ask_my_knowledge_service() -> AskMyKnowledgeService:
        service = cast(
            AskMyKnowledgeService | None,
            getattr(app.state, "ask_my_knowledge_service", None),
        )
        if service is None:
            raise HTTPException(
                status_code=503,
                detail="Ask My Knowledge chưa sẵn sàng.",
            )
        return service

    def current_project_service() -> ProjectService:
        return ProjectService(current_store())

    def current_todo_service() -> TodoService:
        return TodoService(current_store())

    def current_secretary_read_service() -> SecretaryReadService:
        service = cast(
            SecretaryReadService | None,
            getattr(app.state, "secretary_read_service", None),
        )
        if service is None:
            raise HTTPException(status_code=503, detail="Secretary API chưa sẵn sàng.")
        return service

    def current_secretary_proposal_service() -> SecretaryProposalService:
        service = cast(
            SecretaryProposalService | None,
            getattr(app.state, "secretary_proposal_service", None),
        )
        if service is None:
            raise HTTPException(
                status_code=503,
                detail="Secretary proposal chưa có verified backup binding.",
            )
        return service

    def current_secretary_automation_service() -> DailySecretaryAutomationService:
        service = cast(
            DailySecretaryAutomationService | None,
            getattr(app.state, "secretary_automation_service", None),
        )
        if service is None:
            raise HTTPException(status_code=503, detail="Daily Secretary chưa sẵn sàng.")
        return service

    def current_context_exchange_service() -> ContextExchangeService:
        service = cast(
            ContextExchangeService | None,
            getattr(app.state, "context_exchange_service", None),
        )
        if service is None:
            raise HTTPException(status_code=503, detail="Context Package chưa sẵn sàng.")
        return service

    def context_exchange_error(error: ContextExchangeError) -> HTTPException:
        return HTTPException(
            status_code=error.status_code,
            detail={
                "message": "Không thể xử lý Context Package.",
                "error_code": error.code,
            },
        )

    def list_pending_secretary_proposals() -> tuple[Any, ...]:
        service = cast(
            SecretaryProposalService | None,
            getattr(app.state, "secretary_proposal_service", None),
        )
        context = cast(
            ContextExchangeService | None,
            getattr(app.state, "context_exchange_service", None),
        )
        knowledge = cast(
            RemoteKnowledgeStorageService | None,
            getattr(app.state, "remote_knowledge_storage_service", None),
        )
        personal_os_pending = (
            ()
            if knowledge is None
            else tuple(
                SecretaryProposal(session_id, pending)
                for session_id, pending in knowledge.list_pending_personal_os()
            )
        )
        return (
            (() if service is None else service.list_pending())
            + (() if context is None else context.list_pending())
            + personal_os_pending
        )

    def current_remote_todo_write_service() -> RemoteTodoWriteService:
        service = cast(
            RemoteTodoWriteService | None,
            getattr(app.state, "remote_todo_write_service", None),
        )
        if service is None:
            raise HTTPException(
                status_code=503,
                detail="Remote Todo write chưa được kích hoạt an toàn.",
            )
        return service

    def remote_todo_error(error: RemoteTodoWriteError) -> HTTPException:
        return HTTPException(
            status_code=error.status_code,
            detail={
                "message": "Không thể xử lý remote Todo write.",
                "error_code": error.code,
            },
        )

    def current_remote_project_write_service() -> RemoteProjectWriteService:
        service = cast(
            RemoteProjectWriteService | None,
            getattr(app.state, "remote_project_write_service", None),
        )
        if service is None:
            raise HTTPException(
                status_code=503,
                detail="Remote Project write chưa được kích hoạt an toàn.",
            )
        return service

    def remote_project_error(error: RemoteProjectWriteError) -> HTTPException:
        return HTTPException(
            status_code=error.status_code,
            detail={
                "message": "Không thể xử lý remote Project write.",
                "error_code": error.code,
            },
        )

    def current_remote_calendar_write_service() -> RemoteCalendarWriteService:
        service = cast(
            RemoteCalendarWriteService | None,
            getattr(app.state, "remote_calendar_write_service", None),
        )
        if service is None:
            raise HTTPException(
                status_code=503,
                detail="Remote Calendar write chưa được kích hoạt an toàn.",
            )
        return service

    def remote_calendar_error(error: RemoteCalendarWriteError) -> HTTPException:
        return HTTPException(
            status_code=error.status_code,
            detail={
                "message": "Không thể xử lý remote Calendar write.",
                "error_code": error.code,
            },
        )

    def current_remote_inbox_capture_service() -> RemoteInboxCaptureService:
        service = cast(
            RemoteInboxCaptureService | None,
            getattr(app.state, "remote_inbox_capture_service", None),
        )
        if service is None:
            raise HTTPException(
                status_code=503,
                detail="Remote Inbox capture chưa được kích hoạt an toàn.",
            )
        return service

    def remote_inbox_error(error: RemoteInboxCaptureError) -> HTTPException:
        return HTTPException(
            status_code=error.status_code,
            detail={
                "message": "Không thể xử lý remote Inbox capture.",
                "error_code": error.code,
            },
        )

    def current_remote_knowledge_storage_service() -> RemoteKnowledgeStorageService:
        service = cast(
            RemoteKnowledgeStorageService | None,
            getattr(app.state, "remote_knowledge_storage_service", None),
        )
        if service is None:
            raise HTTPException(status_code=503, detail="Kho Kiến thức chưa sẵn sàng.")
        return service

    def remote_knowledge_error(error: RemoteKnowledgeStorageError) -> HTTPException:
        if error.code.startswith("personal_os_"):
            view = personal_os_error(error)
            return HTTPException(
                view.status_code, detail={"error_code": view.error_code, "message": view.message}
            )
        return HTTPException(
            status_code=error.status_code,
            detail={
                "message": "Không thể xử lý lưu trữ Kiến thức.",
                "error_code": error.code,
            },
        )

    def current_activity_service() -> ActivityHistoryService:
        return ActivityHistoryService(current_store())

    def current_remote_activity_write_service() -> RemoteActivityWriteService:
        service = cast(
            RemoteActivityWriteService | None,
            getattr(app.state, "remote_activity_write_service", None),
        )
        if service is None:
            raise HTTPException(
                status_code=503,
                detail="Remote Activity write chưa được kích hoạt an toàn.",
            )
        return service

    def remote_activity_error(error: RemoteActivityWriteError) -> HTTPException:
        return HTTPException(
            status_code=error.status_code,
            detail={
                "message": "Không thể xử lý remote Activity write.",
                "error_code": error.code,
            },
        )

    def current_inbox_service() -> InboxService:
        service = cast(
            InboxService | None,
            getattr(app.state, "inbox_service", None),
        )
        if service is None:
            raise HTTPException(status_code=503, detail="Local Inbox chưa sẵn sàng.")
        return service

    def chat_response(
        result: AgentInteractionResult,
        session_id: str,
    ) -> ChatResponse:
        has_pending_approval = bool(result.pending_approvals)
        return ChatResponse(
            response=(PENDING_APPROVAL_NOTICE if has_pending_approval else result.response),
            finished=result.finished,
            pending_approvals=_pending_approvals_for_http(result.pending_approvals),
            session_id=session_id,
            session_mode=result.session_mode,
            effective_classification=result.effective_classification,
            run_id=result.run_id,
            trace_id=result.trace_id,
        )

    async def get_or_create_session(session_id: str | None) -> str:
        if session_id:
            return session_id
        try:
            return await current_sessions().create()
        except SessionCapacityError as error:
            raise HTTPException(status_code=429, detail=str(error)) from None

    async def stage_project_action(
        tool_call: ToolCall,
        session_id: str | None,
    ) -> tuple[str, list[dict[str, Any]]]:
        if _settings.access_profile is AccessProfile.TAILNET_WORK_WRITE:
            try:
                active_session_id, staged = current_remote_project_write_service().stage(
                    tool_call,
                    session_id=session_id,
                )
            except RemoteProjectWriteError as error:
                raise remote_project_error(error) from None
            return (
                active_session_id,
                _pending_approvals_for_http(staged.pending_approvals),
            )
        active_session_id = await get_or_create_session(session_id)
        try:
            async with current_sessions().lease(active_session_id) as lease:
                staged = await lease.agent.stage_project_approval(tool_call)
        except SessionNotFoundError:
            raise HTTPException(status_code=404, detail="Phiên không tồn tại.") from None
        return (
            active_session_id,
            _pending_approvals_for_http(staged.pending_approvals),
        )

    async def stage_activity_action(
        tool_call: ToolCall,
        session_id: str | None,
    ) -> tuple[str, list[dict[str, Any]]]:
        if _settings.access_profile is AccessProfile.TAILNET_WORK_WRITE:
            if not activity_action_allowed(_settings.access_profile, tool_call.name):
                raise HTTPException(status_code=403, detail="access_profile_denied")
            try:
                active_session_id, staged = current_remote_activity_write_service().stage(
                    tool_call,
                    session_id=session_id,
                )
            except RemoteActivityWriteError as error:
                raise remote_activity_error(error) from None
            return active_session_id, _pending_approvals_for_http(staged.pending_approvals)
        active_session_id = await get_or_create_session(session_id)
        try:
            async with current_sessions().lease(active_session_id) as lease:
                staged = await lease.agent.stage_activity_approval(tool_call)
        except SessionNotFoundError:
            raise HTTPException(status_code=404, detail="Phiên không tồn tại.") from None
        return (
            active_session_id,
            _pending_approvals_for_http(staged.pending_approvals),
        )

    async def stage_inbox_action(
        tool_call: ToolCall,
        session_id: str | None,
    ) -> tuple[str, list[dict[str, Any]]]:
        if _settings.access_profile is AccessProfile.TAILNET_WORK_WRITE:
            try:
                active_session_id, staged = current_remote_inbox_capture_service().stage(
                    tool_call,
                    session_id=session_id,
                )
            except RemoteInboxCaptureError as error:
                raise remote_inbox_error(error) from None
            return active_session_id, _pending_approvals_for_http(staged.pending_approvals)
        active_session_id = await get_or_create_session(session_id)
        try:
            async with current_sessions().lease(active_session_id) as lease:
                staged = await lease.agent.stage_inbox_approval(tool_call)
        except SessionNotFoundError:
            raise HTTPException(status_code=404, detail="Phiên không tồn tại.") from None
        return active_session_id, _pending_approvals_for_http(staged.pending_approvals)

    def require_session_id(session_id: str | None) -> str:
        if not session_id:
            raise HTTPException(status_code=400, detail="Thiếu X-Session-ID.")
        return session_id

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": "0.3.0"}

    @app.get("/dashboard")
    def dashboard() -> FileResponse:
        if not DASHBOARD_PATH.exists():
            raise HTTPException(status_code=404, detail="Dashboard not found")
        return FileResponse(DASHBOARD_PATH)

    @app.get("/access-capabilities", dependencies=[Depends(verify_api_key)])
    def access_capabilities() -> dict[str, object]:
        return capability_projection(
            _settings.access_profile,
            access_route_matrix,
            chat_available=_settings.llm_provider != "disabled",
            personal_os_available=personal_os_service is not None,
            timezone_name=_settings.scheduler_timezone,
        )

    @app.post("/chat", response_model=ChatResponse, dependencies=[Depends(verify_api_key)])
    async def chat(
        req: ChatRequest,
        x_session_id: str | None = Header(default=None),
    ) -> ChatResponse:
        session_id = await get_or_create_session(x_session_id)
        try:
            async with current_sessions().lease(session_id) as lease:
                result = await lease.agent.run_result(
                    req.message,
                    session_mode=req.session_mode,
                )
                return chat_response(result, lease.session_id)
        except SessionNotFoundError:
            raise HTTPException(
                status_code=404,
                detail="Phiên không tồn tại hoặc đã hết hạn.",
            ) from None

    @app.get("/approvals", dependencies=[Depends(verify_approval_access)])
    async def list_approvals(
        x_session_id: str | None = Header(default=None),
    ) -> list[dict[str, Any]]:
        session_id = require_session_id(x_session_id)
        context_service = current_context_exchange_service()
        if context_service.owns_session(session_id):
            try:
                return context_service.pending(session_id)
            except ContextExchangeError as error:
                raise context_exchange_error(error) from None
        knowledge_service = current_remote_knowledge_storage_service()
        if knowledge_service.owns_session(session_id):
            try:
                return knowledge_service.pending(session_id)
            except RemoteKnowledgeStorageError as error:
                raise remote_knowledge_error(error) from None
        if getattr(app.state, "secretary_proposal_service", None) is not None:
            inbox_writer = current_remote_inbox_capture_service()
            if inbox_writer.owns_session(session_id):
                try:
                    return inbox_writer.pending(session_id)
                except RemoteInboxCaptureError as error:
                    raise remote_inbox_error(error) from None
            todo_writer = current_remote_todo_write_service()
            if todo_writer.owns_session(session_id):
                try:
                    return todo_writer.pending(session_id)
                except RemoteTodoWriteError as error:
                    raise remote_todo_error(error) from None
            project_writer = current_remote_project_write_service()
            if project_writer.owns_session(session_id):
                try:
                    return project_writer.pending(session_id)
                except RemoteProjectWriteError as error:
                    raise remote_project_error(error) from None
        if _settings.access_profile is AccessProfile.TAILNET_WORK_WRITE:
            inbox_service = current_remote_inbox_capture_service()
            if inbox_service.owns_session(session_id):
                try:
                    return inbox_service.pending(session_id)
                except RemoteInboxCaptureError as error:
                    raise remote_inbox_error(error) from None
            calendar_service = current_remote_calendar_write_service()
            if calendar_service.owns_session(session_id):
                try:
                    return calendar_service.pending(session_id)
                except RemoteCalendarWriteError as error:
                    raise remote_calendar_error(error) from None
            activity_service = current_remote_activity_write_service()
            if activity_service.owns_session(session_id):
                try:
                    return activity_service.pending(session_id)
                except RemoteActivityWriteError as error:
                    raise remote_activity_error(error) from None
            todo_service = current_remote_todo_write_service()
            if todo_service.owns_session(session_id):
                try:
                    return todo_service.pending(session_id)
                except RemoteTodoWriteError as error:
                    raise remote_todo_error(error) from None
            try:
                return current_remote_project_write_service().pending(session_id)
            except RemoteProjectWriteError as error:
                raise remote_project_error(error) from None
        if _settings.access_profile is AccessProfile.TAILNET_TODO_WRITE:
            try:
                return current_remote_todo_write_service().pending(session_id)
            except RemoteTodoWriteError as error:
                raise remote_todo_error(error) from None
        try:
            async with current_sessions().lease(session_id) as lease:
                return _pending_approvals_for_http(await lease.agent.pending_approvals_snapshot())
        except SessionNotFoundError:
            raise HTTPException(status_code=404, detail="Phiên không tồn tại.") from None

    @app.post(
        "/approvals/{action_id}/approve",
        response_model=ChatResponse,
        dependencies=[Depends(verify_approval_access)],
    )
    async def approve_action(
        action_id: str,
        req: ApprovalRequest,
        x_session_id: str | None = Header(default=None),
    ) -> ChatResponse:
        session_id = require_session_id(x_session_id)
        context_service = current_context_exchange_service()
        if context_service.owns_action(action_id):
            try:
                result = context_service.approve(
                    session_id=session_id,
                    action_id=action_id,
                    always_allow=req.always_allow,
                )
            except ContextExchangeError as error:
                raise context_exchange_error(error) from None
            return chat_response(result, session_id)
        knowledge_service = current_remote_knowledge_storage_service()
        if knowledge_service.owns_action(action_id):
            try:
                result = await knowledge_service.approve(
                    session_id=session_id,
                    action_id=action_id,
                    always_allow=req.always_allow,
                )
            except RemoteKnowledgeStorageError as error:
                raise remote_knowledge_error(error) from None
            return chat_response(result, session_id)
        if getattr(app.state, "secretary_proposal_service", None) is not None:
            if RemoteInboxCaptureService.owns_action(action_id):
                try:
                    result = current_remote_inbox_capture_service().approve(
                        session_id=session_id,
                        action_id=action_id,
                        always_allow=req.always_allow,
                    )
                except RemoteInboxCaptureError as error:
                    raise remote_inbox_error(error) from None
                return chat_response(result, session_id)
            if RemoteTodoWriteService.owns_action(action_id):
                try:
                    result = current_remote_todo_write_service().approve(
                        session_id=session_id,
                        action_id=action_id,
                        always_allow=req.always_allow,
                    )
                except RemoteTodoWriteError as error:
                    raise remote_todo_error(error) from None
                return chat_response(result, session_id)
            project_writer = current_remote_project_write_service()
            if project_writer.owns_session(session_id):
                try:
                    result = project_writer.approve(
                        session_id=session_id,
                        action_id=action_id,
                        always_allow=req.always_allow,
                    )
                except RemoteProjectWriteError as error:
                    raise remote_project_error(error) from None
                return chat_response(result, session_id)
        if _settings.access_profile is AccessProfile.TAILNET_WORK_WRITE:
            if RemoteInboxCaptureService.owns_action(action_id):
                try:
                    result = current_remote_inbox_capture_service().approve(
                        session_id=session_id,
                        action_id=action_id,
                        always_allow=req.always_allow,
                    )
                except RemoteInboxCaptureError as error:
                    raise remote_inbox_error(error) from None
                return chat_response(result, session_id)
            if RemoteCalendarWriteService.owns_action(action_id):
                try:
                    result = current_remote_calendar_write_service().approve(
                        session_id=session_id,
                        action_id=action_id,
                        always_allow=req.always_allow,
                    )
                except RemoteCalendarWriteError as error:
                    raise remote_calendar_error(error) from None
                return chat_response(result, session_id)
            if RemoteActivityWriteService.owns_action(action_id):
                try:
                    result = current_remote_activity_write_service().approve(
                        session_id=session_id,
                        action_id=action_id,
                        always_allow=req.always_allow,
                    )
                except RemoteActivityWriteError as error:
                    raise remote_activity_error(error) from None
                return chat_response(result, session_id)
            if RemoteTodoWriteService.owns_action(action_id):
                try:
                    result = current_remote_todo_write_service().approve(
                        session_id=session_id,
                        action_id=action_id,
                        always_allow=req.always_allow,
                    )
                except RemoteTodoWriteError as error:
                    raise remote_todo_error(error) from None
                return chat_response(result, session_id)
            try:
                result = current_remote_project_write_service().approve(
                    session_id=session_id,
                    action_id=action_id,
                    always_allow=req.always_allow,
                )
            except RemoteProjectWriteError as error:
                raise remote_project_error(error) from None
            return chat_response(result, session_id)
        if _settings.access_profile is AccessProfile.TAILNET_TODO_WRITE:
            try:
                result = current_remote_todo_write_service().approve(
                    session_id=session_id,
                    action_id=action_id,
                    always_allow=req.always_allow,
                )
            except RemoteTodoWriteError as error:
                raise remote_todo_error(error) from None
            return chat_response(result, session_id)
        try:
            async with current_sessions().lease(session_id) as lease:
                result = await lease.agent.approve_result(
                    action_id,
                    always_allow=req.always_allow,
                )
                return chat_response(result, lease.session_id)
        except SessionNotFoundError:
            raise HTTPException(status_code=404, detail="Phiên không tồn tại.") from None

    @app.post(
        "/approvals/{action_id}/reject",
        response_model=ChatResponse,
        dependencies=[Depends(verify_approval_access)],
    )
    async def reject_action(
        action_id: str,
        x_session_id: str | None = Header(default=None),
    ) -> ChatResponse:
        session_id = require_session_id(x_session_id)
        context_service = current_context_exchange_service()
        if context_service.owns_action(action_id):
            try:
                result = context_service.reject(
                    session_id=session_id,
                    action_id=action_id,
                )
            except ContextExchangeError as error:
                raise context_exchange_error(error) from None
            return chat_response(result, session_id)
        knowledge_service = current_remote_knowledge_storage_service()
        if knowledge_service.owns_action(action_id):
            try:
                result = knowledge_service.reject(session_id=session_id, action_id=action_id)
            except RemoteKnowledgeStorageError as error:
                raise remote_knowledge_error(error) from None
            return chat_response(result, session_id)
        if getattr(app.state, "secretary_proposal_service", None) is not None:
            if RemoteInboxCaptureService.owns_action(action_id):
                try:
                    result = current_remote_inbox_capture_service().reject(
                        session_id=session_id,
                        action_id=action_id,
                    )
                except RemoteInboxCaptureError as error:
                    raise remote_inbox_error(error) from None
                return chat_response(result, session_id)
            if RemoteTodoWriteService.owns_action(action_id):
                try:
                    result = current_remote_todo_write_service().reject(
                        session_id=session_id,
                        action_id=action_id,
                    )
                except RemoteTodoWriteError as error:
                    raise remote_todo_error(error) from None
                return chat_response(result, session_id)
            project_writer = current_remote_project_write_service()
            if project_writer.owns_session(session_id):
                try:
                    result = project_writer.reject(
                        session_id=session_id,
                        action_id=action_id,
                    )
                except RemoteProjectWriteError as error:
                    raise remote_project_error(error) from None
                return chat_response(result, session_id)
        if _settings.access_profile is AccessProfile.TAILNET_WORK_WRITE:
            if RemoteInboxCaptureService.owns_action(action_id):
                try:
                    result = current_remote_inbox_capture_service().reject(
                        session_id=session_id,
                        action_id=action_id,
                    )
                except RemoteInboxCaptureError as error:
                    raise remote_inbox_error(error) from None
                return chat_response(result, session_id)
            if RemoteCalendarWriteService.owns_action(action_id):
                try:
                    result = current_remote_calendar_write_service().reject(
                        session_id=session_id,
                        action_id=action_id,
                    )
                except RemoteCalendarWriteError as error:
                    raise remote_calendar_error(error) from None
                return chat_response(result, session_id)
            if RemoteActivityWriteService.owns_action(action_id):
                try:
                    result = current_remote_activity_write_service().reject(
                        session_id=session_id,
                        action_id=action_id,
                    )
                except RemoteActivityWriteError as error:
                    raise remote_activity_error(error) from None
                return chat_response(result, session_id)
            if RemoteTodoWriteService.owns_action(action_id):
                try:
                    result = current_remote_todo_write_service().reject(
                        session_id=session_id,
                        action_id=action_id,
                    )
                except RemoteTodoWriteError as error:
                    raise remote_todo_error(error) from None
                return chat_response(result, session_id)
            try:
                result = current_remote_project_write_service().reject(
                    session_id=session_id,
                    action_id=action_id,
                )
            except RemoteProjectWriteError as error:
                raise remote_project_error(error) from None
            return chat_response(result, session_id)
        if _settings.access_profile is AccessProfile.TAILNET_TODO_WRITE:
            try:
                result = current_remote_todo_write_service().reject(
                    session_id=session_id,
                    action_id=action_id,
                )
            except RemoteTodoWriteError as error:
                raise remote_todo_error(error) from None
            return chat_response(result, session_id)
        try:
            async with current_sessions().lease(session_id) as lease:
                result = await lease.agent.reject_result(action_id)
                return chat_response(result, lease.session_id)
        except SessionNotFoundError:
            raise HTTPException(status_code=404, detail="Phiên không tồn tại.") from None

    @app.delete("/session", dependencies=[Depends(verify_api_key)])
    async def delete_session(
        x_session_id: str | None = Header(default=None),
    ) -> dict[str, bool]:
        session_id = require_session_id(x_session_id)
        return {"deleted": await current_sessions().delete(session_id)}

    @app.get("/approval-grants", dependencies=[Depends(verify_approval_access)])
    def list_approval_grants() -> list[dict[str, Any]]:
        return root_agent().approval_grants

    @app.delete(
        "/approval-grants/{tool_name}",
        dependencies=[Depends(verify_approval_access)],
    )
    def revoke_approval_grant(tool_name: str, scope: str) -> dict[str, bool]:
        revoked = root_agent().revoke_approval_grant(tool_name, scope)
        return {"revoked": revoked}

    @app.get("/todos", dependencies=[Depends(verify_api_key)])
    def list_todos(
        include_completed: bool = False,
        include_archived: bool = False,
        status: TodoStatus | None = None,
    ) -> list[dict[str, Any]]:
        return TodoService(current_store()).list(
            include_completed=include_completed,
            include_archived=include_archived,
            status=status,
        )

    @app.post(
        "/todos/proposals",
        response_model=TodoProposalResponse,
        dependencies=[Depends(verify_approval_access)],
    )
    def propose_todo(
        req: TodoProposalRequest,
        x_session_id: str | None = Header(default=None),
    ) -> TodoProposalResponse:
        if not todo_action_allowed(_settings.access_profile, req.action):
            raise HTTPException(status_code=403, detail="access_profile_denied")
        try:
            session_id, result = current_remote_todo_write_service().stage(
                action=req.action,
                todo_id=req.todo_id,
                title=req.title,
                description=req.description,
                due_at=req.due_at,
                session_id=x_session_id,
            )
        except RemoteTodoWriteError as error:
            raise remote_todo_error(error) from None
        approvals = _pending_approvals_for_http(result.pending_approvals)
        if len(approvals) != 1:
            raise HTTPException(
                status_code=503,
                detail="Remote Todo preview chưa sẵn sàng.",
            )
        return TodoProposalResponse(
            session_id=session_id,
            pending_approval=approvals[0],
        )

    @app.post(
        "/orchestrator/cloud/handoffs/{execution_id}/mentor-todo-proposals",
        response_model=MentorTodoProposalResponse,
        dependencies=[Depends(verify_cloud_access)],
    )
    async def propose_mentor_todos(
        execution_id: str,
        request: MentorTodoProposalRequest,
        x_session_id: str | None = Header(default=None),
    ) -> MentorTodoProposalResponse:
        if len(execution_id) != 32 or any(
            character not in "0123456789abcdef" for character in execution_id
        ):
            raise HTTPException(status_code=404, detail="Execution không tồn tại.")
        try:
            execution = await current_cloud_bridge().get_execution(execution_id)
        except OrchestratorCloudBridgeError as error:
            raise HTTPException(
                status_code=502,
                detail=f"Không thể đọc execution an toàn ({error.code}).",
            ) from None

        try:
            proposals = build_mentor_todo_proposals(
                execution,
                tuple(
                    MentorTodoSelection(
                        stage_id=selection.stage_id,
                        activity_index=selection.activity_index,
                        due_at=selection.due_at,
                    )
                    for selection in request.selections
                ),
            )
        except MentorTodoProposalError as error:
            raise HTTPException(
                status_code=409,
                detail=f"Kết quả Mentor không đủ điều kiện ({error.code}).",
            ) from None
        except ValueError:
            raise HTTPException(
                status_code=422,
                detail="Thời hạn Todo không đúng định dạng ISO 8601.",
            ) from None

        todo_service = TodoService(current_store())
        if any(todo_service.has_description(item.description) for item in proposals):
            raise HTTPException(
                status_code=409,
                detail="Một Todo từ hoạt động Mentor đã tồn tại.",
            )
        tool_calls = tuple(
            ToolCall(
                id=f"mentor-todo-{item.source_identity.rsplit('.', 1)[-1]}",
                name="add_todo",
                arguments={
                    "title": item.title,
                    "description": item.description,
                    **({"due_at": item.due_at} if item.due_at is not None else {}),
                },
            )
            for item in proposals
        )
        session_id = await get_or_create_session(x_session_id)
        try:
            async with current_sessions().lease(session_id) as lease:
                staged = await lease.agent.stage_mentor_todo_approvals(tool_calls)
        except SessionNotFoundError:
            raise HTTPException(status_code=404, detail="Phiên không tồn tại.") from None
        except ValueError as error:
            safe_code = str(error)
            if safe_code == "pending_approval_exists":
                detail = "Hãy xử lý các hành động đang chờ trước khi tạo đề xuất mới."
            else:
                detail = "Không thể đưa đề xuất Todo qua cổng phê duyệt."
            raise HTTPException(status_code=409, detail=detail) from None

        approvals = _pending_approvals_for_http(staged.pending_approvals)
        public_proposals = []
        for proposal, approval in zip(proposals, approvals, strict=True):
            public_proposals.append(
                {
                    **proposal.to_mapping(),
                    "approval_id": approval["id"],
                }
            )
        return MentorTodoProposalResponse(
            session_id=session_id,
            proposals=public_proposals,
            pending_approvals=approvals,
        )

    @app.get("/memories", dependencies=[Depends(verify_api_key)])
    def list_memories() -> list[dict[str, Any]]:
        return current_store().get_all_memories()

    @app.get("/profile", dependencies=[Depends(verify_api_key)])
    def get_profile() -> dict[str, str]:
        return {"context": current_profile_store().load().to_context()}

    @app.get(
        "/notes",
        dependencies=[Depends(verify_api_key)],
        response_model=list[NoteSummaryResponse],
    )
    def list_notes(
        limit: int = Query(default=25, ge=1, le=MAX_REMOTE_NOTES_PER_PAGE),
        offset: int = Query(default=0, ge=0, le=MAX_REMOTE_NOTES_OFFSET),
    ) -> list[NoteSummaryResponse]:
        return [
            NoteSummaryResponse(
                id=note["id"],
                title=note["title"],
                slug=note["slug"],
                tags=note.get("tags", []),
                created_at=note["created_at"],
                updated_at=note["updated_at"],
            )
            for note in NotesService(current_store(), _settings.notes_dir).list_page(
                limit=limit,
                offset=offset,
            )
        ]

    @app.get("/notes/vault-health", dependencies=[Depends(verify_api_key)])
    def notes_vault_health() -> dict[str, Any]:
        return VaultHealthScanner(current_store(), _settings.notes_dir).scan().to_public_dict()

    @app.post(
        "/notes/actions",
        dependencies=[Depends(verify_approval_access)],
        response_model=KnowledgeProposalResponse,
    )
    def propose_note_metadata_review(
        request: NoteMetadataReviewRequest,
        x_session_id: str | None = Header(default=None),
    ) -> KnowledgeProposalResponse:
        try:
            session_id, result = current_remote_knowledge_storage_service().stage_metadata_review(
                slug=request.slug,
                fingerprint=request.fingerprint,
                session_id=x_session_id,
            )
        except RemoteKnowledgeStorageError as error:
            raise remote_knowledge_error(error) from None
        approvals = _pending_approvals_for_http(result.pending_approvals)
        if len(approvals) != 1:
            raise HTTPException(status_code=503, detail="Preview metadata chưa sẵn sàng.")
        return KnowledgeProposalResponse(session_id=session_id, pending_approval=approvals[0])

    @app.post(
        "/orchestrator/cloud/handoffs/{execution_id}/knowledge-proposal",
        dependencies=[Depends(verify_approval_access)],
        response_model=KnowledgeProposalResponse,
    )
    async def propose_specialist_knowledge(
        execution_id: str,
        x_session_id: str | None = Header(default=None),
    ) -> KnowledgeProposalResponse:
        try:
            session_id, result = await current_remote_knowledge_storage_service().stage_specialist(
                execution_id,
                session_id=x_session_id,
            )
        except (OrchestratorCloudBridgeError, RemoteKnowledgeStorageError) as error:
            if isinstance(error, RemoteKnowledgeStorageError):
                raise remote_knowledge_error(error) from None
            raise HTTPException(
                status_code=502, detail="Không thể đọc kết quả chuyên môn an toàn."
            ) from None
        approvals = _pending_approvals_for_http(result.pending_approvals)
        if len(approvals) != 1:
            raise HTTPException(status_code=503, detail="Preview Kiến thức chưa sẵn sàng.")
        return KnowledgeProposalResponse(session_id=session_id, pending_approval=approvals[0])

    @app.get(
        "/notes/{slug}",
        dependencies=[Depends(verify_api_key)],
        response_model=NoteDetailResponse,
    )
    def get_note(slug: str) -> NoteDetailResponse:
        if not 1 <= len(slug) <= MAX_NOTE_SLUG_CHARS:
            raise HTTPException(status_code=404, detail="Note không tồn tại.")
        note = NotesService(current_store(), _settings.notes_dir).get(slug)
        if note is None:
            raise HTTPException(status_code=404, detail="Note không tồn tại.")
        return NoteDetailResponse(
            id=note["id"],
            title=note["title"],
            slug=note["slug"],
            tags=note.get("tags", []),
            created_at=note["created_at"],
            updated_at=note["updated_at"],
            content=note["content"],
        )

    @app.get(
        "/calendar",
        dependencies=[Depends(verify_api_key)],
        response_model=list[CalendarItemResponse],
    )
    def list_calendar(
        days_ahead: int = Query(default=7, ge=1, le=MAX_CALENDAR_DAYS_AHEAD),
        limit: int = Query(default=50, ge=1, le=MAX_CALENDAR_EVENTS_PER_PAGE),
        offset: int = Query(default=0, ge=0, le=MAX_CALENDAR_OFFSET),
    ) -> list[CalendarItemResponse]:
        events = CalendarService(current_store(), _settings).list_local_page(
            days_ahead=days_ahead,
            limit=limit,
            offset=offset,
        )
        return [
            CalendarItemResponse(
                id=event["id"],
                title=event["title"],
                start_at=event["start_at"],
                source=event.get("source") or "local",
            )
            for event in events
        ]

    @app.post(
        "/calendar/actions",
        dependencies=[Depends(verify_approval_access)],
        response_model=CalendarActionProposalResponse,
    )
    def propose_calendar_action(
        body: CalendarLocalActionRequest,
        x_session_id: str | None = Header(default=None),
    ) -> CalendarActionProposalResponse:
        if not calendar_action_allowed(_settings.access_profile, body.action):
            raise HTTPException(status_code=403, detail="access_profile_denied")
        try:
            session_id, result = current_remote_calendar_write_service().stage(
                action=body.action,
                event_id=body.event_id,
                title=body.title,
                start_at=body.start_at,
                end_at=body.end_at,
                description=body.description,
                location=body.location,
                session_id=x_session_id,
            )
        except RemoteCalendarWriteError as error:
            raise remote_calendar_error(error) from None
        approvals = _pending_approvals_for_http(result.pending_approvals)
        if len(approvals) != 1:
            raise HTTPException(
                status_code=503,
                detail="Remote Calendar preview chưa sẵn sàng.",
            )
        return CalendarActionProposalResponse(
            session_id=session_id,
            pending_approval=approvals[0],
        )

    @app.get("/morning-briefings", dependencies=[Depends(verify_api_key)])
    def list_morning_briefings(
        limit: int = Query(default=30, ge=1, le=90),
    ) -> list[dict[str, Any]]:
        return current_store().list_morning_briefings(limit=limit)

    @app.get(
        "/scheduled",
        dependencies=[Depends(verify_api_key)],
        response_model=list[ScheduledTaskResponse],
    )
    def list_scheduled() -> list[ScheduledTaskResponse]:
        return [
            ScheduledTaskResponse(
                id=item["id"],
                title=item["title"],
                run_at=item.get("run_at"),
                cron=item.get("cron"),
                channel=item["channel"],
                status=item["status"],
                created_at=item["created_at"],
                last_run_at=item.get("last_run_at"),
            )
            for item in current_store().list_scheduled_tasks(status=None)[:100]
        ]

    @app.get("/tools", dependencies=[Depends(verify_api_key)])
    async def list_tools() -> list[dict[str, str]]:
        agent = root_agent()
        return [
            {"name": t.name, "description": t.description}
            for t in agent.tools_registry.list_tools()
        ]

    app.include_router(create_cloud_handoff_router(verify_cloud_access=verify_cloud_access))
    app.include_router(
        create_mentor_project_execution_router(
            get_bridge=current_cloud_bridge,
            get_project_service=current_project_service,
            get_todo_service=current_todo_service,
            stage_project_action=stage_project_action,
            verify_access=verify_cloud_access,
        )
    )
    app.include_router(
        create_research_router(
            get_store=current_store,
            notes_dir=_settings.notes_dir,
            verify_research_access=verify_research_access,
        )
    )
    app.include_router(
        create_knowledge_search_router(
            get_service=current_knowledge_search_service,
            verify_knowledge_access=verify_knowledge_access,
        )
    )
    app.include_router(
        create_ask_my_knowledge_router(
            get_service=current_ask_my_knowledge_service,
            verify_knowledge_access=verify_knowledge_access,
        )
    )
    app.include_router(
        create_projects_router(
            get_service=current_project_service,
            stage_action=stage_project_action,
            verify_projects_access=verify_projects_access,
        )
    )
    app.include_router(
        create_activity_history_router(
            get_service=current_activity_service,
            stage_action=stage_activity_action,
            verify_activity_access=verify_activity_access,
        )
    )
    app.include_router(
        create_inbox_router(
            get_service=current_inbox_service,
            stage_action=stage_inbox_action,
            verify_inbox_access=verify_inbox_access,
            allow_action=lambda action: inbox_action_allowed(_settings.access_profile, action),
        )
    )
    app.include_router(
        create_secretary_router(
            get_service=current_secretary_read_service,
            verify_access=verify_secretary_access,
        )
    )
    app.include_router(
        create_secretary_automation_router(
            get_automation=current_secretary_automation_service,
            get_reads=current_secretary_read_service,
            verify_access=verify_secretary_access,
        )
    )
    app.include_router(
        create_secretary_proposal_router(
            get_service=current_secretary_proposal_service,
            list_pending=list_pending_secretary_proposals,
            verify_access=verify_approval_access,
        )
    )
    if personal_os_service is not None:
        app.include_router(
            create_personal_os_local_router(
                get_exchange=lambda: app.state.personal_os_context_exchange,
                verify_access=verify_approval_access,
            )
        )
        app.include_router(
            create_personal_os_result_router(
                get_writer=current_remote_knowledge_storage_service,
                verify_access=verify_secretary_access,
            )
        )

    app.include_router(
        create_context_exchange_router(
            get_service=current_context_exchange_service,
            verify_access=verify_secretary_access,
        )
    )

    return app


def main() -> None:
    import uvicorn

    settings = get_settings()
    uvicorn.run(
        "src.interfaces.api:create_app",
        host=settings.api_host,
        port=settings.api_port,
        reload=False,
        factory=True,
    )
