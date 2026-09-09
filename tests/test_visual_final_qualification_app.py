from __future__ import annotations

from fastapi.testclient import TestClient

from tests.visual_final_qualification_app import create_visual_app


def test_final_qualification_app_uses_production_ui_without_database() -> None:
    app = create_visual_app()
    with TestClient(app) as client:
        dashboard = client.get("/dashboard?visualState=populated")
        fixture = client.get("/visual/final-qualification.mjs")

    assert dashboard.status_code == 200
    assert "/visual/final-qualification.mjs?v=20260908-phase33-1" in dashboard.text
    assert "/static/js/app.js?v=20260827-phase20-inbox-triage-3" not in dashboard.text
    assert fixture.status_code == 200
    assert fixture.headers["content-type"].startswith("text/javascript")


def test_final_qualification_fixture_is_synthetic_and_fail_closed() -> None:
    app = create_visual_app()
    with TestClient(app) as client:
        source = client.get("/visual/final-qualification.mjs").text

    assert 'visualState === "offline"' in source
    assert 'visualState === "populated"' in source
    assert 'visualState === "action"' in source
    assert 'visualState === "loading"' in source
    assert 'visualState === "error"' in source
    assert 'visualState === "locked"' in source
    assert "visual_fixture_is_read_only" in source
    assert "external_request_blocked" in source
    assert "DataStore" not in source
    assert "sqlite" not in source.lower()
