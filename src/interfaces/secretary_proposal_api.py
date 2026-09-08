"""Proposal-only HTTP surface for secretary automation clients."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from src.core.secretary_contract import SecretaryDataClass
from src.services.secretary_proposals import (
    SecretaryProposalError,
    SecretaryProposalService,
)


class _ProposalBase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_request_id: str = Field(min_length=32, max_length=32, pattern=r"^[0-9a-f]{32}$")
    data_class: SecretaryDataClass


class CaptureProposalRequest(_ProposalBase):
    content: str = Field(min_length=1, max_length=1_200)
    input_type: Literal["text"] = "text"


class TodoProposalRequest(_ProposalBase):
    title: str = Field(min_length=1, max_length=256)
    description: str = Field(default="", max_length=4_000)
    due_at: str | None = Field(default=None, max_length=64)


class ProjectProposalRequest(_ProposalBase):
    title: str = Field(min_length=1, max_length=256)
    goal: str = Field(min_length=1, max_length=1_200)
    description: str = Field(default="", max_length=4_000)
    due_at: str | None = Field(default=None, max_length=64)


class NoteProposalRequest(_ProposalBase):
    title: str = Field(min_length=1, max_length=256)
    content: str = Field(min_length=1, max_length=128_000)
    tags: list[str] = Field(default_factory=list, max_length=20)


class WorkResultProposalRequest(_ProposalBase):
    execution_id: str = Field(min_length=32, max_length=32, pattern=r"^[0-9a-f]{32}$")


class SecretaryProposalResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str
    pending_approval: dict[str, Any]


def create_secretary_proposal_router(
    *,
    get_service: Callable[[], SecretaryProposalService],
    list_pending: Callable[[], tuple[Any, ...]],
    verify_access: Callable[..., None],
) -> APIRouter:
    router = APIRouter(
        prefix="/secretary/proposals",
        tags=["secretary-proposals"],
        dependencies=[Depends(verify_access)],
    )

    @router.get("", response_model=list[SecretaryProposalResponse])
    async def list_pending_proposals() -> list[SecretaryProposalResponse]:
        return [
            SecretaryProposalResponse(
                session_id=proposal.session_id,
                pending_approval=proposal.pending_approval,
            )
            for proposal in list_pending()
        ]

    async def stage(tool_name: str, body: _ProposalBase) -> SecretaryProposalResponse:
        values = body.model_dump(exclude={"data_class"}, exclude_none=True)
        try:
            proposal = await get_service().stage(
                tool_name,
                values,
                data_class=body.data_class,
            )
        except SecretaryProposalError as error:
            raise HTTPException(
                status_code=error.status_code,
                detail={
                    "message": "Không thể tạo Secretary preview.",
                    "error_code": error.code,
                },
            ) from None
        return SecretaryProposalResponse(
            session_id=proposal.session_id,
            pending_approval=proposal.pending_approval,
        )

    @router.post("/capture", response_model=SecretaryProposalResponse)
    async def stage_capture(body: CaptureProposalRequest) -> SecretaryProposalResponse:
        return await stage("secretary_stage_capture", body)

    @router.post("/todo", response_model=SecretaryProposalResponse)
    async def stage_todo(body: TodoProposalRequest) -> SecretaryProposalResponse:
        return await stage("secretary_stage_todo", body)

    @router.post("/project", response_model=SecretaryProposalResponse)
    async def stage_project(body: ProjectProposalRequest) -> SecretaryProposalResponse:
        return await stage("secretary_stage_project", body)

    @router.post("/note", response_model=SecretaryProposalResponse)
    async def stage_note(body: NoteProposalRequest) -> SecretaryProposalResponse:
        return await stage("secretary_stage_note", body)

    @router.post("/work-result", response_model=SecretaryProposalResponse)
    async def stage_work_result(body: WorkResultProposalRequest) -> SecretaryProposalResponse:
        return await stage("secretary_stage_work_result", body)

    return router


__all__ = ["SecretaryProposalResponse", "create_secretary_proposal_router"]
