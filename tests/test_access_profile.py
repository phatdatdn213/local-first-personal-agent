"""Phase 16 exact access-profile inventory and offline enforcement."""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from src.config.settings import Settings
from src.core.access_profile import (
    ACCESS_PROFILE_DENIED,
    APPLICATION_ROUTE_MATRIX,
    AccessProfile,
    RouteCategory,
    build_route_matrix,
    capability_projection,
)
from src.interfaces.api import STATIC_DIR, create_app
from src.core.types import Message, ToolCall
from src.memory.project_migrations import migrate_projects_v1
from src.tools.registry import create_store


SPOOFED_PROFILE_HEADERS = {
    "X-Access-Profile": AccessProfile.LOCAL_FULL.value,
    "Tailscale-User-Login": "attacker@example.invalid",
    "X-Forwarded-User": "attacker@example.invalid",
    "X-Forwarded-For": "100.64.0.99",
}


def _settings(
    tmp_path: Path,
    *,
    profile: AccessProfile,
    api_key: str = "phase16-key",
    api_auth_required: bool = True,
) -> Settings:
    backup_snapshot_id = (
        "b" * 32
        if profile
        in {
            AccessProfile.TAILNET_TODO_WRITE,
            AccessProfile.TAILNET_WORK_WRITE,
        }
        else ""
    )
    return Settings(
        _env_file=None,
        llm_provider="disabled",
        data_dir=tmp_path,
        notes_dir=tmp_path / "notes",
        approval_grants_path=tmp_path / "approvals.json",
        scheduler_enabled=False,
        api_key=api_key,
        api_auth_required=api_auth_required,
        access_profile=profile,
        remote_write_backup_snapshot_id=backup_snapshot_id,
    )


def _application_routes(app: object) -> set[tuple[str, str]]:
    inventory: set[tuple[str, str]] = set()
    for route in app.routes:  # type: ignore[attr-defined]
        nested = getattr(getattr(route, "original_router", None), "routes", None)
        for candidate in nested if nested is not None else (route,):
            path = getattr(candidate, "path", None)
            methods = getattr(candidate, "methods", None)
            if path == "/static" or not methods:
                continue
            inventory.update((method, path) for method in methods)
    return inventory


def test_route_inventory_and_categories_are_exact(tmp_path: Path) -> None:
    app = create_app(_settings(tmp_path, profile=AccessProfile.LOCAL_FULL))
    coded = {(route.method, route.path_template) for route in APPLICATION_ROUTE_MATRIX}

    assert coded == _application_routes(app)
    assert len(coded) == len(APPLICATION_ROUTE_MATRIX)
    assert {route.category for route in APPLICATION_ROUTE_MATRIX} == set(RouteCategory)
    assert all("*" not in path for _, path in coded)


def test_static_mount_is_expanded_to_exact_existing_assets() -> None:
    static_routes = {
        (route.method, route.path_template)
        for route in build_route_matrix(STATIC_DIR)
        if route.path_template.startswith("/static/")
    }
    expected_paths = {
        f"/static/{path.relative_to(STATIC_DIR).as_posix()}"
        for path in STATIC_DIR.rglob("*")
        if path.is_file() and not path.is_symlink()
    }

    assert static_routes == {
        (method, path) for path in expected_paths for method in ("GET", "HEAD")
    }
    assert expected_paths
    assert all("*" not in path and "{" not in path for _, path in static_routes)


def test_tailnet_read_only_profile_has_only_exact_pilot_allowlist() -> None:
    allowed = {
        (route.method, route.path_template)
        for route in build_route_matrix(STATIC_DIR)
        if route.tailnet_read_only
    }
    expected_static = {
        (method, f"/static/{path.relative_to(STATIC_DIR).as_posix()}")
        for path in STATIC_DIR.rglob("*")
        if path.is_file() and not path.is_symlink()
        for method in ("GET", "HEAD")
    }

    assert allowed == expected_static | {
        ("GET", "/health"),
        ("GET", "/dashboard"),
        ("GET", "/access-capabilities"),
        ("GET", "/todos"),
        ("GET", "/calendar"),
        ("GET", "/projects/schema-status"),
        ("GET", "/projects"),
        ("GET", "/projects/{project_id}"),
    }


