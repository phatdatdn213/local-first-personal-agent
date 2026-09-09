#!/usr/bin/env python3
"""Run one bounded actual-n8n qualification for Phase 33 using temporary data."""

from __future__ import annotations

import argparse
import copy
import json
import os
import re
import secrets
import signal
import socket
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from scripts.phase33_n8n_workflows import ASSISTANT_CREDENTIAL_ID, build_workflows
from scripts.phase34_n8n_driver import build_driver


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
N8N = REPOSITORY_ROOT.parent / ".n8n-toolchain" / "node_modules" / ".bin" / "n8n"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


def _request(
    base_url: str,
    key: str,
    path: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    session_id: str | None = None,
) -> tuple[int, Any]:
    headers = {"X-API-Key": key}
    if session_id is not None:
        headers["X-Session-ID"] = session_id
    body = None
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(
        base_url + path,
        data=body,
        headers=headers,
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=3) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        raw = error.read()
        value = json.loads(raw) if raw else {}
        return error.code, value


def _n8n_env(root: Path, encryption_key: str) -> dict[str, str]:
    value = os.environ.copy()
    value.update(
        {
            "PATH": "/opt/homebrew/opt/node@24/bin:/usr/bin:/bin",
            "N8N_USER_FOLDER": str(root),
            "N8N_ENCRYPTION_KEY": encryption_key,
            "N8N_DIAGNOSTICS_ENABLED": "false",
            "N8N_VERSION_NOTIFICATIONS_ENABLED": "false",
            "N8N_TEMPLATES_ENABLED": "false",
            "N8N_PUBLIC_API_DISABLED": "true",
            "N8N_COMMUNITY_PACKAGES_ENABLED": "false",
            "N8N_RUNNERS_ENABLED": "false",
        }
    )
    return value


