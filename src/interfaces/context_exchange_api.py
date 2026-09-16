"""HTTP projection for governed Context Package preview and one-shot egress."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from src.core.context_exchange import ContextDataClass, ContextDestination
from src.services.context_exchange import (
    ContextExchangeError,
    ContextExchangeService,
    PersonalOSContextExchange,
)
from src.services.remote_knowledge_storage import RemoteKnowledgeStorageService
from src.services.personal_os import personal_os_error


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


def create_personal_os_result_router(
    *,
    get_writer: Callable[[], "RemoteKnowledgeStorageService"],
    verify_access: Callable[..., None],
) -> APIRouter:
    """Opt-in inbound-only router; deliberately not mounted in production.

    Reuse the existing local /approvals UI for the exact diff. The transport
    response contains no note, result, diff, title, filesystem path or evidence.
    """
    from src.services.personal_os import PersonalOSError
    from src.services.remote_knowledge_storage import RemoteKnowledgeStorageError

    router = APIRouter(prefix="/secretary/personal-os", dependencies=[Depends(verify_access)])

    @router.post("/work-results")
    def stage(body: dict[str, Any]) -> dict[str, str]:
        from pydantic import ValidationError

        try:
            session, result = get_writer().stage_work_result(body)
        except (ValidationError, PersonalOSError, RemoteKnowledgeStorageError) as error:
            view = personal_os_error(error)
            raise HTTPException(
                view.status_code, detail={"error_code": view.error_code, "message": view.message}
            ) from None
        return {
            "state": "PREPARED",
            "session_id": session,
            "action_id": str(result.pending_approvals[0]["id"]),
        }

    return router


class PersonalOSBeginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    target_note: str = Field(min_length=1, max_length=240)
    fields: dict[str, Any]
    destination: str = "local_human"


class PersonalOSFinishRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    advisory: dict[str, Any]


def create_personal_os_local_router(
    *, get_exchange: Callable[[], PersonalOSContextExchange], verify_access: Callable[..., None]
) -> APIRouter:
    """Local full-profile only. Never part of Secretary/MCP/tunnel catalog."""
    from src.services.personal_os import PersonalOSError
    from src.services.remote_knowledge_storage import RemoteKnowledgeStorageError
    from pydantic import ValidationError

    def local_connection(request: Request) -> None:
        from urllib.parse import urlsplit

        origin = request.headers.get("origin")
        if (
            request.client is None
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
            or (
                origin is not None
                and (
                    urlsplit(origin).scheme != "http"
                    or urlsplit(origin).hostname != "127.0.0.1"
                    or urlsplit(origin).netloc != request.headers.get("host")
                )
            )
        ):
            raise HTTPException(403, detail={"error_code": "personal_os_local_connection_required"})

    router = APIRouter(
        prefix="/personal-os/local",
        dependencies=[Depends(verify_access), Depends(local_connection)],
    )

    @router.get("/sources")
    def sources() -> list[dict[str, str]]:
        return get_exchange().sources()

    @router.post("/work")
    def begin(body: PersonalOSBeginRequest) -> dict[str, Any]:
        try:
            return get_exchange().begin(body.target_note, body.fields, destination=body.destination)
        except ContextExchangeError as error:
            view = personal_os_error(error)
            raise HTTPException(
                error.status_code if error.status_code == 403 else view.status_code,
                detail={"error_code": view.error_code, "message": view.message},
            ) from None
        except (ValidationError, PersonalOSError) as error:
            view = personal_os_error(error)
            raise HTTPException(
                view.status_code, detail={"error_code": view.error_code, "message": view.message}
            ) from None

    @router.get("/work/{work_id}")
    def status(work_id: str) -> dict[str, str]:
        try:
            return get_exchange().status(work_id)
        except (ContextExchangeError, ValueError, OSError):
            raise HTTPException(
                409,
                detail={
                    "error_code": "needs_review",
                    "message": "Không đọc được trạng thái. Không gửi lại yêu cầu.",
                },
            ) from None

    @router.post("/work/{work_id}/result")
    def finish(work_id: str, body: PersonalOSFinishRequest) -> dict[str, str]:
        try:
            session, result = get_exchange().finish(work_id, body.advisory)
        except ContextExchangeError as error:
            view = personal_os_error(error)
            raise HTTPException(
                error.status_code if error.status_code == 403 else view.status_code,
                detail={"error_code": view.error_code, "message": view.message},
            ) from None
        except (ValidationError, PersonalOSError, RemoteKnowledgeStorageError) as error:
            view = personal_os_error(error)
            raise HTTPException(
                view.status_code, detail={"error_code": view.error_code, "message": view.message}
            ) from None
        return {
            "state": "PREPARED",
            "session_id": session,
            "action_id": str(result.pending_approvals[0]["id"]),
        }

    return router
