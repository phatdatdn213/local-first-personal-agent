"""HTTP boundary tests for the private dashboard research library."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from src.config.settings import Settings
from src.interfaces.api import create_app
from src.services.notes import NotesService
from src.services.obsidian import ObsidianResearchService


def _settings(
    tmp_path: Path,
    *,
    api_key: str = "dashboard-key",
    api_auth_required: bool = False,
) -> Settings:
    return Settings(
        _env_file=None,
        llm_provider="disabled",
        data_dir=tmp_path / "data",
        notes_dir=tmp_path / "notes",
        approval_grants_path=tmp_path / "approvals.json",
        scheduler_receipts_path=tmp_path / "scheduler.json",
        scheduler_enabled=False,
        api_key=api_key,
        api_auth_required=api_auth_required,
    )


def _seed(app, settings: Settings) -> int:
    NotesService(app.state.store, settings.notes_dir).create(
        "Ý tưởng local",
        "Không thuộc kho nghiên cứu",
    )
    ObsidianResearchService(app.state.store, settings.notes_dir).save(
        title="Nghiên cứu an toàn",
        content='<script>alert("x")</script>',
        sources=["https://example.com/research"],
        tags=["security"],
    )
    return int(app.state.store.list_notes()[0]["id"])


def test_research_routes_require_configured_exact_key_even_when_general_auth_is_off(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    app = create_app(settings)
    with TestClient(app) as client:
        missing = client.post("/research-notes/search", json={})
        wrong = client.post(
            "/research-notes/search",
            headers={"X-API-Key": "wrong"},
            json={},
        )
        accepted = client.post(
            "/research-notes/search",
            headers={"X-API-Key": "dashboard-key"},
            json={},
        )

    assert missing.status_code == 401
    assert wrong.status_code == 401
    assert accepted.status_code == 200
    assert accepted.headers["cache-control"] == "no-store"

    unconfigured = create_app(_settings(tmp_path / "other", api_key=""))
    with TestClient(unconfigured) as client:
        response = client.post("/research-notes/search", json={})
    assert response.status_code == 503
    assert "API_KEY" in response.json()["detail"]


def test_research_search_and_detail_expose_only_allowlisted_fields(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    app = create_app(settings)
    headers = {"X-API-Key": "dashboard-key"}
    with TestClient(app) as client:
        research_id = _seed(app, settings)
        page = client.post(
            "/research-notes/search",
            headers=headers,
            json={"query": "security", "limit": 10, "offset": 0},
        )
        detail = client.get(f"/research-notes/{research_id}", headers=headers)
        notes = client.get("/notes", headers=headers)

    assert page.status_code == 200
    assert len(page.json()["items"]) == 1
    assert set(page.json()["items"][0]) == {
        "id",
        "title",
        "tags",
        "created_at",
        "updated_at",
    }
    assert detail.status_code == 200
    assert detail.json()["content"] == '<script>alert("x")</script>'
    assert detail.json()["sources"] == ["https://example.com/research"]
    assert "file_path" not in detail.text
    assert "slug" not in detail.text
    assert detail.headers["cache-control"] == "no-store"
    assert "file_path" not in notes.text


def test_research_404_and_validation_never_echo_submitted_query(tmp_path: Path) -> None:
    sentinel = "PRIVATE_RESEARCH_QUERY_SENTINEL"
    settings = _settings(tmp_path)
    app = create_app(settings)
    headers = {"X-API-Key": "dashboard-key"}
    with TestClient(app) as client:
        missing = client.get("/research-notes/999", headers=headers)
        invalid = client.post(
            "/research-notes/search",
            headers=headers,
            json={"query": sentinel * 20},
        )

    assert missing.status_code == 404
    assert invalid.status_code == 422
    assert sentinel not in invalid.text