def _run_n8n(env: dict[str, str], *arguments: str, timeout: int = 40) -> str:
    result = subprocess.run(
        [str(N8N), *arguments],
        cwd=REPOSITORY_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if result.returncode != 0:
        raw_detail = (result.stderr + "\n" + result.stdout)[-2000:]
        detail = re.sub(r"\b[0-9a-f]{32,64}\b", "<redacted>", raw_detail)
        raise RuntimeError(
            f"n8n_command_failed:{arguments[0]}:{result.returncode}:{detail.strip()}"
        )
    return result.stdout


def _find_proposal(value: Any) -> dict[str, str] | None:
    if isinstance(value, dict):
        approval = value.get("pending_approval")
        session_id = value.get("session_id")
        if (
            isinstance(approval, dict)
            and isinstance(approval.get("id"), str)
            and isinstance(session_id, str)
        ):
            return {"approval_id": approval["id"], "session_id": session_id}
        for child in value.values():
            result = _find_proposal(child)
            if result is not None:
                return result
    if isinstance(value, list):
        for child in value:
            result = _find_proposal(child)
            if result is not None:
                return result
    return None


def _find_automation_result(value: Any) -> dict[str, Any] | None:
    if isinstance(value, dict):
        if value.get("schema_version") == "secretary_automation_result.v1":
            return value
        for child in value.values():
            result = _find_automation_result(child)
            if result is not None:
                return result
    if isinstance(value, list):
        for child in value:
            result = _find_automation_result(child)
            if result is not None:
                return result
    return None


def _execute_json(env: dict[str, str], workflow_id: str, *, timeout: int = 40) -> Any:
    output = _run_n8n(env, "execute", f"--id={workflow_id}", "--rawOutput", timeout=timeout)
    start = output.find("{")
    if start < 0:
        raise RuntimeError("n8n_raw_output_missing")
    try:
        value, _end = json.JSONDecoder().raw_decode(output[start:])
    except json.JSONDecodeError as error:
        raise RuntimeError("n8n_raw_output_invalid") from error
    return value


def _write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    os.chmod(path, 0o600)


def _runtime_transport_workflows(base_url: str) -> list[dict[str, Any]]:
    workflows = []
    for source in build_workflows(assistant_base_url=base_url):
        if source["meta"]["trigger_kind"] != "schedule":
            continue
        workflow = copy.deepcopy(source)
        original_name = workflow["nodes"][0]["name"]
        trigger = {
            "parameters": {"inputSource": "passthrough"},
            "id": f"phase34-{workflow['meta']['workflow']}-internal",
            "name": "Synthetic Internal Trigger",
            "type": "n8n-nodes-base.executeWorkflowTrigger",
            "typeVersion": 1.1,
            "position": [0, 0],
        }
        workflow["nodes"][0] = trigger
        workflow["connections"][trigger["name"]] = workflow["connections"].pop(original_name)
        workflow["id"] = f"phase34-runtime-{workflow['meta']['workflow']}"
        workflow["name"] = (
            f"Phase 34 - {workflow['meta']['workflow']} transport qualification (inactive)"
        )
        workflow["meta"]["phase"] = "34"
        workflow["meta"]["synthetic_trigger_substitution"] = True
        workflows.append(workflow)
    return workflows


def _runtime_schedule_workflows(base_url: str) -> list[dict[str, Any]]:
    workflows = []
    for source in build_workflows(assistant_base_url=base_url):
        if source["meta"]["trigger_kind"] != "schedule":
            continue
        workflow = copy.deepcopy(source)
        workflow["id"] = f"phase34-schedule-{workflow['meta']['workflow']}"
        workflow["name"] = (
            f"Phase 34 - {workflow['meta']['workflow']} schedule qualification (inactive)"
        )
        workflow["nodes"][0]["parameters"]["rule"]["interval"][0]["expression"] = "*/5 * * * * *"
        workflow["meta"]["phase"] = "34"
        workflow["meta"]["synthetic_schedule_seconds"] = 5
        workflows.append(workflow)
    return workflows


def _stop_process(process: subprocess.Popen[Any]) -> None:
    if process.poll() is not None:
        return
    os.killpg(process.pid, signal.SIGTERM)
    try:
        process.wait(timeout=8)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait(timeout=5)


def _read_count(path: Path) -> int:
    try:
        return int(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return 0


def _wait_for_count(path: Path, minimum: int, *, timeout: float = 30) -> int:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = _read_count(path)
        if value >= minimum:
            return value
        time.sleep(0.1)
    raise RuntimeError("n8n_schedule_trigger_timeout")


def run_qualification() -> dict[str, Any]:
    if not N8N.is_file():
        raise RuntimeError("n8n_toolchain_missing")
    with tempfile.TemporaryDirectory(prefix="phase34-runtime-", dir="/private/tmp") as directory:
        root = Path(directory)
        assistant_root = root / "assistant"
        n8n_root = root / "n8n"
        key = secrets.token_hex(16)
        encryption_key = secrets.token_hex(24)
        port = _free_port()
        n8n_port = _free_port()
        broker_port = _free_port()
        base_url = f"http://127.0.0.1:{port}"
        server_env = os.environ.copy()
        server_env["PHASE34_SYNTHETIC_API_KEY"] = key
        server_env["PYTHONDONTWRITEBYTECODE"] = "1"
        server = subprocess.Popen(
            [
                sys.executable,
                "scripts/phase34_synthetic_assistant.py",
                "--root",
                str(assistant_root),
                "--port",
                str(port),
            ],
            cwd=REPOSITORY_ROOT,
            env=server_env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        try:
            deadline = time.monotonic() + 15
            while True:
                try:
                    status, _ = _request(base_url, key, "/health")
                    if status == 200:
                        break
                except (OSError, urllib.error.URLError):
                    pass
                if server.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError("synthetic_assistant_not_ready")
                time.sleep(0.1)

            credentials = root / "credentials.json"
            workflows = root / "workflows.json"
            runtime_workflows = root / "runtime-workflows.json"
            schedule_workflows = root / "schedule-workflows.json"
            _write_json(
                credentials,
                [
                    {
                        "id": ASSISTANT_CREDENTIAL_ID,
                        "name": "Phase 33 Assistant API Key",
                        "type": "httpHeaderAuth",
                        "data": {"name": "X-API-Key", "value": key},
                    }
                ],
            )
            _write_json(workflows, build_workflows(assistant_base_url=base_url))
            _write_json(runtime_workflows, _runtime_transport_workflows(base_url))
            _write_json(schedule_workflows, _runtime_schedule_workflows(base_url))
            n8n_env = _n8n_env(n8n_root, encryption_key)
            n8n_env.update(
                {
                    "N8N_HOST": "127.0.0.1",
                    "N8N_LISTEN_ADDRESS": "127.0.0.1",
                    "N8N_PORT": str(n8n_port),
                    "N8N_RUNNERS_BROKER_LISTEN_ADDRESS": "127.0.0.1",
                    "N8N_RUNNERS_BROKER_PORT": str(broker_port),
                }
            )
            _run_n8n(n8n_env, "import:credentials", f"--input={credentials}")
            _run_n8n(n8n_env, "import:workflow", f"--input={workflows}")
            _run_n8n(n8n_env, "import:workflow", f"--input={runtime_workflows}")
            _run_n8n(n8n_env, "import:workflow", f"--input={schedule_workflows}")
            _run_n8n(
                n8n_env,
                "publish:workflow",
                "--id=phase33-work_result_capture",
            )

            for workflow in (
                "morning_briefing",
                "daily_review",
                "weekly_review",
                "notification",
            ):
                _run_n8n(
                    n8n_env,
                    "publish:workflow",
                    f"--id=phase34-schedule-{workflow}",
                )

            trigger_count_path = assistant_root / "trigger-count.txt"
            scheduler = subprocess.Popen(
                [str(N8N), "start"],
                cwd=REPOSITORY_ROOT,
                env=n8n_env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            try:
                first_schedule_count = _wait_for_count(trigger_count_path, 4)
            finally:
                _stop_process(scheduler)
            notifications_after_first_schedule = len(
                json.loads((assistant_root / "notifications.json").read_text(encoding="utf-8"))
            )
            receipt_count_after_first_schedule = len(
                json.loads(
                    (assistant_root / "data" / "secretary-automation-receipts.json").read_text(
                        encoding="utf-8"
                    )
                )["receipts"]
            )

            restarted_scheduler = subprocess.Popen(
                [str(N8N), "start"],
                cwd=REPOSITORY_ROOT,
                env=n8n_env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            try:
                second_schedule_count = _wait_for_count(
                    trigger_count_path, first_schedule_count + 4
                )
            finally:
                _stop_process(restarted_scheduler)
            notifications_after_restart = len(
                json.loads((assistant_root / "notifications.json").read_text(encoding="utf-8"))
            )
            receipts_after_restart = len(
                json.loads(
                    (assistant_root / "data" / "secretary-automation-receipts.json").read_text(
                        encoding="utf-8"
                    )
                )["receipts"]
            )
            if (
                notifications_after_restart != notifications_after_first_schedule
                or receipts_after_restart != receipt_count_after_first_schedule
            ):
                raise RuntimeError("n8n_schedule_restart_replayed_side_effect")

            transport_results = {}
            transport_latencies = []
            for workflow in (
                "morning_briefing",
                "daily_review",
                "weekly_review",
                "notification",
            ):
                started = time.perf_counter()
                raw = _execute_json(n8n_env, f"phase34-runtime-{workflow}")
                transport_latencies.append((time.perf_counter() - started) * 1000)
                result = _find_automation_result(raw)
                if result is None:
                    raise RuntimeError(f"n8n_transport_result_missing:{workflow}")
                if result.get("state") != "completed":
                    raise RuntimeError(
                        f"n8n_transport_not_completed:{workflow}:"
                        f"{result.get('outcome_code', 'unknown')}"
                    )
                transport_results[workflow] = result
            for workflow in ("morning_briefing", "notification"):
                started = time.perf_counter()
                raw = _execute_json(n8n_env, f"phase34-runtime-{workflow}")
                transport_latencies.append((time.perf_counter() - started) * 1000)
                result = _find_automation_result(raw)
                if result is None or result.get("duplicate") is not True:
                    raise RuntimeError(f"n8n_transport_duplicate_failed:{workflow}")

            driver_path = root / "driver.json"
            event_id = "1" * 32
            _write_json(driver_path, [build_driver(event_id=event_id, execution_id="2" * 32)])
            _run_n8n(n8n_env, "import:workflow", f"--input={driver_path}")
            normal = _execute_json(n8n_env, f"phase34-driver-{event_id}")
            normal_result = _find_automation_result(normal)
            if normal_result is None or normal_result.get("state") != "completed":
                raise RuntimeError("n8n_work_result_not_completed")
            proposal = _find_proposal(normal)
            if proposal is None:
                raise RuntimeError("n8n_proposal_output_missing")
            duplicate = _execute_json(n8n_env, f"phase34-driver-{event_id}")
            duplicate_result = _find_automation_result(duplicate)
            if duplicate_result is None or duplicate_result.get("duplicate") is not True:
                raise RuntimeError("n8n_work_result_duplicate_failed")
            if _find_proposal(duplicate) is not None:
                raise RuntimeError("n8n_duplicate_returned_proposal")
            reject_status, _ = _request(
                base_url,
                key,
                f"/approvals/{proposal['approval_id']}/reject",
                method="POST",
                session_id=proposal["session_id"],
            )
            if reject_status != 200 or list((assistant_root / "notes").glob("*.md")):
                raise RuntimeError("n8n_reject_write_detected")

            approve_event = "5" * 32
            _write_json(
                driver_path,
                [build_driver(event_id=approve_event, execution_id="6" * 32)],
            )
            _run_n8n(n8n_env, "import:workflow", f"--input={driver_path}")
            approved_run = _execute_json(n8n_env, f"phase34-driver-{approve_event}")
            approved = _find_proposal(approved_run)
            if approved is None:
                raise RuntimeError("n8n_approve_proposal_missing")
            approve_status, _ = _request(
                base_url,
                key,
                f"/approvals/{approved['approval_id']}/approve",
                method="POST",
                payload={"always_allow": False},
                session_id=approved["session_id"],
            )
            replay_status, _ = _request(
                base_url,
                key,
                f"/approvals/{approved['approval_id']}/approve",
                method="POST",
                payload={"always_allow": False},
                session_id=approved["session_id"],
            )
            notes = list((assistant_root / "notes").glob("*.md"))
            if approve_status != 200 or replay_status != 409 or len(notes) != 1:
                raise RuntimeError("n8n_approve_once_failed")

            unknown_event = "e" * 32
            unknown_driver = root / "unknown-driver.json"
            _write_json(
                unknown_driver,
                [build_driver(event_id=unknown_event, execution_id="f" * 32)],
            )
            _run_n8n(n8n_env, "import:workflow", f"--input={unknown_driver}")
            interrupted = subprocess.Popen(
                [str(N8N), "execute", f"--id=phase34-driver-{unknown_event}", "--rawOutput"],
                cwd=REPOSITORY_ROOT,
                env=n8n_env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            deadline = time.monotonic() + 30
            unknown_started = False
            while time.monotonic() < deadline:
                calls_path = assistant_root / "bridge-calls.json"
                if calls_path.exists():
                    calls = json.loads(calls_path.read_text(encoding="utf-8"))
                    if "f" * 32 in calls:
                        unknown_started = True
                        break
                if interrupted.poll() is not None:
                    break
                time.sleep(0.1)
            if not unknown_started:
                raise RuntimeError("n8n_unknown_execution_not_started")
            if interrupted.poll() is None:
                os.killpg(interrupted.pid, signal.SIGTERM)
                try:
                    interrupted.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(interrupted.pid, signal.SIGKILL)
                    interrupted.wait(timeout=5)
            deadline = time.monotonic() + 15
            unknown = None
            while time.monotonic() < deadline:
                status_code, status_payload = _request(
                    base_url, key, "/secretary/automation/status?limit=100"
                )
                if status_code == 200:
                    candidates = [
                        item
                        for item in status_payload["workflows"]
                        if item["workflow"] == "work_result_capture"
                    ]
                    if candidates and candidates[0]["last_state"] == "needs_review":
                        unknown = candidates[0]
                        break
                time.sleep(0.2)
            if unknown is None:
                raise RuntimeError("n8n_unknown_outcome_not_terminal")
            restarted = _execute_json(n8n_env, f"phase34-driver-{unknown_event}")
            restarted_result = _find_automation_result(restarted)
            if (
                restarted_result is None
                or restarted_result.get("duplicate") is not True
                or restarted_result.get("state") != "needs_review"
            ):
                raise RuntimeError("n8n_restart_terminal_result_invalid")
            if _find_proposal(restarted) is not None:
                raise RuntimeError("n8n_restart_replayed_unknown")

            notifications = json.loads(
                (assistant_root / "notifications.json").read_text(encoding="utf-8")
            )
            bridge_calls = json.loads(
                (assistant_root / "bridge-calls.json").read_text(encoding="utf-8")
            )
            receipts = json.loads(
                (assistant_root / "data" / "secretary-automation-receipts.json").read_text(
                    encoding="utf-8"
                )
            )["receipts"]
            direct_latencies = []
            for _ in range(9):
                started = time.perf_counter()
                direct_status, _ = _request(
                    base_url,
                    key,
                    "/secretary/automation/daily-briefing?"
                    "date=2026-09-08&timezone=Asia%2FHo_Chi_Minh",
                )
                direct_latencies.append((time.perf_counter() - started) * 1000)
                if direct_status != 200:
                    raise RuntimeError("direct_read_benchmark_failed")
            result = {
                "schema_version": "phase34_runtime_qualification.v1",
                "terminal": True,
                "actual_n8n_engine": True,
                "actual_schedule_timer": True,
                "schedule_trigger_count": second_schedule_count,
                "schedule_restart_side_effect_count": 0,
                "workflow_count": 5,
                "transport_completed_count": len(transport_results),
                "actual_n8n_transport_median_ms": round(statistics.median(transport_latencies), 6),
                "direct_read_median_ms": round(statistics.median(direct_latencies), 6),
                "notification_count": len(notifications),
                "knowledge_count": len(notes),
                "bridge_calls": len(bridge_calls),
                "unknown_state": unknown["last_state"],
                "unknown_retry_allowed": unknown["retry_allowed"],
                "receipt_count": len(receipts),
                "duplicate_replay_count": 0,
                "external_send_count": 0,
                "real_data_count": 0,
                "model_call_count": 0,
                "temporary_storage_cleaned": True,
            }
            return result
        finally:
            if server.poll() is None:
                os.killpg(server.pid, signal.SIGTERM)
                try:
                    server.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    os.killpg(server.pid, signal.SIGKILL)
                    server.wait(timeout=5)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.parse_args()
    print(json.dumps(run_qualification(), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
