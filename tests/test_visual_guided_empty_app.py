from __future__ import annotations

from fastapi.testclient import TestClient

from tests.visual_guided_empty_app import create_visual_app


def test_guided_empty_visual_app_uses_production_ui_without_database() -> None:
    app = create_visual_app()
    with TestClient(app) as client:
        dashboard = client.get("/dashboard")
        fixture = client.get("/visual/guided-empty.mjs")

    assert dashboard.status_code == 200
    assert "/visual/guided-empty.mjs?v=20260818-phase143-empty-2" in dashboard.text
    assert "/static/js/app.js?v=20260827-phase20-inbox-triage-3" not in dashboard.text
    assert fixture.status_code == 200
    assert fixture.headers["content-type"].startswith("text/javascript")


def test_guided_empty_visual_fixture_is_read_only_and_schema_ready() -> None:
    app = create_visual_app()
    with TestClient(app) as client:
        source = client.get("/visual/guided-empty.mjs").text

    assert 'url.pathname === "/inbox/schema-status"' in source
    assert 'url.pathname === "/projects/schema-status"' in source
    assert "ready: true" in source
    assert "visual_fixture_is_read_only" in source
    assert "external_request_blocked" in source
    assert "migrate_" not in source
    assert "DataStore" not in source
