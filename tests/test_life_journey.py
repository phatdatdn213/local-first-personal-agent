"""Hành trình reads only approved work and never needs a runtime store."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from src.core.access_profile import AccessProfile
from src.interfaces.api import create_app
from src.services.life_journey import journey_work_day
from tests.test_api import make_test_settings
from tests.test_phase23_mobile_daily_work import HEADERS, _approve, _ready, _stage


def test_tailnet_journey_get_reads_approved_todo_and_ended_local_calendar(tmp_path: Path) -> None:
    settings, store = _ready(tmp_path)
    now = datetime.now(timezone.utc)
    fixed = datetime.fromisoformat("2026-12-15T12:00:00+07:00")
    todo_id = store.insert_todo(
        "Việc thử", description="PRIVATE_DESCRIPTION", due_at=now.isoformat()
    )
    store.insert_calendar_event(
        "Lịch local",
        (fixed - timedelta(hours=2)).isoformat(),
        (fixed - timedelta(hours=1)).isoformat(),
        location="PRIVATE_LOCATION",
    )
    store.insert_calendar_event("Chưa đến giờ", (fixed + timedelta(hours=1)).isoformat())
    store.insert_calendar_event("Lịch ngoài", fixed.isoformat(), source="google")

    snapshot = journey_work_day(store, now=fixed)
    calendar = [item for item in snapshot.items if item.kind == "calendar"]
    assert [(item.title, item.ready) for item in calendar] == [
        ("Lịch local", True),
        ("Chưa đến giờ", False),
    ]
    assert all(item.required for item in calendar)

    app = create_app(settings)
    with TestClient(app) as client:
        assert client.get("/life-journey/work").status_code == 401
        before = client.get("/life-journey/work", headers=HEADERS)
        assert before.status_code == 200
        actual = next(item for item in before.json()["items"] if item["key"] == f"todo:{todo_id}")
        assert actual == {
            "key": f"todo:{todo_id}",
            "title": "Việc thử",
            "kind": "todo",
            "ready": False,
            "required": True,
        }
        proposal = _stage(
            client, "/todos/proposals", {"action": "complete_todo", "todo_id": todo_id}
        )
        assert client.get("/life-journey/work", headers=HEADERS).json() == before.json()
        assert _approve(client, proposal).status_code == 200
        actual = client.get("/life-journey/work", headers=HEADERS)
        assert actual.headers["cache-control"] == "no-store"
        assert next(item for item in actual.json()["items"] if item["kind"] == "todo")["ready"]
        assert "PRIVATE_DESCRIPTION" not in actual.text
        assert "PRIVATE_LOCATION" not in actual.text
        assert client.post("/life-journey/work", headers=HEADERS).status_code == 403


def test_journey_page_is_same_origin_with_versioned_assets_and_no_read_pilot_scope(
    tmp_path: Path,
) -> None:
    settings = make_test_settings(tmp_path, api_key="test")
    with TestClient(create_app(settings)) as client:
        dashboard = client.get("/dashboard").text
        assert 'id="life-journey-nav"' in dashboard
        assert 'href="/static/life-journey/index.html"' in dashboard
        page = client.get("/static/life-journey/index.html")
        assert page.status_code == 200
        assert page.headers["cache-control"] == "no-store"
        assert "connect-src 'self'" in page.headers["content-security-policy"]
        script_url = page.text.split('src="/static/life-journey/app.js?v=', 1)[1].split('"', 1)[0]
        script = client.get(f"/static/life-journey/app.js?v={script_url}")
        assert script.status_code == 200
        assert "tro-li-life-journey-v1" in script.text
        assert ":8874" not in script.text
        assert f"/static/life-journey/game.js?v={script_url}" in script.text
        assert "demo_finish_boss" not in script.text
        assert "demo_next_week" not in script.text
        for module in ("portraits", "battle-effects", "puzzle"):
            url = f"/static/life-journey/{module}.js?v={script_url}"
            assert url in script.text
            assert client.get(url).status_code == 200
    pilot = settings.model_copy(update={"access_profile": AccessProfile.TAILNET_READ_ONLY})
    with TestClient(create_app(pilot)) as client:
        assert client.get("/life-journey/work", headers={"X-API-Key": "test"}).status_code == 403


def test_bounded_snapshot_cannot_mark_a_truncated_day_complete(tmp_path: Path) -> None:
    _, store = _ready(tmp_path)
    fixed = datetime.fromisoformat("2026-12-15T12:00:00+07:00")
    for index in range(61):
        store.insert_todo(f"Việc {index}", due_at=fixed.isoformat())
    snapshot = journey_work_day(store, now=fixed)
    assert len(snapshot.items) == 60
    assert snapshot.complete_snapshot is False