@pytest.mark.parametrize("profile", tuple(AccessProfile))
def test_unknown_route_and_method_default_deny(
    tmp_path: Path,
    profile: AccessProfile,
) -> None:
    with TestClient(create_app(_settings(tmp_path, profile=profile))) as client:
        unknown_route = client.get(
            "/phase16-unknown",
            headers={"X-API-Key": "phase16-key"},
        )
        unknown_method = client.post(
            "/todos",
            headers={"X-API-Key": "phase16-key"},
        )

    expected = {
        "detail": "Yêu cầu không được access profile hiện tại cho phép.",
        "error_code": ACCESS_PROFILE_DENIED,
    }
    assert unknown_route.status_code == 403
    assert unknown_method.status_code == 403
    assert unknown_route.json() == expected
    assert unknown_method.json() == expected


def test_api_key_and_access_profile_are_independent_gates(tmp_path: Path) -> None:
    app = create_app(_settings(tmp_path, profile=AccessProfile.TAILNET_READ_ONLY))
    with TestClient(app) as client:
        wrong_key = client.get("/todos", headers={"X-API-Key": "wrong"})
        allowed = client.get("/todos", headers={"X-API-Key": "phase16-key"})
        denied_by_profile = client.get(
            "/notes",
            headers={"X-API-Key": "phase16-key"},
        )
        spoofed_profile = client.get(
            "/notes",
            headers={**SPOOFED_PROFILE_HEADERS, "X-API-Key": "phase16-key"},
        )

    assert wrong_key.status_code == 401
    assert allowed.status_code == 200
    assert denied_by_profile.status_code == 403
    assert spoofed_profile.status_code == 403
    assert denied_by_profile.json()["error_code"] == ACCESS_PROFILE_DENIED
    assert spoofed_profile.json()["error_code"] == ACCESS_PROFILE_DENIED


def test_tailnet_profile_requires_api_auth_enabled() -> None:
    with pytest.raises(ValueError, match="TAILNET access profile yêu cầu"):
        Settings(
            _env_file=None,
            access_profile=AccessProfile.TAILNET_READ_ONLY,
            api_key="phase16-key",
            api_auth_required=False,
        )


@pytest.mark.parametrize(
    "path",
    ("/todos", "/access-capabilities", "/calendar", "/projects/schema-status", "/projects"),
)
def test_tailnet_allowed_reads_require_exact_api_key(tmp_path: Path, path: str) -> None:
    app = create_app(_settings(tmp_path, profile=AccessProfile.TAILNET_READ_ONLY))
    with TestClient(app) as client:
        missing = client.get(path)
        wrong = client.get(path, headers={"X-API-Key": "wrong"})

    assert missing.status_code == 401
    assert wrong.status_code == 401
    assert missing.json() == {"detail": "Invalid API key"}
    assert wrong.json() == {"detail": "Invalid API key"}


def test_tailnet_missing_server_key_returns_503(tmp_path: Path) -> None:
    app = create_app(
        _settings(
            tmp_path,
            profile=AccessProfile.TAILNET_READ_ONLY,
            api_key="",
        )
    )
    with TestClient(app) as client:
        response = client.get("/todos")

    assert response.status_code == 503
    assert response.json() == {"detail": "Cần cấu hình API_KEY trước khi dùng API."}


def _concrete_path(template: str) -> str:
    return (
        template.replace("{execution_id}", "0" * 32)
        .replace("{action_id}", "synthetic-action")
        .replace("{tool_name}", "synthetic-tool")
        .replace("{project_id}", "1")
        .replace("{note_id}", "1")
        .replace("{item_id}", "1")
    )


def test_tailnet_blocks_every_mutating_method_before_route_handler(tmp_path: Path) -> None:
    app = create_app(_settings(tmp_path, profile=AccessProfile.TAILNET_READ_ONLY))
    blocked = [route for route in APPLICATION_ROUTE_MATRIX if route.method in {"POST", "DELETE"}]
    with TestClient(app) as client:
        responses = [
            client.request(
                route.method,
                _concrete_path(route.path_template),
                headers={"X-API-Key": "phase16-key", "X-Session-ID": "session-canary"},
                json={"title": "RAW-TODO-CANARY"},
            )
            for route in blocked
        ]
        responses.extend(
            client.request(
                method,
                "/todos",
                headers={"X-API-Key": "phase16-key"},
                json={},
            )
            for method in ("PUT", "PATCH")
        )

    assert blocked
    assert all(response.status_code == 403 for response in responses)
    assert all(response.json()["error_code"] == ACCESS_PROFILE_DENIED for response in responses)


