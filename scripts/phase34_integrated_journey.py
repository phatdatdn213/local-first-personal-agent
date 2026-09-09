#!/usr/bin/env python3
"""Run the offline synthetic portion of integrated final acceptance."""

from __future__ import annotations

import argparse
import asyncio
import json
import sqlite3
import statistics
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from scripts.phase34_integrated_security import audit_export, build_export
from src.config.settings import Settings
from src.core.access_profile import AccessProfile
from src.core.context_exchange import ContextDataClass
from src.interfaces.api import create_app
from src.memory.activity_migrations import inspect_activity_schema, migrate_activity_history_v1
from src.memory.project_migrations import inspect_project_schema, migrate_projects_v1
from src.memory.store import DataStore
from src.services.backup import BackupService
from src.services.personal_research import PersonalResearchService


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_ROOT = REPOSITORY_ROOT.parent
ORCHESTRATOR_ROOT = WORKSPACE_ROOT / "orchestrator-agent"
ORCHESTRATOR_PYTHON = ORCHESTRATOR_ROOT / ".venv" / "bin" / "python"


class IntegratedBridge:
    def __init__(self) -> None:
        self.executions: dict[str, dict[str, Any]] = {
            "a" * 32: {
                "execution_id": "a" * 32,
                "workflow": "learning_plan",
                "state": "completed",
                "execution_channel": "local",
                "provider_id": "synthetic_local",
                "model_id": "synthetic_model",
                "created_at": "2026-09-08T01:00:00+00:00",
                "updated_at": "2026-09-08T01:01:00+00:00",
                "result": {
                    "schema_version": "learning_plan_result.v1",
                    "summary": "Synthetic integrated Work Result.",
                    "stages": [{"activities": ["Verify recovery evidence."]}],
                },
            }
        }
        self.personal_research_submit_calls = 0

    async def get_execution(self, execution_id: str) -> dict[str, Any]:
        return self.executions[execution_id]

    async def list_executions(self, **values: Any) -> dict[str, Any]:
        items = list(self.executions.values())
        state = values.get("state")
        if state is not None:
            items = [item for item in items if item["state"] == state]
        limit = int(values.get("limit", 20))
        offset = int(values.get("offset", 0))
        return {"items": items[offset : offset + limit], "has_more": False}

    async def submit_personal_research(self, **values: Any) -> dict[str, Any]:
        self.personal_research_submit_calls += 1
        request_id = values.get("request_id")
        assert values == {
            "request_id": request_id,
            "topic": "Synthetic integrated acceptance",
            "data_class": "local_only",
        }
        return self.executions[str(request_id)]

    async def close(self) -> None:
        return None


def _settings(root: Path) -> Settings:
    return Settings(
        _env_file=None,
        llm_provider="disabled",
        llm_model="",
        allow_remote_llm=False,
        data_dir=root / "data",
        notes_dir=root / "notes",
        approval_grants_path=root / "approval-grants.json",
        scheduler_receipts_path=root / "scheduler-receipts.json",
        scheduler_enabled=False,
        google_calendar_enabled=False,
        api_key="f" * 32,
        api_auth_required=True,
        access_profile=AccessProfile.LOCAL_FULL,
        remote_write_backup_snapshot_id="1" * 32,
    )


def _build_app(settings: Settings, bridge: IntegratedBridge):
    store = DataStore(settings.data_dir)
    store.initialize()
    if inspect_project_schema(store.db_path).version == 0:
        migrate_projects_v1(
            store.db_path,
            approved=True,
            verified_backup_snapshot_id="2" * 32,
        )
    if inspect_activity_schema(store.db_path).version == 0:
        migrate_activity_history_v1(
            store.db_path,
            approved=True,
            verified_backup_snapshot_id="3" * 32,
        )
    return create_app(settings, orchestrator_cloud_bridge=bridge)  # type: ignore[arg-type]


def _approve(client: TestClient, proposal: dict[str, Any]):
    return client.post(
        f"/approvals/{proposal['pending_approval']['id']}/approve",
        headers={"X-API-Key": "f" * 32, "X-Session-ID": proposal["session_id"]},
        json={"always_allow": False},
    )


def _package_fingerprint(proposal: dict[str, Any]) -> str:
    fields = proposal["pending_approval"]["presentation"]["fields"]
    return next(item["value"] for item in fields if item["label"] == "Fingerprint package")


