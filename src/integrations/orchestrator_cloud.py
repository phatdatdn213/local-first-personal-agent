"""Local subprocess connector for the sibling Orchestrator specialist handoff.

The Personal Assistant never imports Orchestrator internals and never talks to
an AI provider directly. It exchanges one bounded, versioned JSON object over
stdio with a fixed module in the sibling project.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import stat
import sys
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

_REQUEST_VERSION = "cloud_handoff_bridge_request.v3"
_RESPONSE_VERSION = "cloud_handoff_bridge_response.v3"
_MAX_REQUEST_BYTES = 160 * 1024
_MAX_RESPONSE_BYTES = 512 * 1024
_ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")
_ERROR_CODE_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,99}$")
_ALLOWED_STATES = frozenset(
    {"prepared", "submitting", "completed", "failed", "needs_review", "cancelled"}
)
_LIFECYCLE_STATES = frozenset(
    {
        "staged",
        "claimed",
        "waiting_for_user",
        "api_ready",
        "submitting",
        "completed",
        "failed",
        "needs_review",
    }
)
_TERMINAL_LIFECYCLE_STATES = frozenset({"completed", "failed", "needs_review"})
_REVIEW_PAGE_VERSION = "specialist_lifecycle_page.v1"
_REVIEW_DETAIL_VERSION = "specialist_lifecycle_detail.v1"
_ALLOWED_WORKFLOWS = frozenset(
    {
        "public_research",
        "email_draft",
        "learning_plan",
        "language_practice",
        "knowledge_answer",
    }
)
_LOCAL_WORKFLOWS = frozenset(
    {"email_draft", "language_practice", "learning_plan", "knowledge_answer"}
)
_ALLOWED_BINDINGS = frozenset(
    {
        ("public_research", "read"),
        ("email_draft", "draft"),
        ("learning_plan", "draft"),
        ("language_practice", "draft"),
        ("knowledge_answer", "draft"),
    }
)
_ALLOWED_FAILURE_REASONS = frozenset({"web_research_unavailable", "cloud_advisory_failed"})
_KNOWLEDGE_CONTEXT_PREFIX = "LOCAL_CONTEXT_SOURCE_JSON:"
_MAX_KNOWLEDGE_CONTEXT_SOURCES = 6
_MAX_KNOWLEDGE_CONTEXT_BYTES = 8 * 1024


class OrchestratorCloudBridgeError(RuntimeError):
    """Stable connector failure that contains no task, prompt, or result text."""

    def __init__(self, code: str) -> None:
        if not isinstance(code, str) or not _ERROR_CODE_PATTERN.fullmatch(code):
            code = "orchestrator_bridge_invalid_response"
        super().__init__(code)
        self.code = code


class OrchestratorCloudBridge(Protocol):
    async def status(self) -> dict[str, Any]: ...

    async def start(
        self,
        *,
        client_request_id: str,
        objective: str,
        constraints: Sequence[str],
        workflow: str,
        recipient: str | None = None,
    ) -> dict[str, Any]: ...

    async def execute_local(
        self,
        *,
        client_request_id: str,
        objective: str,
        constraints: Sequence[str],
        workflow: str,
        recipient: str | None = None,
    ) -> dict[str, Any]: ...

    async def execute_knowledge_answer(
        self,
        *,
        client_request_id: str,
        question: str,
        context_sources: Sequence[Mapping[str, str]],
    ) -> dict[str, Any]: ...

    async def get_execution(self, execution_id: str) -> dict[str, Any]: ...

    async def list_executions(
        self,
        *,
        state: str | None,
        limit: int,
        offset: int,
    ) -> dict[str, Any]: ...

    async def get_execution_review(self, execution_id: str) -> dict[str, Any]: ...

    async def import_manual_result(
        self,
        execution_id: str,
        result_json: str,
    ) -> dict[str, Any]: ...

    async def close(self) -> None: ...


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _reject_constant(_: str) -> None:
    raise ValueError("non-finite JSON number")


def _knowledge_context_constraints(
    sources: Sequence[Mapping[str, str]],
) -> list[str]:
    if (
        isinstance(sources, (str, bytes))
        or not isinstance(sources, Sequence)
        or not 1 <= len(sources) <= _MAX_KNOWLEDGE_CONTEXT_SOURCES
    ):
        raise ValueError("context_sources không hợp lệ.")
    constraints: list[str] = []
    for index, source in enumerate(sources, start=1):
        if not isinstance(source, Mapping) or set(source) != {"source_id", "content"}:
            raise ValueError("context_sources không hợp lệ.")
        source_id = source["source_id"]
        content = source["content"]
        if (
            source_id != f"k{index}"
            or not isinstance(content, str)
            or not content.strip()
            or content != content.strip()
            or len(content) > 360
            or any(ord(character) < 32 for character in content)
        ):
            raise ValueError("context_sources không hợp lệ.")
        encoded = json.dumps(
            {"source_id": source_id, "content": content},
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        constraint = _KNOWLEDGE_CONTEXT_PREFIX + encoded
        if len(constraint) > 500:
            raise ValueError("context_sources không hợp lệ.")
        constraints.append(constraint)
    if sum(len(item.encode("utf-8")) for item in constraints) > _MAX_KNOWLEDGE_CONTEXT_BYTES:
        raise ValueError("context_sources quá lớn.")
    return constraints


def _validate_project_root(project_root: Path) -> tuple[Path, Path]:
    try:
        root_metadata = project_root.lstat()
        module_path = project_root / "src" / "orchestrator_agent" / "cloud_handoff_cli.py"
        module_metadata = module_path.lstat()
    except OSError as exc:
        raise OrchestratorCloudBridgeError("orchestrator_bridge_unavailable") from exc
    if (
        stat.S_ISLNK(root_metadata.st_mode)
        or not stat.S_ISDIR(root_metadata.st_mode)
        or root_metadata.st_uid != os.getuid()
        or root_metadata.st_mode & 0o022
        or stat.S_ISLNK(module_metadata.st_mode)
        or not stat.S_ISREG(module_metadata.st_mode)
        or module_metadata.st_uid != os.getuid()
        or module_metadata.st_mode & 0o022
    ):
        raise OrchestratorCloudBridgeError("orchestrator_bridge_unavailable")
    return project_root, project_root / "src"


def _validate_status_data(value: Mapping[str, Any]) -> dict[str, Any]:
    expected = {
        "available",
        "manual_available",
        "local_available",
        "local_workflows",
        "api_available",
        "message",
    }
    local_workflows = value.get("local_workflows")
    if (
        set(value) != expected
        or any(
            not isinstance(value[name], bool)
            for name in {
                "available",
                "manual_available",
                "local_available",
                "api_available",
            }
        )
        or not isinstance(local_workflows, list)
        or any(
            not isinstance(workflow, str) or workflow not in _LOCAL_WORKFLOWS
            for workflow in local_workflows
        )
        or len(local_workflows) != len(set(local_workflows))
        or value["local_available"] != bool(local_workflows)
        or value["available"]
        != (value["manual_available"] or value["local_available"] or value["api_available"])
        or not isinstance(value["message"], str)
        or not value["message"].strip()
        or len(value["message"]) > 500
    ):
        raise OrchestratorCloudBridgeError("orchestrator_bridge_invalid_response")
    return dict(value)


def _validate_handoff_data(value: Mapping[str, Any]) -> dict[str, Any]:
    expected = {
        "execution_id",
        "execution_mode",
        "execution_channel",
        "state",
        "workflow",
        "requested_action",
        "step_id",
        "completed_steps",
        "total_steps",
        "prompt",
        "result",
        "failure_reason",
    }
    prompt = value.get("prompt")
    result = value.get("result")
    failure_reason = value.get("failure_reason")
    binding = (value.get("workflow"), value.get("requested_action"))
    completed_steps = value.get("completed_steps")
    total_steps = value.get("total_steps")
    execution_binding = (
        value.get("execution_mode"),
        value.get("execution_channel"),
    )
    if (
        set(value) != expected
        or not isinstance(value["execution_id"], str)
        or not _ID_PATTERN.fullmatch(value["execution_id"])
        or not isinstance(value["execution_mode"], str)
        or not isinstance(value["execution_channel"], str)
        or execution_binding
        not in (
            ("manual", "manual"),
            ("api", "local"),
            ("api", "cloud"),
        )
        or not isinstance(value["state"], str)
        or value["state"] not in _ALLOWED_STATES
        or not isinstance(value["workflow"], str)
        or not isinstance(value["requested_action"], str)
        or binding not in _ALLOWED_BINDINGS
        or (value["execution_channel"] == "local" and value["workflow"] not in _LOCAL_WORKFLOWS)
        or not isinstance(value["step_id"], str)
        or value["step_id"] != "s1"
        or isinstance(completed_steps, bool)
        or not isinstance(completed_steps, int)
        or isinstance(total_steps, bool)
        or not isinstance(total_steps, int)
        or total_steps != 1
        or not 0 <= completed_steps <= total_steps
        or (
            failure_reason is not None
            and (
                not isinstance(failure_reason, str)
                or failure_reason not in _ALLOWED_FAILURE_REASONS
            )
        )
        or (prompt is not None and (not isinstance(prompt, str) or len(prompt) > 80_000))
        or (result is not None and not isinstance(result, Mapping))
    ):
        raise OrchestratorCloudBridgeError("orchestrator_bridge_invalid_response")
    expected_step_id = f"s{min(completed_steps + 1, total_steps)}"
    if value["step_id"] != expected_step_id:
        raise OrchestratorCloudBridgeError("orchestrator_bridge_invalid_response")
    if (
        value["execution_mode"] == "manual"
        and value["state"] == "prepared"
        and (not prompt or result is not None or completed_steps >= total_steps)
    ):
        raise OrchestratorCloudBridgeError("orchestrator_bridge_invalid_response")
    if value["execution_mode"] == "api" and prompt is not None:
        raise OrchestratorCloudBridgeError("orchestrator_bridge_invalid_response")
    if value["state"] == "completed" and (
        prompt is not None or result is None or completed_steps != total_steps
    ):
        raise OrchestratorCloudBridgeError("orchestrator_bridge_invalid_response")
    if (value["state"] == "failed") != (failure_reason is not None):
        raise OrchestratorCloudBridgeError("orchestrator_bridge_invalid_response")
    if value["state"] not in {"prepared", "completed"} and (
        prompt is not None or result is not None
    ):
        raise OrchestratorCloudBridgeError("orchestrator_bridge_invalid_response")
    return dict(value)


def _valid_timestamp(value: object) -> bool:
    if not isinstance(value, str) or not 1 <= len(value) <= 64:
        return False
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return False
    return parsed.tzinfo is not None


def _validate_review_item(
    value: Mapping[str, Any],
    *,
    detail: bool,
) -> dict[str, Any]:
    expected = {
        "execution_id",
        "state",
        "workflow",
        "execution_mode",
        "execution_channel",
        "created_at",
        "updated_at",
        "failure_code",
    }
    if detail:
        expected.update(
            {
                "schema_version",
                "requested_action",
                "step_id",
                "attempt_count",
                "completed_steps",
                "total_steps",
                "is_terminal",
            }
        )
    state = value.get("state")
    failure_code = value.get("failure_code")
    binding = (value.get("execution_mode"), value.get("execution_channel"))
    if (
        set(value) != expected
        or not isinstance(value.get("execution_id"), str)
        or _ID_PATTERN.fullmatch(value["execution_id"]) is None
        or state not in _LIFECYCLE_STATES
        or value.get("workflow") not in _ALLOWED_WORKFLOWS
        or binding
        not in {
            ("manual", "manual"),
            ("api", "local"),
            ("api", "cloud"),
        }
        or (
            value.get("execution_channel") == "local"
            and value.get("workflow") not in _LOCAL_WORKFLOWS
        )
        or not _valid_timestamp(value.get("created_at"))
        or not _valid_timestamp(value.get("updated_at"))
        or (
            failure_code is not None
            and (
                not isinstance(failure_code, str)
                or _ERROR_CODE_PATTERN.fullmatch(failure_code) is None
            )
        )
        or ((state in {"failed", "needs_review"}) != (failure_code is not None))
    ):
        raise OrchestratorCloudBridgeError("orchestrator_bridge_invalid_response")
    if not detail:
        return dict(value)
    completed_steps = value.get("completed_steps")
    attempt_count = value.get("attempt_count")
    if (
        value.get("schema_version") != _REVIEW_DETAIL_VERSION
        or (value.get("workflow"), value.get("requested_action")) not in _ALLOWED_BINDINGS
        or value.get("step_id") != "s1"
        or type(attempt_count) is not int
        or not 0 <= attempt_count <= 1
        or type(completed_steps) is not int
        or not 0 <= completed_steps <= 1
        or value.get("total_steps") != 1
        or type(value.get("is_terminal")) is not bool
        or value["is_terminal"] != (state in _TERMINAL_LIFECYCLE_STATES)
        or completed_steps != (1 if state == "completed" else 0)
    ):
        raise OrchestratorCloudBridgeError("orchestrator_bridge_invalid_response")
    return dict(value)


def _validate_review_page(value: Mapping[str, Any]) -> dict[str, Any]:
    expected = {
        "schema_version",
        "items",
        "state_filter",
        "limit",
        "offset",
        "next_offset",
    }
    items = value.get("items")
    state_filter = value.get("state_filter")
    limit = value.get("limit")
    offset = value.get("offset")
    next_offset = value.get("next_offset")
    if (
        set(value) != expected
        or value.get("schema_version") != _REVIEW_PAGE_VERSION
        or not isinstance(items, list)
        or type(limit) is not int
        or not 1 <= limit <= 50
        or len(items) > limit
        or type(offset) is not int
        or not 0 <= offset <= 10_000
        or (state_filter is not None and state_filter not in _LIFECYCLE_STATES)
        or (
            next_offset is not None
            and (
                type(next_offset) is not int
                or next_offset != offset + limit
                or not 0 <= next_offset <= 10_000
                or len(items) != limit
            )
        )
    ):
        raise OrchestratorCloudBridgeError("orchestrator_bridge_invalid_response")
    validated_items: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, Mapping):
            raise OrchestratorCloudBridgeError("orchestrator_bridge_invalid_response")
        validated = _validate_review_item(item, detail=False)
        if state_filter is not None and validated["state"] != state_filter:
            raise OrchestratorCloudBridgeError("orchestrator_bridge_invalid_response")
        validated_items.append(validated)
    return {
        "schema_version": _REVIEW_PAGE_VERSION,
        "items": validated_items,
        "state_filter": state_filter,
        "limit": limit,
        "offset": offset,
        "next_offset": next_offset,
    }


class SubprocessOrchestratorCloudBridge:
    """Serialize calls through one fixed, no-shell local subprocess boundary."""

    def __init__(
        self,
        project_root: Path,
        *,
        timeout_seconds: float = 15.0,
        local_timeout_seconds: float = 180.0,
    ) -> None:
        if (
            isinstance(timeout_seconds, bool)
            or not isinstance(timeout_seconds, (int, float))
            or not 1 <= float(timeout_seconds) <= 60
        ):
            raise ValueError("timeout_seconds không hợp lệ.")
        if (
            isinstance(local_timeout_seconds, bool)
            or not isinstance(local_timeout_seconds, (int, float))
            or not 1 <= float(local_timeout_seconds) <= 600
        ):
            raise ValueError("local_timeout_seconds không hợp lệ.")
        self._project_root, self._source_root = _validate_project_root(project_root)
        self._timeout_seconds = float(timeout_seconds)
        self._local_timeout_seconds = float(local_timeout_seconds)
        self._lock = asyncio.Lock()
        self._closed = False

    async def _invoke(
        self,
        payload: Mapping[str, Any],
        *,
        timeout_seconds: float | None = None,
    ) -> dict[str, Any]:
        if self._closed:
            raise OrchestratorCloudBridgeError("orchestrator_bridge_closed")
        effective_timeout = (
            self._timeout_seconds if timeout_seconds is None else float(timeout_seconds)
        )
        raw_request = json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        if not raw_request or len(raw_request) > _MAX_REQUEST_BYTES:
            raise OrchestratorCloudBridgeError("orchestrator_bridge_request_too_large")
        environment = {
            "PYTHONPATH": str(self._source_root),
            "PYTHONNOUSERSITE": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        async with self._lock:
            if self._closed:
                raise OrchestratorCloudBridgeError("orchestrator_bridge_closed")
            try:
                process = await asyncio.create_subprocess_exec(
                    sys.executable,
                    "-I",
                    "-c",
                    (
                        "import sys; "
                        f"sys.path.insert(0, {str(self._source_root)!r}); "
                        "from orchestrator_agent.cloud_handoff_cli import main; main()"
                    ),
                    cwd=self._project_root,
                    env=environment,
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    limit=_MAX_RESPONSE_BYTES + 1,
                )
                stdout, _stderr = await asyncio.wait_for(
                    process.communicate(raw_request),
                    timeout=effective_timeout,
                )
            except TimeoutError:
                if "process" in locals() and process.returncode is None:
                    process.kill()
                    await process.communicate()
                raise OrchestratorCloudBridgeError("orchestrator_bridge_timeout") from None
            except OSError:
                raise OrchestratorCloudBridgeError("orchestrator_bridge_unavailable") from None
        if process.returncode != 0 or not stdout or len(stdout) > _MAX_RESPONSE_BYTES:
            raise OrchestratorCloudBridgeError("orchestrator_bridge_invalid_response")
        try:
            response = json.loads(
                stdout.decode("utf-8"),
                object_pairs_hook=_unique_object,
                parse_constant=_reject_constant,
            )
        except (UnicodeDecodeError, json.JSONDecodeError, RecursionError, ValueError):
            raise OrchestratorCloudBridgeError("orchestrator_bridge_invalid_response") from None
        expected = {"schema_version", "success", "data", "error_code"}
        if (
            not isinstance(response, Mapping)
            or set(response) != expected
            or response["schema_version"] != _RESPONSE_VERSION
            or not isinstance(response["success"], bool)
        ):
            raise OrchestratorCloudBridgeError("orchestrator_bridge_invalid_response")
        if not response["success"]:
            code = response["error_code"]
            if response["data"] is not None or not isinstance(code, str):
                raise OrchestratorCloudBridgeError("orchestrator_bridge_invalid_response")
            raise OrchestratorCloudBridgeError(code)
        if response["error_code"] is not None or not isinstance(response["data"], Mapping):
            raise OrchestratorCloudBridgeError("orchestrator_bridge_invalid_response")
        return dict(response["data"])

    async def status(self) -> dict[str, Any]:
        return _validate_status_data(
            await self._invoke({"schema_version": _REQUEST_VERSION, "operation": "status"})
        )

    async def start(
        self,
        *,
        client_request_id: str,
        objective: str,
        constraints: Sequence[str],
        workflow: str,
        recipient: str | None = None,
    ) -> dict[str, Any]:
        if not isinstance(client_request_id, str) or not _ID_PATTERN.fullmatch(client_request_id):
            raise ValueError("client_request_id không hợp lệ.")
        if workflow not in _ALLOWED_WORKFLOWS:
            raise ValueError("workflow không hợp lệ.")
        if workflow == "knowledge_answer":
            raise ValueError("knowledge_answer không hỗ trợ Manual hoặc Cloud.")
        if workflow == "email_draft":
            if not isinstance(recipient, str) or not recipient.strip() or len(recipient) > 300:
                raise ValueError("recipient không hợp lệ.")
        elif recipient is not None:
            raise ValueError("recipient không hợp lệ.")
        return _validate_handoff_data(
            await self._invoke(
                {
                    "schema_version": _REQUEST_VERSION,
                    "operation": "prepare_manual",
                    "request_id": client_request_id,
                    "idempotency_key": f"dashboard-cloud:{client_request_id}",
                    "classification_source": "user_confirmed",
                    "objective": objective,
                    "constraints": list(constraints),
                    "workflow": workflow,
                    "recipient": recipient,
                }
            )
        )

    async def execute_local(
        self,
        *,
        client_request_id: str,
        objective: str,
        constraints: Sequence[str],
        workflow: str,
        recipient: str | None = None,
    ) -> dict[str, Any]:
        if not isinstance(client_request_id, str) or not _ID_PATTERN.fullmatch(client_request_id):
            raise ValueError("client_request_id không hợp lệ.")
        if workflow not in _LOCAL_WORKFLOWS:
            raise ValueError("workflow local không hợp lệ.")
        if workflow == "knowledge_answer":
            raise ValueError("knowledge_answer yêu cầu context pack chuyên biệt.")
        if workflow == "email_draft":
            if not isinstance(recipient, str) or not recipient.strip() or len(recipient) > 300:
                raise ValueError("recipient không hợp lệ.")
        elif recipient is not None:
            raise ValueError("recipient không hợp lệ.")
        payload: dict[str, Any] = {
            "schema_version": _REQUEST_VERSION,
            "operation": "execute_local",
            "request_id": client_request_id,
            "idempotency_key": f"dashboard-local:{client_request_id}",
            "classification_source": "trusted_local_rule",
            "workflow": workflow,
            "objective": objective,
            "constraints": list(constraints),
        }
        if workflow == "email_draft":
            payload["recipient"] = recipient
        return _validate_handoff_data(
            await self._invoke(
                payload,
                timeout_seconds=self._local_timeout_seconds,
            )
        )

    async def execute_knowledge_answer(
        self,
        *,
        client_request_id: str,
        question: str,
        context_sources: Sequence[Mapping[str, str]],
    ) -> dict[str, Any]:
        if not isinstance(client_request_id, str) or not _ID_PATTERN.fullmatch(client_request_id):
            raise ValueError("client_request_id không hợp lệ.")
        if (
            not isinstance(question, str)
            or not question.strip()
            or question != question.strip()
            or len(question) > 256
            or any(ord(character) < 32 for character in question)
        ):
            raise ValueError("question không hợp lệ.")
        constraints = _knowledge_context_constraints(context_sources)
        return _validate_handoff_data(
            await self._invoke(
                {
                    "schema_version": _REQUEST_VERSION,
                    "operation": "execute_local",
                    "request_id": client_request_id,
                    "idempotency_key": f"dashboard-local:{client_request_id}",
                    "classification_source": "trusted_local_rule",
                    "workflow": "knowledge_answer",
                    "objective": question,
                    "constraints": constraints,
                },
                timeout_seconds=self._local_timeout_seconds,
            )
        )

    async def get_execution(self, execution_id: str) -> dict[str, Any]:
        if not isinstance(execution_id, str) or not _ID_PATTERN.fullmatch(execution_id):
            raise ValueError("execution_id không hợp lệ.")
        return _validate_handoff_data(
            await self._invoke(
                {
                    "schema_version": _REQUEST_VERSION,
                    "operation": "get_execution",
                    "execution_id": execution_id,
                }
            )
        )

    async def list_executions(
        self,
        *,
        state: str | None,
        limit: int,
        offset: int,
    ) -> dict[str, Any]:
        if state is not None and state not in _LIFECYCLE_STATES:
            raise ValueError("state không hợp lệ.")
        if type(limit) is not int or not 1 <= limit <= 50:
            raise ValueError("limit không hợp lệ.")
        if type(offset) is not int or not 0 <= offset <= 10_000:
            raise ValueError("offset không hợp lệ.")
        return _validate_review_page(
            await self._invoke(
                {
                    "schema_version": _REQUEST_VERSION,
                    "operation": "list_executions",
                    "state": state,
                    "limit": limit,
                    "offset": offset,
                }
            )
        )

    async def get_execution_review(self, execution_id: str) -> dict[str, Any]:
        if not isinstance(execution_id, str) or not _ID_PATTERN.fullmatch(execution_id):
            raise ValueError("execution_id không hợp lệ.")
        return _validate_review_item(
            await self._invoke(
                {
                    "schema_version": _REQUEST_VERSION,
                    "operation": "get_execution_review",
                    "execution_id": execution_id,
                }
            ),
            detail=True,
        )

    async def import_manual_result(
        self,
        execution_id: str,
        result_json: str,
    ) -> dict[str, Any]:
        if not isinstance(execution_id, str) or not _ID_PATTERN.fullmatch(execution_id):
            raise ValueError("execution_id không hợp lệ.")
        return _validate_handoff_data(
            await self._invoke(
                {
                    "schema_version": _REQUEST_VERSION,
                    "operation": "import_manual",
                    "execution_id": execution_id,
                    "result_json": result_json,
                }
            )
        )

    async def close(self) -> None:
        async with self._lock:
            self._closed = True


class UnavailableOrchestratorCloudBridge:
    """Fail-closed bridge used when the sibling Orchestrator is absent."""

    async def status(self) -> dict[str, Any]:
        return {
            "available": False,
            "manual_available": False,
            "local_available": False,
            "local_workflows": [],
            "api_available": False,
            "message": "Không tìm thấy Orchestrator local. Specialist handoff đang tắt.",
        }

    async def start(self, **_: Any) -> dict[str, Any]:
        raise OrchestratorCloudBridgeError("orchestrator_bridge_unavailable")

    async def execute_local(self, **_: Any) -> dict[str, Any]:
        raise OrchestratorCloudBridgeError("orchestrator_bridge_unavailable")

    async def execute_knowledge_answer(self, **_: Any) -> dict[str, Any]:
        raise OrchestratorCloudBridgeError("orchestrator_bridge_unavailable")

    async def get_execution(self, execution_id: str) -> dict[str, Any]:
        del execution_id
        raise OrchestratorCloudBridgeError("orchestrator_bridge_unavailable")

    async def list_executions(self, **_: Any) -> dict[str, Any]:
        raise OrchestratorCloudBridgeError("orchestrator_bridge_unavailable")

    async def get_execution_review(self, execution_id: str) -> dict[str, Any]:
        del execution_id
        raise OrchestratorCloudBridgeError("orchestrator_bridge_unavailable")

    async def import_manual_result(
        self,
        execution_id: str,
        result_json: str,
    ) -> dict[str, Any]:
        del execution_id, result_json
        raise OrchestratorCloudBridgeError("orchestrator_bridge_unavailable")

    async def close(self) -> None:
        return None


def build_default_orchestrator_cloud_bridge() -> OrchestratorCloudBridge:
    """Backward-compatible wrapper around the application composition root."""

    from src.composition import build_default_orchestrator_cloud_bridge as build_bridge

    return build_bridge()


__all__ = [
    "OrchestratorCloudBridge",
    "OrchestratorCloudBridgeError",
    "SubprocessOrchestratorCloudBridge",
    "UnavailableOrchestratorCloudBridge",
    "build_default_orchestrator_cloud_bridge",
]
