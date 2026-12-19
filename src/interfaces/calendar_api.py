"""Local Calendar read and proposal HTTP boundary."""

from __future__ import annotations
from collections.abc import Callable, Iterable
from typing import Any
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from src.config.settings import Settings
from src.memory.store import DataStore
from src.interfaces.api_models import (
    CalendarItemResponse,
    CalendarLocalActionRequest,
    CalendarActionProposalResponse,
)
from src.core.access_profile import AccessProfile, calendar_action_allowed
from src.services.calendar import (
    CalendarService,
    RemoteCalendarWriteService,
    RemoteCalendarWriteError,
    MAX_CALENDAR_DAYS_AHEAD,
    MAX_CALENDAR_EVENTS_PER_PAGE,
    MAX_CALENDAR_OFFSET,
)
from src.services.workspace_vaults import read_workspace_calendar_events


def create_calendar_router(
    *,
    _settings: Settings,
    current_store: Callable[[], DataStore],
    current_remote_calendar_write_service: Callable[[], RemoteCalendarWriteService],
    verify_api_key: Callable[..., None],
    verify_approval_access: Callable[..., None],
    remote_calendar_error: Callable[[RemoteCalendarWriteError], HTTPException],
    _pending_approvals_for_http: Callable[[Iterable[object]], list[dict[str, Any]]],
) -> APIRouter:
    router = APIRouter()

    @router.get(
        "/calendar",
        dependencies=[Depends(verify_api_key)],
        response_model=list[CalendarItemResponse],
        response_model_exclude_defaults=True,
    )
    def list_calendar(
        days_ahead: int = Query(default=7, ge=1, le=MAX_CALENDAR_DAYS_AHEAD),
        limit: int = Query(default=50, ge=1, le=MAX_CALENDAR_EVENTS_PER_PAGE),
        offset: int = Query(default=0, ge=0, le=MAX_CALENDAR_OFFSET),
    ) -> list[CalendarItemResponse]:
        local_workspace = _settings.access_profile is AccessProfile.LOCAL_FULL
        tailnet_workspace = _settings.access_profile is AccessProfile.TAILNET_WORK_WRITE
        workspace_events = (
            read_workspace_calendar_events(
                work_knowledge=(
                    _settings.workspace_work_knowledge_root
                    if local_workspace or _settings.workspace_tailnet_calendar_enabled
                    else None
                ),
                strategist_lab=_settings.workspace_strategist_lab_root,
                timezone_name=_settings.scheduler_timezone,
                days_ahead=days_ahead,
                tailnet=tailnet_workspace,
            )
            if local_workspace or tailnet_workspace
            else []
        )
        events = CalendarService(current_store(), _settings).list_local_page(
            days_ahead=days_ahead,
            limit=limit,
            offset=offset,
            additional_events=workspace_events,
        )
        return [
            CalendarItemResponse(
                id=event["id"],
                title=event["title"],
                start_at=event["start_at"],
                end_at=event.get("end_at"),
                source=event.get("source") or "local",
                all_day=event.get("all_day") is True,
            )
            for event in events
        ]

    @router.post(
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

    return router
