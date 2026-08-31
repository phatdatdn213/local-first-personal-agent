"""Phase 18 exact read-only Activity Review qualification."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from fastapi.testclient import TestClient

from src.config.settings import Settings
from src.core.access_profile import (
    ACCESS_PROFILE_DENIED,
    AccessProfile,
    build_route_matrix,
    capability_projection,
    decide_access,
)
from src.interfaces.api import STATIC_DIR, create_app
from src.memory.activity_migrations import migrate_activity_history_v1
from src.memory.project_migrations import migrate_projects_v1
from src.services.activity_history import MAX_REVIEW_ITEMS, ActivityHistoryService
from src.tools.registry import create_store


API_KEY = "18" * 16
SPOOFED_AUTHORITY_HEADERS = {
    "X-Access-Profile": AccessProfile.LOCAL_FULL.value,
    "Tailscale-User-Login": "attacker@example.invalid",
    "X-Forwarded-User": "attacker@example.invalid",
    "X-Forwarded-For": "100.64.0.99",
}


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        llm_provider="disabled",
        data_dir=tmp_path / "data",
        notes_dir=tmp_path / "notes",
        approval_grants_path=tmp_path / "approvals.json",
        scheduler_enabled=False,
        api_key=API_KEY,
        api_auth_required=True,
        access_profile=AccessProfile.TAILNET_WORK_WRITE,
        remote_write_backup_snapshot_id="e" * 32,
    )


def _ready_app(tmp_path: Path):
    settings = _settings(tmp_path)
    store, _ = create_store(settings)
    migrate_projects_v1(
        store.db_path,
        approved=True,
        verified_backup_snapshot_id="1" * 32,
    )
    migrate_activity_history_v1(
        store.db_path,
        approved=True,
        verified_backup_snapshot_id="2" * 32,
    )
    today = datetime.now().astimezone().date().isoformat()
    service = ActivityHistoryService(store)
    assert service.set_daily_target(
        local_date=today,
        timezone_name="Asia/Ho_Chi_Minh",
        target_sessions=1,
    )
    return create_app(settings), today


def test_work_profile_keeps_exact_activity_routes_after_phase23() -> None:
    matrix = build_route_matrix(STATIC_DIR)
    projection = capability_projection(AccessProfile.TAILNET_WORK_WRITE, matrix)
    allowed = {
        (item["method"], item["path"])
        for item in projection["allowed_api_requests"]  # type: ignore[index]
    }

    assert ("GET", "/activity-history/schema-status") in allowed
    assert ("GET", "/activity-history/review") in allowed
    assert ("POST", "/activity-history/actions") in allowed
    for method, path in (
        ("PUT", "/activity-history/review"),
        ("PATCH", "/activity-history/review"),
        ("DELETE", "/activity-history/review"),
        ("GET", "/activity-history/unknown"),
    ):
        decision = decide_access(
            AccessProfile.TAILNET_WORK_WRITE,
            matrix,
            method=method,
            path=path,
        )
        assert decision.allowed is False
        assert decision.error_code == ACCESS_PROFILE_DENIED


def test_activity_review_is_authenticated_bounded_and_deterministic(tmp_path: Path) -> None:
    app, today = _ready_app(tmp_path)
    params = {
        "period": "daily",
        "anchor_date": today,
        "timezone": "Asia/Ho_Chi_Minh",
    }
    with TestClient(app) as client:
        missing = client.get("/activity-history/review", params=params)
        wrong = client.get(
            "/activity-history/review",
            params=params,
            headers={**SPOOFED_AUTHORITY_HEADERS, "X-API-Key": "wrong-key"},
        )
        schema = client.get(
            "/activity-history/schema-status",
            headers={"X-API-Key": API_KEY},
        )
        daily = client.get(
            "/activity-history/review",
            params=params,
            headers={"X-API-Key": API_KEY},
        )
        weekly = client.get(
            "/activity-history/review",
            params={**params, "period": "weekly"},
            headers={"X-API-Key": API_KEY},
        )

    assert missing.status_code == 401
    assert wrong.status_code == 401
    assert schema.status_code == 200
    assert schema.json()["ready"] is True
    for response, period in ((daily, "daily"), (weekly, "weekly")):
        assert response.status_code == 200
        payload = response.json()
        assert payload["schema_version"] == "activity_review.v1"
        assert payload["period"] == period
        assert payload["narrative"] is None
        assert len(payload["todos"]["completed"]) <= MAX_REVIEW_ITEMS
        assert len(payload["todos"]["overdue"]) <= MAX_REVIEW_ITEMS
        assert len(payload["todos"]["deferred"]) <= MAX_REVIEW_ITEMS
        assert len(payload["focus"]["sessions"]) <= MAX_REVIEW_ITEMS
        assert len(payload["projects"]) <= MAX_REVIEW_ITEMS
        assert len(payload["daily_goals"]) <= 7
    assert app.state.agent is None
    assert app.state.scheduler is None


def test_phase23_activity_and_daily_reads_do_not_unlock_private_domains(
    tmp_path: Path,
) -> None:
    app, _ = _ready_app(tmp_path)
    headers = {**SPOOFED_AUTHORITY_HEADERS, "X-API-Key": API_KEY}
    requests = (
        ("POST", "/activity-history/actions"),
        ("POST", "/chat"),
        ("GET", "/morning-briefings"),
        ("GET", "/profile"),
        ("GET", "/memories"),
        ("GET", "/scheduled"),
    )
    with TestClient(app) as client:
        responses = [
            client.request(method, path, headers=headers, json={}) for method, path in requests
        ]

    assert [response.status_code for response in responses] == [422, 403, 200, 403, 403, 200]
    with TestClient(app) as client:
        notes = client.get("/notes?limit=25&offset=0", headers=headers)
    assert notes.status_code == 200
    assert "file_path" not in notes.text
    for response in (responses[1], responses[3], responses[4]):
        assert response.json()["error_code"] == ACCESS_PROFILE_DENIED
