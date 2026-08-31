from fastapi.testclient import TestClient

from tests.visual_phase25_local_ai_app import create_visual_app


def test_phase25_visual_host_uses_production_dashboard_without_database() -> None:
    with TestClient(create_visual_app()) as client:
        dashboard = client.get("/dashboard?workflow=language")
        fixture = client.get("/visual/phase25-local-ai.mjs")
    assert dashboard.status_code == 200
    assert "phase25-local-ai.mjs" in dashboard.text
    assert "phase23-daily-work-4" not in dashboard.text
    assert fixture.status_code == 200
    assert "globalThis.fetch" not in fixture.text
    assert "realData: 0" in fixture.text