def test_tailnet_blocks_every_get_outside_exact_allowlist(tmp_path: Path) -> None:
    blocked = [
        route
        for route in APPLICATION_ROUTE_MATRIX
        if route.method == "GET" and not route.tailnet_read_only
    ]
    with TestClient(
        create_app(_settings(tmp_path, profile=AccessProfile.TAILNET_READ_ONLY))
    ) as client:
        responses = [
            client.get(
                _concrete_path(route.path_template),
                headers={"X-API-Key": "phase16-key"},
            )
            for route in blocked
        ]

    assert blocked
    assert all(response.status_code == 403 for response in responses)


def test_tailnet_capability_projection_is_safe_and_exact(tmp_path: Path) -> None:
    app = create_app(_settings(tmp_path, profile=AccessProfile.TAILNET_READ_ONLY))
    with TestClient(app) as client:
        response = client.get(
            "/access-capabilities",
            headers={"X-API-Key": "phase16-key"},
        )

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == capability_projection(
        AccessProfile.TAILNET_READ_ONLY,
        build_route_matrix(STATIC_DIR),
        chat_available=False,
    )
    assert response.json()["read_only"] is True
    assert response.json()["allowed_api_requests"] == [
        {"method": "GET", "path": "/health"},
        {"method": "GET", "path": "/dashboard"},
        {"method": "GET", "path": "/access-capabilities"},
        {"method": "GET", "path": "/todos"},
        {"method": "GET", "path": "/calendar"},
        {"method": "GET", "path": "/projects/schema-status"},
        {"method": "GET", "path": "/projects"},
        {"method": "GET", "path": "/projects/{project_id}"},
    ]


def test_work_profile_opens_only_local_ai_status_reads() -> None:
    projection = capability_projection(
        AccessProfile.TAILNET_WORK_WRITE,
        build_route_matrix(STATIC_DIR),
    )
    allowed = {
        (item["method"], item["path"])
        for item in projection["allowed_api_requests"]  # type: ignore[index]
    }

    assert projection["remote_write_capabilities"]["local_ai_status_read"] is True  # type: ignore[index]
    assert {
        ("GET", "/orchestrator/cloud/status"),
        ("GET", "/ask-my-knowledge/status"),
    } <= allowed
    assert ("POST", "/orchestrator/cloud/handoffs") not in allowed
    assert ("POST", "/ask-my-knowledge/answers") not in allowed


@pytest.mark.parametrize(
    "overrides",
    [
        {"llm_provider": "disabled"},
        {"ollama_base_url": "https://model.invalid/v1"},
        {"allow_remote_llm": True},
    ],
)
def test_tailnet_chat_stays_closed_without_local_only_configuration(
    tmp_path: Path, overrides: dict[str, object]
) -> None:
    settings = _settings(tmp_path, profile=AccessProfile.TAILNET_WORK_WRITE).model_copy(
        update={"llm_provider": "ollama", **overrides}
    )
    with TestClient(create_app(settings, enable_tailnet_local_chat=True)) as client:
        headers = {"X-API-Key": settings.api_key}
        projection = client.get("/access-capabilities", headers=headers).json()
        assert projection["runtime_capabilities"]["chat"] is False
        assert (
            client.post("/chat", headers=headers, json={"message": "Xin chào"}).status_code == 403
        )


