from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from src.config.settings import Settings
from src.core.access_profile import AccessProfile
from src.interfaces.api import create_app
from src.memory.project_migrations import migrate_projects_v1
from src.services.notes import NotesService
from src.services.projects import ProjectService

KEY = "6" * 32
HEADERS = {"X-API-Key": KEY}


class FakeBridge:
    async def list_executions(self, **_values):
        return {"items": [], "has_more": False}

    async def close(self) -> None:
        return None


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        llm_provider="disabled",
        llm_model="",
        data_dir=tmp_path / "data",
        notes_dir=tmp_path / "notes",
        approval_grants_path=tmp_path / "approvals.json",
        scheduler_receipts_path=tmp_path / "scheduler.json",
        scheduler_enabled=False,
        api_key=KEY,
        api_auth_required=True,
        access_profile=AccessProfile.TAILNET_WORK_WRITE,
        remote_write_backup_snapshot_id="7" * 32,
    )


def _fingerprint(proposal: dict) -> str:
    fields = proposal["pending_approval"]["presentation"]["fields"]
    return next(item["value"] for item in fields if item["label"] == "Fingerprint package")


def test_api_preview_screen_approval_one_shot_consume_and_duplicate_delivery(
    tmp_path: Path,
) -> None:
    app = create_app(_settings(tmp_path), orchestrator_cloud_bridge=FakeBridge())  # type: ignore[arg-type]
    with TestClient(app) as client:
        todo_id = app.state.store.insert_todo(
            "Synthetic personal context",
            description="Only this bounded description may leave the Assistant",
        )
        before = app.state.store.get_todo(todo_id)
        body = {
            "client_request_id": "8" * 32,
            "source_id": f"todo:{todo_id}",
            "purpose": "Draft a concise synthetic status update",
            "requested_fields": ["title", "description", "status"],
            "destination": "chatgpt",
            "caller_data_class": "public",
        }

        missing_auth = client.post("/secretary/context-packages/preview", json=body)
        preview = client.post(
            "/secretary/context-packages/preview",
            headers=HEADERS,
            json=body,
        )
        proposal = preview.json()
        duplicate = client.post(
            "/secretary/context-packages/preview",
            headers=HEADERS,
            json=body,
        )
        pending = client.get("/secretary/proposals", headers=HEADERS)
        after_preview = app.state.store.get_todo(todo_id)

        approval_headers = {**HEADERS, "X-Session-ID": proposal["session_id"]}
        approved = client.post(
            f"/approvals/{proposal['pending_approval']['id']}/approve",
            headers=approval_headers,
            json={"always_allow": False},
        )
        fingerprint = _fingerprint(proposal)
        consumed = client.post(
            "/secretary/context-packages/consume",
            headers=HEADERS,
            json={
                "client_request_id": "8" * 32,
                "expected_package_fingerprint": fingerprint,
            },
        )
        replay = client.post(
            "/secretary/context-packages/consume",
            headers=HEADERS,
            json={
                "client_request_id": "8" * 32,
                "expected_package_fingerprint": fingerprint,
            },
        )

    assert missing_auth.status_code == 401
    assert preview.status_code == 200
    assert duplicate.status_code == 409
    assert pending.status_code == 200
    assert pending.json() == [proposal]
    assert before == after_preview
    presentation = proposal["pending_approval"]["presentation"]
    rendered_fields = {item["label"]: item["value"] for item in presentation["fields"]}
    assert rendered_fields["Nguồn"] == f"todo:{todo_id}"
    assert rendered_fields["Phân loại backend"] == "personal"
    assert rendered_fields["Nhãn caller (chỉ tham khảo)"] == "public"
    assert rendered_fields["Đích"] == "ChatGPT qua Secretary/n8n"
    assert rendered_fields["Chia sẻ: title"] == "Synthetic personal context"
    assert presentation["can_approve"] is True
    assert proposal["pending_approval"]["allow_always"] is False
    assert approved.status_code == 200
    assert "chưa gửi dữ liệu" in approved.json()["response"]
    assert consumed.status_code == 200
    package = consumed.json()["package"]
    assert package["source_id"] == f"todo:{todo_id}"
    assert package["classification"] == "personal"
    assert package["fields"] == {
        "title": "Synthetic personal context",
        "description": "Only this bounded description may leave the Assistant",
        "status": "active",
    }
    assert "file_path" not in consumed.text
    assert str(tmp_path) not in consumed.text
    assert replay.status_code == 409
    assert replay.json()["detail"]["error_code"] == "context_receipt_replayed"


