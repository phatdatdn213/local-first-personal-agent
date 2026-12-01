"""Authenticated preview and read projections for scoped dashboard deletion."""

from collections.abc import Callable
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from src.memory.repositories.data_deletion import DeletionGroup
from src.services.data_deletion import DataDeletionError, DataDeletionService


class DataDeletionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    group: DeletionGroup
    item_id: Annotated[int, Field(strict=True, ge=1, le=2**53 - 1)] | None = None
    confirmation: Annotated[str, Field(max_length=24)] | None = None


def data_deletion_error(error: DataDeletionError) -> HTTPException:
    return HTTPException(status_code=error.status_code, detail=str(error))


def create_data_deletion_router(
    service: Callable[[], DataDeletionService], verify_access: Callable[..., None]
) -> APIRouter:
    router = APIRouter(dependencies=[Depends(verify_access)])

    @router.get("/data-deletion/history")
    def history() -> dict[str, Any]:
        try:
            return service().recent_receipts()
        except DataDeletionError as error:
            raise data_deletion_error(error) from None

    @router.get("/data-deletion")
    def page(
        group: DeletionGroup, offset: int = Query(default=0, ge=0, le=100_000)
    ) -> dict[str, Any]:
        try:
            return service().page(group, offset)
        except DataDeletionError as error:
            raise data_deletion_error(error) from None

    @router.post("/data-deletion")
    def stage(body: DataDeletionRequest) -> dict[str, Any]:
        try:
            return service().stage(body.group, body.item_id, body.confirmation)
        except DataDeletionError as error:
            raise data_deletion_error(error) from None

    return router