def test_tailnet_local_chat_and_todo_require_session_bound_approval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[list[Message]] = []

    class SyntheticModel:
        async def chat(
            self, messages: list[Message], tools: list[dict] | None = None
        ) -> tuple[str, list[ToolCall]]:
            calls.append(messages)
            assert {tool["function"]["name"] for tool in tools or []} <= {
                "get_time",
                "list_todos",
                "add_todo",
                "list_calendar_events",
                "create_calendar_event",
            }
            return "Phản hồi mô phỏng từ mô hình local.", []

    monkeypatch.setattr("src.core.agent.create_llm_provider", lambda _settings: SyntheticModel())
    settings = _settings(tmp_path, profile=AccessProfile.TAILNET_WORK_WRITE).model_copy(
        update={"llm_provider": "ollama", "ollama_base_url": "http://127.0.0.1:11434/v1"}
    )
    with TestClient(create_app(settings, enable_tailnet_local_chat=True)) as client:
        key = {"X-API-Key": settings.api_key}
        projection = client.get("/access-capabilities", headers=key).json()
        assert projection["runtime_capabilities"]["chat"] is True
        assert {"method": "POST", "path": "/chat"} in projection["allowed_api_requests"]
        assert {"method": "DELETE", "path": "/session"} in projection["allowed_api_requests"]
        assert projection["persistent_approval_allowed"] is False
        assert client.post("/chat", json={"message": "Xin chào"}).status_code == 401
        assert (
            client.post(
                "/chat",
                headers=key,
                json={"message": "Xin chào", "session_mode": "public_research"},
            ).status_code
            == 403
        )
        assert not calls
        reply = client.post("/chat", headers=key, json={"message": "Xin chào bạn"})
        assert reply.status_code == 200
        assert reply.json()["response"] == "Phản hồi mô phỏng từ mô hình local."
        assert reply.json()["session_mode"] == "local_assistant"
        assert len(calls) == 1
        session = {**key, "X-Session-ID": reply.json()["session_id"]}
        proposal = client.post(
            "/chat", headers=session, json={"message": "Thêm việc cần làm mua sữa"}
        )
        assert proposal.status_code == 200
        [pending] = proposal.json()["pending_approvals"]
        assert pending["allow_always"] is False
        assert client.get("/todos", headers=key).json() == []
        assert client.get("/approvals", headers=session).json()[0]["id"] == pending["id"]
        approval_path = f"/approvals/{pending['id']}/approve"
        denied = client.post(approval_path, headers=session, json={"always_allow": True})
        assert denied.status_code == 200
        assert denied.json()["pending_approvals"][0]["id"] == pending["id"]
        assert client.get("/todos", headers=key).json() == []
        approved = client.post(approval_path, headers=session, json={"always_allow": False})
        assert approved.status_code == 200
        assert client.get("/todos", headers=key).json()[0]["title"] == "mua sữa"
        assert client.delete("/session", headers=session).json() == {"deleted": True}
        assert (
            client.post(
                "/chat", headers=session, json={"message": "Tin nhắn tiếp theo"}
            ).status_code
            == 404
        )


def test_local_full_keeps_existing_known_route_behavior(tmp_path: Path) -> None:
    app = create_app(_settings(tmp_path, profile=AccessProfile.LOCAL_FULL))
    with TestClient(app) as client:
        notes = client.get("/notes", headers={"X-API-Key": "phase16-key"})
        chat_without_key = client.post("/chat", json={"message": "synthetic"})
        chat = client.post(
            "/chat",
            headers={"X-API-Key": "phase16-key"},
            json={"message": "synthetic"},
        )
        delete_session = client.delete(
            "/session",
            headers={"X-API-Key": "phase16-key"},
        )

    assert notes.status_code == 200
    assert chat_without_key.status_code == 401
    assert chat.status_code == 503
    assert delete_session.status_code == 400


