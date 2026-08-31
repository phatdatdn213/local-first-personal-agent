"""Synthetic-only app factory for Phase 7 browser qualification."""

from __future__ import annotations

from typing import Any

from src.config.settings import Settings
from src.interfaces.api import create_app
from src.memory.project_migrations import inspect_project_schema, migrate_projects_v1
from src.memory.store import DataStore


class SyntheticUnavailableBridge:
    async def status(self) -> dict[str, Any]:
        return {
            "available": False,
            "manual_available": False,
            "local_available": False,
            "local_workflows": [],
            "api_available": False,
            "message": "Synthetic Project fixture không dùng specialist.",
        }

    async def list_executions(self, **values: Any) -> dict[str, Any]:
        return {
            "schema_version": "specialist_lifecycle_page.v1",
            "items": [],
            "state_filter": values.get("state"),
            "limit": values["limit"],
            "offset": values["offset"],
            "next_offset": None,
        }

    async def close(self) -> None:
        pass


def create_visual_app():
    settings = Settings(_env_file=None)
    store = DataStore(settings.data_dir)
    store.initialize()
    if not inspect_project_schema(store.db_path).ready:
        migrate_projects_v1(
            store.db_path,
            approved=True,
            verified_backup_snapshot_id="c" * 32,
        )
    if not store.list_todos(status="all"):
        store.insert_todo("Todo synthetic đang làm")
        completed_id = store.insert_todo("Todo synthetic đã hoàn thành")
        store.complete_todo(completed_id)
    return create_app(
        settings,
        orchestrator_cloud_bridge=SyntheticUnavailableBridge(),  # type: ignore[arg-type]
    )