def test_local_only_note_is_denied_even_when_caller_claims_public(tmp_path: Path) -> None:
    app = create_app(_settings(tmp_path), orchestrator_cloud_bridge=FakeBridge())  # type: ignore[arg-type]
    with TestClient(app) as client:
        note = NotesService(app.state.store, tmp_path / "notes").create(
            "Synthetic local note",
            "Must remain local",
            source="manual",
        )
        response = client.post(
            "/secretary/context-packages/preview",
            headers=HEADERS,
            json={
                "client_request_id": "9" * 32,
                "source_id": f"note:{note['slug']}",
                "purpose": "Attempted synthetic export",
                "requested_fields": ["title", "content"],
                "destination": "chatgpt",
                "caller_data_class": "public",
            },
        )
        pending = client.get("/secretary/proposals", headers=HEADERS)

    assert response.status_code == 403
    assert response.json()["detail"]["error_code"] == "context_local_only_egress_denied"
    assert pending.json() == []


def test_classified_project_and_single_public_note_use_canonical_backend_classes(
    tmp_path: Path,
) -> None:
    app = create_app(_settings(tmp_path), orchestrator_cloud_bridge=FakeBridge())  # type: ignore[arg-type]
    with TestClient(app) as client:
        migrate_projects_v1(
            app.state.store.db_path,
            approved=True,
            verified_backup_snapshot_id="a" * 32,
        )
        project_id = ProjectService(app.state.store).create(
            title="Synthetic company project",
            goal="Use authoritative per-record classification",
            data_class="company",
        )
        notes = NotesService(app.state.store, tmp_path / "notes")
        public = notes.create(
            "Synthetic public research",
            "Only this one note may be packaged",
            source="public_research",
        )
        notes.create(
            "Another public note",
            "This note must not appear in the package",
            source="public_research",
        )

        project = client.post(
            "/secretary/context-packages/preview",
            headers=HEADERS,
            json={
                "client_request_id": "a" * 32,
                "source_id": f"project:{project_id}",
                "purpose": "Synthetic project summary",
                "requested_fields": ["title", "goal"],
                "destination": "chatgpt",
                "caller_data_class": "personal",
            },
        )
        project_proposal = project.json()
        assert ProjectService(app.state.store).change_data_class(project_id, "personal")
        stale_project_package = client.post(
            f"/approvals/{project_proposal['pending_approval']['id']}/approve",
            headers={**HEADERS, "X-Session-ID": project_proposal["session_id"]},
            json={"always_allow": False},
        )
        note = client.post(
            "/secretary/context-packages/preview",
            headers=HEADERS,
            json={
                "client_request_id": "b" * 32,
                "source_id": f"note:{public['slug']}",
                "purpose": "Synthetic public note summary",
                "requested_fields": ["title", "content"],
                "destination": "chatgpt",
                "caller_data_class": "local_only",
            },
        )
        note_proposal = note.json()
        approved = client.post(
            f"/approvals/{note_proposal['pending_approval']['id']}/approve",
            headers={**HEADERS, "X-Session-ID": note_proposal["session_id"]},
            json={"always_allow": False},
        )
        consumed = client.post(
            "/secretary/context-packages/consume",
            headers=HEADERS,
            json={
                "client_request_id": "b" * 32,
                "expected_package_fingerprint": _fingerprint(note_proposal),
            },
        )

    assert project.status_code == 200
    project_fields = {
        item["label"]: item["value"]
        for item in project.json()["pending_approval"]["presentation"]["fields"]
    }
    assert project_fields["Phân loại backend"] == "company"
    assert project_fields["Nhãn caller (chỉ tham khảo)"] == "personal"
    assert stale_project_package.status_code == 409
    assert stale_project_package.json()["detail"]["error_code"] == (
        "context_classification_changed"
    )
    assert note.status_code == 200
    note_fields = {
        item["label"]: item["value"]
        for item in note_proposal["pending_approval"]["presentation"]["fields"]
    }
    assert note_fields["Phân loại backend"] == "public"
    assert note_fields["Nhãn caller (chỉ tham khảo)"] == "local_only"
    assert approved.status_code == 200
    assert consumed.status_code == 200
    assert consumed.json()["package"]["classification"] == "public"
    assert consumed.json()["package"]["fields"] == {
        "title": "Synthetic public research",
        "content": "Only this one note may be packaged",
    }
    assert "Another public note" not in consumed.text
