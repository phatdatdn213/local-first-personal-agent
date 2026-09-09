"""Authenticated API projection for Phase 33 automation and direct reads."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from src.core.daily_secretary_automation import SecretaryAutomationError
from src.services.daily_secretary_automation import DailySecretaryAutomationService
from src.services.secretary_automation_receipts import AutomationReceiptError
from src.services.secretary_read import SecretaryReadError, SecretaryReadService


class SecretaryAutomationTriggerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["secretary_automation_trigger.v1"]
    workflow: Literal[
        "morning_briefing",
        "daily_review",
        "weekly_review",
        "work_result_capture",
        "notification",
    ]
    trigger_kind: Literal["schedule", "event"]
    occurred_at: str = Field(min_length=1, max_length=64)
    timezone: str = Field(min_length=1, max_length=64)
    data_class: Literal["local_only", "personal", "company", "public"]
    event_id: str | None = Field(default=None, min_length=32, max_length=32)
    execution_id: str | None = Field(default=None, min_length=32, max_length=32)


def _safe_error(error: Exception, *, status_code: int) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail={
            "message": "Daily Secretary automation không thể xử lý yêu cầu.",
            "error_code": str(error),
        },
    )


def create_secretary_automation_router(
    *,
    get_automation: Callable[[], DailySecretaryAutomationService],
    get_reads: Callable[[], SecretaryReadService],
    verify_access: Callable[..., None],
) -> APIRouter:
    router = APIRouter(
        prefix="/secretary/automation",
        tags=["secretary-automation"],
        dependencies=[Depends(verify_access)],
    )

    @router.post("/triggers")
    async def trigger(body: SecretaryAutomationTriggerRequest) -> dict[str, Any]:
        try:
            return await get_automation().run(body.model_dump(exclude_none=True))
        except SecretaryAutomationError as error:
            raise _safe_error(error, status_code=422) from None
        except AutomationReceiptError as error:
            raise _safe_error(error, status_code=409) from None

    @router.get("/status")
    def status(limit: int = Query(default=50, ge=1, le=100)) -> dict[str, Any]:
        try:
            return get_automation().status(limit=limit)
        except AutomationReceiptError as error:
            raise _safe_error(error, status_code=503) from None

    @router.get("/daily-briefing")
    async def daily_briefing(
        date_value: date | None = Query(default=None, alias="date"),
        timezone: str = Query(default="Asia/Ho_Chi_Minh", min_length=1, max_length=64),
    ) -> dict[str, Any]:
        try:
            current = datetime.now(ZoneInfo(timezone))
            return await get_reads().get_daily_briefing(
                local_date=date_value or current.date(),
                timezone_name=timezone,
                generated_at=current,
            )
        except (SecretaryReadError, ZoneInfoNotFoundError) as error:
            safe = (
                error
                if isinstance(error, SecretaryReadError)
                else SecretaryReadError("secretary_timezone_invalid")
            )
            raise _safe_error(safe, status_code=422) from None

    return router


__all__ = ["SecretaryAutomationTriggerRequest", "create_secretary_automation_router"]