def test_tailnet_denial_logs_no_secret_raw_todo_or_session_id(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    api_key = "PHASE16-SECRET-CANARY"
    raw_todo = "RAW-TODO-TITLE-CANARY"
    session_id = "SESSION-ID-CANARY"
    caplog.set_level(logging.INFO, logger="src.observability")
    app = create_app(
        _settings(
            tmp_path,
            profile=AccessProfile.TAILNET_READ_ONLY,
            api_key=api_key,
        )
    )
    with TestClient(app) as client:
        response = client.post(
            "/chat",
            headers={"X-API-Key": api_key, "X-Session-ID": session_id},
            json={"message": raw_todo},
        )

    evidence = f"{response.text}\n{caplog.text}"
    assert response.status_code == 403
    assert api_key not in evidence
    assert raw_todo not in evidence
    assert session_id not in evidence


def test_projects_checkpoint_uses_only_synthetic_bounded_canonical_reads(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path, profile=AccessProfile.TAILNET_READ_ONLY)
    store, _ = create_store(settings)
    migrate_projects_v1(
        store.db_path,
        approved=True,
        verified_backup_snapshot_id="c" * 32,
    )
    project_id = store.insert_project(
        title="Synthetic Project",
        goal="Synthetic Goal",
        description="Synthetic detail only",
        due_at=None,
    )
    for sequence in range(1, 4):
        milestone_id = store.insert_project_milestone(
            project_id,
            title=f"Synthetic milestone {sequence}",
            sequence=sequence,
            due_at=None,
        )
        assert milestone_id is not None
        todo_id = store.insert_todo(f"Synthetic Todo {sequence}")
        assert store.link_todo_to_project(project_id, todo_id, milestone_id)

    before = hashlib.sha256(store.db_path.read_bytes()).hexdigest()
    headers = {"X-API-Key": "phase16-key"}
    method_counts = {"GET": 0, "POST": 0}
    with TestClient(create_app(settings)) as client:
        schema = client.get("/projects/schema-status", headers=headers)
        method_counts["GET"] += 1
        page = client.get("/projects?limit=1&offset=0", headers=headers)
        method_counts["GET"] += 1
        detail = client.get(
            f"/projects/{project_id}?milestone_limit=1&milestone_offset=0"
            "&todo_limit=1&todo_offset=0",
            headers=headers,
        )
        method_counts["GET"] += 1
        blocked_write = client.post(
            "/projects/actions",
            headers=headers,
            json={"action": "create_project", "title": "Blocked", "goal": "Blocked"},
        )
        method_counts["POST"] += 1
        locked_activity = client.get("/activity-history/schema-status", headers=headers)
        method_counts["GET"] += 1
        missing_key = client.get("/projects")
        method_counts["GET"] += 1
        wrong_key = client.get("/projects", headers={"X-API-Key": "wrong"})
        method_counts["GET"] += 1

    assert schema.status_code == 200 and schema.json()["ready"] is True
    assert page.status_code == 200
    assert set(page.json()["items"][0]) == {
        "id",
        "title",
        "goal",
        "status",
        "due_at",
        "updated_at",
        "data_class",
        "progress",
    }
    body = detail.json()
    assert detail.status_code == 200
    assert body["progress"]["milestone_total"] == 3
    assert body["progress"]["todo_total"] == 3
    assert len(body["milestones"]) == len(body["todos"]) == 1
    assert body["milestones_has_more"] is body["todos_has_more"] is True
    assert "description" not in body["todos"][0]
    assert blocked_write.status_code == 403
    assert locked_activity.status_code == 403
    assert missing_key.status_code == wrong_key.status_code == 401
    assert method_counts == {"GET": 6, "POST": 1}
    assert hashlib.sha256(store.db_path.read_bytes()).hexdigest() == before


def test_calendar_checkpoint_is_minimized_bounded_and_synthetic(tmp_path: Path) -> None:
    settings = _settings(tmp_path, profile=AccessProfile.TAILNET_READ_ONLY)
    store, _ = create_store(settings)
    start = datetime.now(timezone.utc) + timedelta(days=1)
    for index in range(3):
        store.insert_calendar_event(
            title=f"Synthetic event {index}",
            description="Must not cross the interface",
            start_at=(start + timedelta(hours=index)).isoformat(),
            end_at=None,
            location="Hidden location",
            source="local",
            external_id=f"hidden-{index}",
        )
    before = hashlib.sha256(store.db_path.read_bytes()).hexdigest()
    headers = {"X-API-Key": "phase16-key"}

    with TestClient(create_app(settings)) as client:
        first = client.get(
            "/calendar?days_ahead=14&limit=1&offset=0",
            headers=headers,
        )
        second = client.get(
            "/calendar?days_ahead=14&limit=1&offset=1",
            headers=headers,
        )
        over_bound = client.get("/calendar?days_ahead=32", headers=headers)
        blocked_scheduled = client.get("/scheduled", headers=headers)
        blocked_write = client.post(
            "/chat",
            headers=headers,
            json={"message": "create_calendar_event synthetic"},
        )
        missing_key = client.get("/calendar")
        wrong_key = client.get("/calendar", headers={"X-API-Key": "wrong"})

    assert first.status_code == second.status_code == 200
    assert len(first.json()) == len(second.json()) == 1
    assert first.json()[0]["id"] != second.json()[0]["id"]
    assert set(first.json()[0]) == {"id", "title", "start_at", "source"}
    assert over_bound.status_code == 422
    assert blocked_scheduled.status_code == blocked_write.status_code == 403
    assert missing_key.status_code == wrong_key.status_code == 401
    assert hashlib.sha256(store.db_path.read_bytes()).hexdigest() == before
