"""FastAPI REST interface."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from contextlib import asynccontextmanager
from pathlib import Path
from secrets import compare_digest
from typing import Any, cast

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.config.settings import Settings, get_settings
from src.core.agent import Agent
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
from src.memory.profile import ProfileStore
from src.memory.store import DataStore
from src.services.scheduler import SchedulerService
from src.services.todos import TodoService, TodoStatus
from src.services.workspace_vaults import (
    read_linked_workspace_note,
    read_workspace_note,
    read_workspace_vaults,
)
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

    fields: list[dict[str, str]] = []
    raw_fields = value.get("fields")
    if isinstance(raw_fields, list):
        for raw_field in raw_fields[:12]:
            if not isinstance(raw_field, Mapping):
                continue
            label = _approval_text(raw_field.get("label"), limit=80)
            field_value = _approval_text(raw_field.get("value"), limit=1_200)
            if label and field_value:
                fields.append({"label": label, "value": field_value})

    return {
        "title": title,
        "description": description,
        "impact": impact,
        "fields": fields,
        "can_approve": value.get("can_approve") is True,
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


def create_app(
    settings: Settings | None = None,
    *,
    connector_registry: AgentConnectorRegistry | None = None,
) -> FastAPI:
    _settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.agent = None
        app.state.sessions = None
        app.state.scheduler = None
        store, profile_store = create_store(_settings)
        app.state.store = store
        app.state.profile_store = profile_store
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
        if active_scheduler:
            await active_scheduler.stop()
            app.state.scheduler = None
        if active_sessions:
            await active_sessions.close()
            app.state.sessions = None
            app.state.agent = None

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

    @app.middleware("http")
    async def trace_http_request(request: Request, call_next):
        timer = EventTimer()
        with operation_context() as trace:
            try:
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
            if request.url.path == "/dashboard":
                response.headers["Cache-Control"] = "no-store"
            elif request.url.path.startswith("/static/"):
                response.headers["Cache-Control"] = "no-cache, must-revalidate"
            return response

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

    @app.get("/workspace-vaults", dependencies=[Depends(verify_approval_access)])
    def workspace_vaults(
        request: Request, source: str | None = None, note_id: str | None = None
    ) -> JSONResponse:
        headers = {"Cache-Control": "no-store"}
        if (
            request.url.hostname not in {"127.0.0.1", "localhost", "::1"}
            or request.client is None
            or request.client.host not in {"127.0.0.1", "::1"}
            or any(
                name in request.headers
                for name in (
                    "forwarded",
                    "x-forwarded-for",
                    "x-forwarded-host",
                    "x-forwarded-proto",
                )
            )
        ):
            return JSONResponse({"detail": "Nguồn vault chỉ mở trên máy."}, 403, headers)
        roots = {
            "personal_os": _settings.workspace_personal_os_root,
            "work_knowledge": _settings.workspace_work_knowledge_root,
            "strategist_lab": _settings.workspace_strategist_lab_root,
            "rd_lab": _settings.workspace_rd_lab_root,
        }
        if source is None and note_id is None:
            return JSONResponse(read_workspace_vaults(**roots), headers=headers)
        if source is None or note_id is None:
            return JSONResponse({"detail": "Thiếu thông tin ghi chú."}, 422, headers)
        body = read_workspace_note(roots.get(source), source, note_id)
        if body is None:
            body = read_linked_workspace_note(
                roots["personal_os"], roots["rd_lab"], source, note_id
            )
        if body is None:
            return JSONResponse({"detail": "Ghi chú không còn khả dụng."}, 404, headers)
        return JSONResponse({"body": body}, headers=headers)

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

    def current_profile_store() -> ProfileStore:
        profile_store = cast(
            ProfileStore | None,
            getattr(app.state, "profile_store", None),
        )
        if profile_store is None:
            raise HTTPException(status_code=503, detail="Profile store chưa sẵn sàng")
        return profile_store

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

    @app.get("/memories", dependencies=[Depends(verify_api_key)])
    def list_memories() -> list[dict[str, Any]]:
        return current_store().get_all_memories()

    @app.get("/profile", dependencies=[Depends(verify_api_key)])
    def get_profile() -> dict[str, str]:
        return {"context": current_profile_store().load().to_context()}

    @app.get("/notes", dependencies=[Depends(verify_api_key)])
    def list_notes() -> list[dict[str, Any]]:
        from src.services.notes import NotesService

        return NotesService(current_store(), _settings.notes_dir).list_all()

    @app.get("/calendar", dependencies=[Depends(verify_api_key)])
    def list_calendar(days_ahead: int = 7) -> list[dict[str, Any]]:
        from src.services.calendar import CalendarService

        return CalendarService(current_store(), _settings).list_events(
            days_ahead=days_ahead,
            include_google=False,
        )

    @app.get("/morning-briefings", dependencies=[Depends(verify_api_key)])
    def list_morning_briefings(
        limit: int = Query(default=30, ge=1, le=90),
    ) -> list[dict[str, Any]]:
        return current_store().list_morning_briefings(limit=limit)

    @app.get("/scheduled", dependencies=[Depends(verify_api_key)])
    def list_scheduled() -> list[dict[str, Any]]:
        return current_store().list_scheduled_tasks(status=None)

    @app.get("/tools", dependencies=[Depends(verify_api_key)])
    async def list_tools() -> list[dict[str, str]]:
        agent = root_agent()
        return [
            {"name": t.name, "description": t.description}
            for t in agent.tools_registry.list_tools()
        ]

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
