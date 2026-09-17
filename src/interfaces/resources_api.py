"""Read-only resource HTTP projections; application owns lifecycle."""

from __future__ import annotations
from collections.abc import Callable
from typing import Any
from fastapi import APIRouter, Depends, Query
from src.memory.store import DataStore
from src.interfaces.api_models import ScheduledTaskResponse
from src.memory.profile import ProfileStore
from src.core.agent import Agent


def create_resources_router(
    *,
    current_store: Callable[[], DataStore],
    current_profile_store: Callable[[], ProfileStore],
    root_agent: Callable[[], Agent],
    verify_api_key: Callable[..., None],
) -> APIRouter:
    router = APIRouter()

    @router.get("/memories", dependencies=[Depends(verify_api_key)])
    def list_memories() -> list[dict[str, Any]]:
        return current_store().get_all_memories()

    @router.get("/profile", dependencies=[Depends(verify_api_key)])
    def get_profile() -> dict[str, str]:
        return {"context": current_profile_store().load().to_context()}

    @router.get("/morning-briefings", dependencies=[Depends(verify_api_key)])
    def list_morning_briefings(
        limit: int = Query(default=30, ge=1, le=90),
    ) -> list[dict[str, Any]]:
        return current_store().list_morning_briefings(limit=limit)

    @router.get(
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

    @router.get("/tools", dependencies=[Depends(verify_api_key)])
    async def list_tools() -> list[dict[str, str]]:
        agent = root_agent()
        return [
            {"name": t.name, "description": t.description}
            for t in agent.tools_registry.list_tools()
        ]

    return router
