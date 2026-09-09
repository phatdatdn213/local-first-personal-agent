#!/usr/bin/env python3
"""Temporary Assistant runtime used only by the Phase 34 qualification harness."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, Request

from src.config.settings import Settings
from src.core.access_profile import AccessProfile
from src.interfaces.api import create_app
from src.memory.activity_migrations import migrate_activity_history_v1
from src.memory.project_migrations import migrate_projects_v1
from src.memory.store import DataStore


class SyntheticBridge:
    def __init__(self, calls_path: Path | None = None) -> None:
        self._calls_path = calls_path

    async def status(self) -> dict[str, Any]:
        return {
            "available": True,
            "manual_available": True,
            "local_available": True,
            "local_workflows": ["language_practice", "email_draft", "learning_plan"],
            "api_available": False,
            "message": "Synthetic Phase 34 boundary; external API disabled.",
        }

    async def list_executions(self, **values: Any) -> dict[str, Any]:
        items = [
            {
                "execution_id": "3" * 32,
                "state": "completed",
                "workflow": "learning_plan",
                "execution_channel": "local",
                "provider_id": "synthetic_local",
                "model_id": "synthetic_model",
                "created_at": "2026-09-08T01:00:00+00:00",
                "updated_at": "2026-09-08T01:01:00+00:00",
            },
            {
                "execution_id": "4" * 32,
                "state": "needs_review",
                "workflow": "public_research",
                "execution_channel": "cloud",
                "provider_id": "synthetic_public",
                "model_id": "synthetic_model",
                "created_at": "2026-09-08T01:02:00+00:00",
                "updated_at": "2026-09-08T01:03:00+00:00",
                "error_code": "synthetic_review",
            },
        ]
        state = values.get("state")
        return {
            "items": [item for item in items if state is None or item["state"] == state],
            "has_more": False,
        }

    async def get_execution(self, execution_id: str) -> dict[str, Any]:
        if self._calls_path is not None:
            calls = []
            if self._calls_path.exists():
                value = json.loads(self._calls_path.read_text(encoding="utf-8"))
                if isinstance(value, list):
                    calls = value
            calls.append(execution_id)
            self._calls_path.write_text(json.dumps(calls), encoding="utf-8")
            os.chmod(self._calls_path, 0o600)
        if execution_id == "f" * 32:
            await asyncio.sleep(30)
        return {
            "execution_id": execution_id,
            "state": "completed",
            "workflow": "learning_plan",
            "execution_channel": "local",
            "provider_id": "synthetic_local",
            "model_id": "synthetic_model",
            "result": {
                "schema_version": "learning_plan_result.v1",
                "summary": "Synthetic Phase 34 result.",
                "stages": [{"activities": ["Synthetic next action."]}],
            },
        }

    async def close(self) -> None:
        return None


class SyntheticNotificationSink:
    def __init__(self, path: Path) -> None:
        self._path = path

    async def __call__(self, summary: dict[str, int]) -> None:
        existing: list[dict[str, int]] = []
        if self._path.exists():
            value = json.loads(self._path.read_text(encoding="utf-8"))
            if isinstance(value, list):
                existing = value
        existing.append(dict(summary))
        self._path.write_text(json.dumps(existing, sort_keys=True), encoding="utf-8")
        os.chmod(self._path, 0o600)


def build_synthetic_app(root: Path, *, port: int, key: str) -> FastAPI:
    root = root.resolve()
    if not str(root).startswith("/private/tmp/") or not 1 <= port <= 65_535:
        raise SystemExit("phase34_synthetic_runtime_scope_invalid")
    if len(key) != 32 or any(character not in "0123456789abcdef" for character in key):
        raise SystemExit("phase34_synthetic_key_invalid")
    root.mkdir(parents=True, exist_ok=True)
    settings = Settings(
        _env_file=None,
        llm_provider="disabled",
        llm_model="",
        allow_remote_llm=False,
        data_dir=root / "data",
        notes_dir=root / "notes",
        approval_grants_path=root / "approvals.json",
        scheduler_receipts_path=root / "scheduler.json",
        scheduler_enabled=False,
        google_calendar_enabled=False,
        api_host="127.0.0.1",
        api_port=port,
        api_key=key,
        api_auth_required=True,
        access_profile=AccessProfile.LOCAL_FULL,
        remote_write_backup_snapshot_id="a" * 32,
    )
    store = DataStore(settings.data_dir)
    store.initialize()
    migrate_projects_v1(
        store.db_path,
        approved=True,
        verified_backup_snapshot_id="b" * 32,
    )
    migrate_activity_history_v1(
        store.db_path,
        approved=True,
        verified_backup_snapshot_id="c" * 32,
    )
    app = create_app(
        settings,
        orchestrator_cloud_bridge=SyntheticBridge(root / "bridge-calls.json"),  # type: ignore[arg-type]
        secretary_notification_sink=SyntheticNotificationSink(root / "notifications.json"),
    )
    trigger_count = 0
    trigger_lock = asyncio.Lock()

    @app.middleware("http")
    async def count_synthetic_triggers(request: Request, call_next: Any) -> Any:
        nonlocal trigger_count
        if request.url.path == "/secretary/automation/triggers":
            async with trigger_lock:
                trigger_count += 1
                path = root / "trigger-count.txt"
                path.write_text(str(trigger_count), encoding="utf-8")
                os.chmod(path, 0o600)
        return await call_next(request)

    return app


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--port", required=True, type=int)
    args = parser.parse_args()
    root = args.root.resolve()
    key = os.environ.get("PHASE34_SYNTHETIC_API_KEY", "")
    app = build_synthetic_app(root, port=args.port, key=key)
    uvicorn.run(
        app,
        host="127.0.0.1",
        port=args.port,
        log_level="warning",
        access_log=False,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
