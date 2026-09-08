"""HTTP projection for governed Context Package preview and one-shot egress."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from src.core.context_exchange import ContextDataClass, ContextDestination
from src.services.context_exchange import ContextExchangeError, ContextExchangeService


class ContextPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_request_id: str = Field(min_length=32, max_length=32, pattern=r"^[0-9a-f]{32}$")
    source_id: str = Field(min_length=3, max_length=130)
    purpose: str = Field(min_length=1, max_length=500)
    requested_fields: list[str] = Field(min_length=1, max_length=8)
    destination: ContextDestination
    caller_data_class: ContextDataClass | None = None


class ContextConsumeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_request_id: str = Field(min_length=32, max_length=32, pattern=r"^[0-9a-f]{32}$")
    expected_package_fingerprint: str = Field(
        min_length=64,
        max_length=64,
        pattern=r"^[0-9a-f]{64}$",
    )


class ContextPreviewResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str
    pending_approval: dict[str, Any]


def _safe_error(error: ContextExchangeError) -> HTTPException:
    return HTTPException(
        status_code=error.status_code,
        detail={
            "message": "Không thể xử lý Context Package.",
            "error_code": error.code,
        },
    )


def create_context_exchange_router(
    *,
    get_service: Callable[[], ContextExchangeService],
    verify_access: Callable[..., None],
) -> APIRouter:
    router = APIRouter(
        prefix="/secretary/context-packages",
        tags=["secretary-context-packages"],
        dependencies=[Depends(verify_access)],
    )

    @router.post("/preview", response_model=ContextPreviewResponse)
    def preview(body: ContextPreviewRequest) -> ContextPreviewResponse:
        try:
            proposal = get_service().stage(**body.model_dump())
        except ContextExchangeError as error:
            raise _safe_error(error) from None
        return ContextPreviewResponse(
            session_id=proposal.session_id,
            pending_approval=proposal.pending_approval,
        )

    @router.post("/consume")
    def consume(body: ContextConsumeRequest) -> dict[str, Any]:
        try:
            return get_service().consume(**body.model_dump())
        except ContextExchangeError as error:
            raise _safe_error(error) from None

    return router


__all__ = [
    "ContextConsumeRequest",
    "ContextPreviewRequest",
    "ContextPreviewResponse",
    "create_context_exchange_router",
]