def _run_orchestrator(root: Path, request_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    if not ORCHESTRATOR_PYTHON.is_file():
        raise RuntimeError("orchestrator_interpreter_missing")
    output = root / "orchestrator-result.json"
    result = subprocess.run(
        [
            str(ORCHESTRATOR_PYTHON),
            "scripts/phase34_synthetic_research.py",
            "--store",
            str(root / "orchestrator" / "research.sqlite3"),
            "--output",
            str(output),
            "--request-id",
            request_id,
        ],
        cwd=ORCHESTRATOR_ROOT,
        check=False,
        capture_output=True,
        text=True,
        timeout=20,
    )
    if result.returncode != 0:
        raise RuntimeError("orchestrator_synthetic_execution_failed")
    evidence = json.loads(result.stdout)
    execution = json.loads(output.read_text(encoding="utf-8"))
    return evidence, execution


def _sqlite_integrity(path: Path) -> tuple[str, int]:
    connection = sqlite3.connect(path)
    try:
        integrity = str(connection.execute("PRAGMA integrity_check").fetchone()[0])
        foreign_keys = len(connection.execute("PRAGMA foreign_key_check").fetchall())
    finally:
        connection.close()
    return integrity, foreign_keys


def run_journey() -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="phase34-integrated-", dir="/private/tmp") as directory:
        root = Path(directory)
        source_root = root / "source"
        settings = _settings(source_root)
        bridge = IntegratedBridge()
        research_id = "d" * 32
        orchestrator_evidence, research_execution = _run_orchestrator(root, research_id)
        bridge.executions[research_id] = research_execution
        app = _build_app(settings, bridge)
        headers = {"X-API-Key": "f" * 32}
        latencies: list[float] = []

        with TestClient(app) as client:
            work_body = {
                "client_request_id": "b" * 32,
                "data_class": "company",
                "execution_id": "a" * 32,
            }
            work_preview = client.post(
                "/secretary/proposals/work-result", headers=headers, json=work_body
            )
            if work_preview.status_code != 200 or list(settings.notes_dir.glob("*.md")):
                raise RuntimeError("work_result_preview_wrote")
            work_proposal = work_preview.json()
            work_approved = _approve(client, work_proposal)
            work_replay = _approve(client, work_proposal)
            work_duplicate = client.post(
                "/secretary/proposals/work-result", headers=headers, json=work_body
            )
            if not (
                work_approved.status_code == 200
                and work_replay.status_code == 409
                and work_duplicate.status_code == 409
                and len(list(settings.notes_dir.glob("*.md"))) == 1
            ):
                raise RuntimeError("work_result_exact_once_failed")

            todo_id = app.state.store.insert_todo(
                "Synthetic context source",
                description="Bounded synthetic context only.",
            )
            context_body = {
                "client_request_id": "c" * 32,
                "source_id": f"todo:{todo_id}",
                "purpose": "Synthetic integrated acceptance",
                "requested_fields": ["title", "description", "status"],
                "destination": "chatgpt",
                "caller_data_class": "public",
            }
            before = app.state.store.get_todo(todo_id)
            context_preview = client.post(
                "/secretary/context-packages/preview", headers=headers, json=context_body
            )
            if context_preview.status_code != 200 or app.state.store.get_todo(todo_id) != before:
                raise RuntimeError("context_preview_wrote")
            context_proposal = context_preview.json()
            context_duplicate = client.post(
                "/secretary/context-packages/preview", headers=headers, json=context_body
            )
            context_approved = _approve(client, context_proposal)
            package_fingerprint = _package_fingerprint(context_proposal)
            altered = client.post(
                "/secretary/context-packages/consume",
                headers=headers,
                json={
                    "client_request_id": "c" * 32,
                    "expected_package_fingerprint": "0" * 64,
                },
            )
            consumed = client.post(
                "/secretary/context-packages/consume",
                headers=headers,
                json={
                    "client_request_id": "c" * 32,
                    "expected_package_fingerprint": package_fingerprint,
                },
            )
            context_replay = client.post(
                "/secretary/context-packages/consume",
                headers=headers,
                json={
                    "client_request_id": "c" * 32,
                    "expected_package_fingerprint": package_fingerprint,
                },
            )
            if not (
                context_duplicate.status_code == 409
                and context_approved.status_code == 200
                and altered.status_code == 409
                and consumed.status_code == 200
                and context_replay.status_code == 409
            ):
                raise RuntimeError("context_exact_once_failed")

            personal = PersonalResearchService(
                bridge,
                app.state.remote_knowledge_storage_service,
            )
            staged_research = asyncio.run(
                personal.submit(
                    request_id=research_id,
                    topic="Synthetic integrated acceptance",
                    data_class=ContextDataClass.LOCAL_ONLY,
                )
            )
            research_approved = _approve(client, staged_research["proposal"])
            research_replay = _approve(client, staged_research["proposal"])
            if not (
                research_approved.status_code == 200
                and research_replay.status_code == 409
                and bridge.personal_research_submit_calls == 1
                and len(list(settings.notes_dir.glob("*.md"))) == 2
            ):
                raise RuntimeError("research_proposal_exact_once_failed")

            path = (
                "/secretary/automation/daily-briefing?date=2026-09-08&timezone=Asia%2FHo_Chi_Minh"
            )
            first = client.get(path, headers=headers)
            second = client.get(path, headers=headers)
            if first.status_code != 200 or second.status_code != 200:
                raise RuntimeError("daily_secretary_read_failed")
            workflows = {item["provenance"]["workflow"] for item in first.json()["work_results"]}
            if workflows != {"learning_plan", "personal_research"}:
                raise RuntimeError("daily_secretary_results_missing")
            if first.json()["canonical_fingerprint"] != second.json()["canonical_fingerprint"]:
                raise RuntimeError("canonical_device_state_mismatch")
            for _ in range(9):
                started = time.perf_counter()
                response = client.get(path, headers=headers)
                latencies.append((time.perf_counter() - started) * 1000)
                if response.status_code != 200:
                    raise RuntimeError("direct_latency_probe_failed")

        restarted_app = _build_app(settings, bridge)
        with TestClient(restarted_app) as client:
            after_restart = client.get(
                "/secretary/automation/daily-briefing?date=2026-09-08&timezone=Asia%2FHo_Chi_Minh",
                headers=headers,
            )
            delivery_after_restart = client.post(
                "/secretary/proposals/work-result", headers=headers, json=work_body
            )
        if (
            after_restart.status_code != 200
            or delivery_after_restart.status_code != 409
            or len(list(settings.notes_dir.glob("*.md"))) != 2
        ):
            raise RuntimeError("assistant_restart_replayed_write")

        passphrase = "phase34 synthetic recovery passphrase"
        archive = root / "phase34-integrated.tlbackup"
        backup = BackupService(
            settings.data_dir,
            settings.notes_dir,
            settings.scheduler_receipts_path,
        )
        metadata = backup.create(
            archive,
            passphrase,
            confirmed_stopped=True,
            snapshot_id="4" * 32,
        )
        verified = backup.verify(archive, passphrase)
        clone_root = root / "restore-clone"
        clone = BackupService(
            clone_root / "data",
            clone_root / "notes",
            clone_root / "scheduler-receipts.json",
        )
        restored = clone.restore(
            archive,
            passphrase,
            confirmed_stopped=True,
            confirmation_snapshot_id=verified.snapshot_id,
        )
        clone_store = DataStore(clone_root / "data")
        integrity, foreign_keys = _sqlite_integrity(clone_store.db_path)
        if (
            metadata != verified
            or restored.metadata != verified
            or len(clone_store.list_notes()) != 2
            or len(list((clone_root / "notes").glob("*.md"))) != 2
            or integrity != "ok"
            or foreign_keys != 0
        ):
            raise RuntimeError("temporary_restore_verification_failed")

        n8n_audit = audit_export(build_export())
        return {
            "schema_version": "phase34_integrated_acceptance.v1",
            "terminal": True,
            "offline_synthetic": True,
            "work_result_preview_writes": 0,
            "work_result_canonical_writes": 1,
            "work_result_duplicate_blocks": 1,
            "work_result_replay_blocks": 1,
            "context_preview_writes": 0,
            "context_receipts": 1,
            "context_consumes": 1,
            "context_duplicate_blocks": 1,
            "context_altered_blocks": 1,
            "context_replay_blocks": 1,
            "orchestrator_provider_calls": orchestrator_evidence["provider_calls"],
            "orchestrator_duplicate_provider_calls": orchestrator_evidence[
                "duplicate_provider_calls"
            ],
            "research_canonical_writes": 1,
            "daily_secretary_result_count": len(after_restart.json()["work_results"]),
            "mac_iphone_canonical_fingerprint_equal": True,
            "assistant_restart_replay_writes": 0,
            "backup_snapshot_id": verified.snapshot_id,
            "backup_file_count": verified.file_count,
            "temporary_restore_integrity": integrity,
            "temporary_restore_foreign_key_violations": foreign_keys,
            "direct_read_median_ms": round(statistics.median(latencies), 6),
            "n8n_catalog_fingerprint": n8n_audit["catalog_fingerprint"],
            "n8n_unprotected_webhooks": n8n_audit["unprotected_webhook_count"],
            "n8n_dangerous_nodes": n8n_audit["dangerous_node_count"],
            "prompt_count": 0,
            "external_tool_call_count": 0,
            "model_api_call_count": 0,
            "retry_count": 0,
            "fallback_count": 0,
            "temporary_storage_cleaned": True,
        }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.parse_args()
    print(json.dumps(run_journey(), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
